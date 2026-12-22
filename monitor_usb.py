"""Send PC statistics to the ESP32 over a USB cable (serial port).

Run:
    pip install -r requirements.txt
    python monitor_usb.py            # auto-detects the ESP32 COM port
    python monitor_usb.py COM3       # or specify the port manually

The script sends a JSON line to the ESP32; the CPU and other update intervals
are set in config.json (0.5 s by default). The esp32-usb firmware receives it
and draws it on the OLED.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import serial
from serial.tools import list_ports

from config import load_config
from display_control import start_keep_awake, wake_display
from stats import collect_stats

BAUD = 115200
ESP32_USB_VID = 0x303A


def find_port(explicit: str | None) -> str:
    if explicit:
        return explicit

    ports = list(list_ports.comports())
    esp_ports = [p for p in ports if p.vid == ESP32_USB_VID]
    if len(esp_ports) == 1:
        return esp_ports[0].device
    if len(esp_ports) > 1:
        names = ", ".join(p.device for p in esp_ports)
        raise RuntimeError(
            f"Found multiple ESP32 ports: {names}. "
            "Specify the right one: python monitor_usb.py COM3"
        )

    candidates = [p for p in ports if p.device.upper() != "COM1"]
    if len(candidates) == 1:
        return candidates[0].device

    names = ", ".join(p.device for p in ports) or "no ports"
    raise RuntimeError(
        f"Could not uniquely detect the ESP32 port (available: {names}). "
        "Specify it manually: python monitor_usb.py COM3"
    )


def open_port(port: str) -> serial.Serial:
    ser = serial.Serial(port, BAUD, timeout=0.5, write_timeout=2)
    ser.reset_input_buffer()
    return ser


def send_display_off(ser) -> None:
    """Ask the board to turn the OLED off immediately when the monitor stops."""
    try:
        if ser is not None and ser.is_open:
            ser.write(b'{"cmd":"display_off"}\n')
            ser.flush()
            time.sleep(0.1)
    except Exception:
        pass


def main() -> int:
    # When started via pythonw, stdout/stderr are absent. Write them to a log
    # so the board heartbeat can be checked.
    if sys.stdout is None:
        try:
            log_file = open(
                Path(__file__).resolve().with_name("monitor-usb.log"),
                "a",
                encoding="utf-8",
                buffering=1,
            )
            sys.stdout = log_file
            sys.stderr = log_file
        except OSError:
            pass

    cfg = load_config()
    parser = argparse.ArgumentParser(
        description="PC statistics on ESP32 over USB"
    )
    parser.add_argument(
        "port",
        nargs="?",
        default=cfg.get("port") or None,
        help="Board COM port, e.g. COM4 (config.json is used by default)",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=cfg["interval"],
        help="Update interval for other stats, sec (default from config.json)",
    )
    parser.add_argument(
        "--cpu-interval",
        type=float,
        default=cfg.get("cpu_interval", 0.5),
        help="CPU update interval, sec (default from config.json)",
    )
    args = parser.parse_args()

    interval = max(0.1, args.interval)
    cpu_interval = max(0.5, min(10.0, float(args.cpu_interval)))
    # Send at the faster of the two update rates; the board decides when to
    # update the CPU and when to update the other values.
    send_interval = max(0.1, min(interval, cpu_interval))
    show_keys = (
        "show_cpu",
        "show_freq",
        "show_cpu_graph",
        "show_temp",
        "show_ram",
        "show_ram_graph",
        "show_gpu",
        "show_net",
    )
    if cfg.get("wake_pc_display"):
        wake_display()
    if cfg.get("keep_pc_display_awake"):
        start_keep_awake()

    # After an ESP32 reset, the port may disappear for a couple of seconds or
    # not be ready yet; wait instead of failing.
    last_error = None
    while True:
        try:
            port = find_port(args.port)
            ser = open_port(port)
            break
        except Exception as exc:
            message = str(exc)
            if message != last_error:
                print(f"Waiting for port: {message}", flush=True)
                last_error = message
            time.sleep(1)

    print(
        f"Sending stats to {port} every {send_interval:.2f} s "
        f"(CPU every {cpu_interval:.2f} s, other stats every {interval:.2f} s). "
        "Press Ctrl+C to exit.",
        flush=True,
    )

    try:
        while True:
            started = time.monotonic()
            data = collect_stats()
            data["oled_sleep_after"] = cfg.get("oled_sleep_after", 60)
            data["interval"] = interval
            data["cpu_interval"] = cpu_interval
            for key in show_keys:
                data[key] = 1 if cfg.get(key, True) else 0
            payload = json.dumps(data, separators=(",", ":")) + "\n"
            try:
                ser.write(payload.encode("ascii"))
                ser.flush()
                # Read board responses (RX OK / error messages) so the board's
                # USB buffer does not overflow.
                waiting = ser.in_waiting
                if waiting:
                    text = ser.read(waiting).decode("utf-8", "replace").strip()
                    if text:
                        print(f"ESP32: {text}", flush=True)
            except serial.SerialException as exc:
                print(f"Port {port} disappeared ({exc}), reconnecting...")
                try:
                    ser.close()
                except Exception:
                    pass
                while True:
                    time.sleep(1)
                    try:
                        port = find_port(args.port)
                        ser = open_port(port)
                        print(f"Connected to {port}.")
                        break
                    except Exception as reconnect_error:
                        print(f"Waiting for port: {reconnect_error}")
                continue

            elapsed = time.monotonic() - started
            time.sleep(max(0.0, send_interval - elapsed))
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        send_display_off(ser)
        try:
            ser.close()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
