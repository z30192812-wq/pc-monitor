"""Helpers for the first-run firmware setup.

The PC side uploads the MicroPython project files with mpremote. Optionally,
it can flash the bundled ESP32-S3 MicroPython image with esptool first.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from serial.tools import list_ports

from app_paths import FROZEN, RESOURCE_DIR

FIRMWARE_DIR = RESOURCE_DIR / "esp32-micropython"
MICROPYTHON_IMAGE = FIRMWARE_DIR / "ESP32_GENERIC_S3-20260824-v1.29.0.bin"
CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
ESP32_USB_VID = 0x303A
USB_SERIAL_VIDS = {0x1A86, 0x10C4, 0x0403, 0x067B}

UPLOAD_FILES = (
    "ssd1306.py",
    "sh1106.py",
    "sh1107.py",
    "st7789.py",
    "ili9341.py",
    "st7735.py",
    "ssd1351.py",
    "display.json",
    "main.py",
)


class FirmwareError(RuntimeError):
    """An installation step failed."""


def _run_module(args: list[str], timeout: int) -> subprocess.CompletedProcess:
    if FROZEN:
        # The frozen app contains mpremote/esptool and runs them in a helper
        # mode of the same executable.
        command = [sys.executable, "--" + args[0], *args[1:]]
    else:
        command = [sys.executable, "-m", *args]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
    except FileNotFoundError as exc:
        raise FirmwareError(f"Python module not found: {args[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise FirmwareError(f"{args[0]} timed out after {timeout} s") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        if len(detail) > 1200:
            detail = detail[-1200:]
        raise FirmwareError(detail or f"{args[0]} failed")
    return result


def _module_works(module: str, version_args: list[str]) -> bool:
    if FROZEN:
        return True
    try:
        result = subprocess.run(
            [sys.executable, "-m", module, *version_args],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=CREATE_NO_WINDOW,
        )
    except Exception:
        return False
    return result.returncode == 0


def missing_tools(flash: bool = False) -> list[str]:
    missing = []
    if not _module_works("mpremote", ["--version"]):
        missing.append("mpremote")
    if flash and not _module_works("esptool", ["version"]):
        missing.append("esptool")
    return missing


def tool_install_hint(missing: list[str]) -> str:
    return "Install the required tools first:\n\npython -m pip install " + " ".join(
        missing
    )


def serial_ports() -> list[tuple[str, str]]:
    """Return (device, description) for every serial port."""
    result = []
    for port in list_ports.comports():
        result.append((port.device, port.description or port.device))
    return result


def board_ports() -> list[str]:
    """Likely ESP ports, in preference order."""
    ports = list(list_ports.comports())
    esp = [p.device for p in ports if p.vid == ESP32_USB_VID]
    if esp:
        return esp
    bridges = [p.device for p in ports if p.vid in USB_SERIAL_VIDS]
    if len(bridges) == 1:
        return bridges
    candidates = [p.device for p in ports if p.device.upper() != "COM1"]
    return candidates if len(candidates) == 1 else []


def preferred_port() -> str:
    ports = board_ports()
    return ports[0] if ports else ""


def check_files() -> None:
    missing = [
        name for name in UPLOAD_FILES if not (FIRMWARE_DIR / name).is_file()
    ]
    if missing:
        raise FirmwareError("Missing firmware files: " + ", ".join(missing))


def upload_firmware(
    port: str, progress=None, flash_micropython_first: bool = False
) -> None:
    """Flash (optional) and upload the MicroPython files to the board."""
    if not port:
        raise FirmwareError("Choose a COM port first.")
    missing = missing_tools(flash=flash_micropython_first)
    if missing:
        raise FirmwareError(tool_install_hint(missing))
    check_files()

    def say(message: str) -> None:
        if progress is not None:
            progress(message)

    if flash_micropython_first:
        if not MICROPYTHON_IMAGE.is_file():
            raise FirmwareError(f"MicroPython image not found: {MICROPYTHON_IMAGE}")
        say("Erasing the board flash...")
        _run_module(
            ["esptool", "--chip", "esp32s3", "--port", port, "erase_flash"],
            timeout=180,
        )
        say("Writing MicroPython...")
        _run_module(
            [
                "esptool",
                "--chip",
                "esp32s3",
                "--port",
                port,
                "write_flash",
                "0x0",
                str(MICROPYTHON_IMAGE),
            ],
            timeout=240,
        )

    total = len(UPLOAD_FILES)
    for index, name in enumerate(UPLOAD_FILES, start=1):
        say(f"Uploading {name} ({index}/{total})...")
        _run_module(
            [
                "mpremote",
                "connect",
                port,
                "fs",
                "cp",
                str(FIRMWARE_DIR / name),
                ":" + name,
            ],
            timeout=180,
        )

    say("Restarting the board...")
    _run_module(["mpremote", "connect", port, "reset"], timeout=60)
