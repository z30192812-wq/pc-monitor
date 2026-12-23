"""Send PC statistics to ESP boards over USB and/or Wi-Fi/UDP.

Run:
    pip install -r requirements.txt
    python monitor_usb.py            # USB plus UDP broadcast
    python monitor_usb.py COM3       # or specify the port(s) manually
    python monitor_usb.py COM3,COM4
    python monitor_usb.py --wifi-only

The script sends a JSON line to every USB board and broadcasts the same data on
UDP port 5005 for boards with wifi.json. The CPU and other update intervals are
set in config.json (0.5 s by default).
"""

from __future__ import annotations

import argparse
import json
import sys
import time

import serial
from serial.tools import list_ports

from app_paths import LOG_PATH
from config import load_config
from display_control import start_keep_awake, wake_display
from stats import collect_stats
from udp_bridge import UdpBridge

BAUD = 115200
ESP32_USB_VID = 0x303A
# Common USB-UART bridges used by ESP32 boards without native USB.
USB_SERIAL_VIDS = {0x1A86, 0x10C4, 0x0403, 0x067B}


def find_ports(explicit: str | None) -> list[str]:
    """Return one or more COM ports.

    An explicit value may be comma-separated, e.g. "COM4,COM5". If it is
    empty, return every ESP32 USB port. Only when no ESP VID is found and a
    single other candidate exists, use that candidate.
    """
    if explicit:
        ports = []
        for item in str(explicit).split(","):
            item = item.strip()
            if item and item not in ports:
                ports.append(item)
        if ports:
            return ports

    ports = list(list_ports.comports())
    esp_ports = [p.device for p in ports if p.vid == ESP32_USB_VID]
    if esp_ports:
        return esp_ports

    # Boards with a USB-UART bridge (CH340, CP210x, FTDI, PL2303).
    bridge_ports = [p.device for p in ports if p.vid in USB_SERIAL_VIDS]
    if len(bridge_ports) == 1:
        return bridge_ports

    candidates = [p.device for p in ports if p.device.upper() != "COM1"]
    if len(candidates) == 1:
        return candidates

    names = ", ".join(p.device for p in ports) or "no ports"
    raise RuntimeError(
        f"Could not detect ESP32 ports (available: {names}). "
        "Specify them manually: python monitor_usb.py COM4,COM5"
    )


def find_port(explicit: str | None) -> str:
    """Backward-compatible single-port helper."""
    return find_ports(explicit)[0]


def open_port(port: str) -> serial.Serial:
    ser = serial.Serial(port, BAUD, timeout=0.5, write_timeout=2)
    ser.reset_input_buffer()
    return ser


class BoardLink:
    def __init__(self, port: str):
        self.port = port
        self.ser = None

    def open(self):
        if self.ser is None:
            self.ser = open_port(self.port)
        return self.ser

    def close(self) -> None:
        if self.ser is not None:
            try:
                self.ser.close()
            except Exception:
                pass
            self.ser = None

    def write(self, payload: bytes) -> None:
        self.ser.write(payload)
        self.ser.flush()

    def responses(self) -> str:
        waiting = self.ser.in_waiting
        if not waiting:
            return ""
        return self.ser.read(waiting).decode("utf-8", "replace").strip()


def open_links(explicit: str | None, links: dict) -> tuple[bool, str]:
    """Open all desired ports and close ports no longer desired."""
    try:
        ports = find_ports(explicit)
    except Exception as exc:
        return False, str(exc)
    errors = []
    for port in ports:
        link = links.get(port)
        if link is None:
            link = BoardLink(port)
            links[port] = link
        if link.ser is None:
            try:
                link.open()
                print(f"Connected to {port}.", flush=True)
            except Exception as exc:
                errors.append(f"{port}: {exc}")
    desired = set(ports)
    for port in list(links):
        if port not in desired:
            links[port].close()
            del links[port]
    return any(link.ser is not None for link in links.values()), "; ".join(errors)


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
                LOG_PATH,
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
        help="COM port or comma-separated list; empty = all ESP boards",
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
    parser.add_argument(
        "--wifi-only",
        action="store_true",
        help="Do not use serial ports; broadcast stats over Wi-Fi/UDP only",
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
        "show_vram",
        "show_net_speed",
        "show_disk",
        "show_fans",
        "show_fps",
    )
    if cfg.get("wake_pc_display"):
        wake_display()
    if cfg.get("keep_pc_display_awake"):
        start_keep_awake()

    bridge = None
    try:
        bridge = UdpBridge()
        print("Wi-Fi broadcast on UDP port 5005.", flush=True)
    except Exception as exc:
        print(f"Wi-Fi broadcast unavailable: {exc}", flush=True)
    if args.wifi_only and bridge is None:
        print("Wi-Fi-only mode requires UDP port 5005.", flush=True)
        return 1

    # After an ESP32 reset, the port may disappear for a couple of seconds or
    # not be ready yet; wait instead of failing.
    links = {}
    last_error = None
    if not args.wifi_only:
        while not any(link.ser is not None for link in links.values()):
            ok, error = open_links(args.port, links)
            if ok:
                break
            message = error or "no serial port available"
            if message != last_error:
                print(f"Waiting for port: {message}", flush=True)
                last_error = message
            time.sleep(1)
        if error:
            print(f"Some ports unavailable: {error}", flush=True)

        open_ports = [
            port for port, link in links.items() if link.ser is not None
        ]
        print(
            f"Sending stats to {', '.join(open_ports)} every "
            f"{send_interval:.2f} s "
            f"(CPU every {cpu_interval:.2f} s, other stats every {interval:.2f} s). "
            "Press Ctrl+C to exit.",
            flush=True,
        )
    else:
        print(
            f"Sending stats over Wi-Fi/UDP every {send_interval:.2f} s "
            f"(CPU every {cpu_interval:.2f} s, other stats every {interval:.2f} s). "
            "Press Ctrl+C to exit.",
            flush=True,
        )

    last_refresh = time.monotonic()
    try:
        while True:
            started = time.monotonic()
            if not args.wifi_only and (
                started - last_refresh >= 2.0
                or not any(link.ser is not None for link in links.values())
            ):
                open_links(args.port, links)
                last_refresh = time.monotonic()

            data = collect_stats()
            data["oled_sleep_after"] = cfg.get("oled_sleep_after", 60)
            data["interval"] = interval
            data["cpu_interval"] = cpu_interval
            for key in show_keys:
                data[key] = 1 if cfg.get(key, True) else 0
            payload = (
                json.dumps(data, separators=(",", ":")) + "\n"
            ).encode("ascii")

            if bridge is not None:
                bridge.handle_discovery()
                bridge.send(payload)

            for link in list(links.values()):
                if link.ser is None:
                    continue
                try:
                    link.write(payload)
                    # Read board responses (RX OK / error messages) so the
                    # board's USB buffer does not overflow.
                    text = link.responses()
                    if text:
                        for line in text.splitlines():
                            if line.strip():
                                print(
                                    f"ESP32[{link.port}]: {line.strip()}",
                                    flush=True,
                                )
                except (serial.SerialException, OSError) as exc:
                    print(
                        f"Port {link.port} disappeared ({exc}), reconnecting...",
                        flush=True,
                    )
                    link.close()

            elapsed = time.monotonic() - started
            time.sleep(max(0.0, send_interval - elapsed))
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        for link in links.values():
            send_display_off(link.ser)
            link.close()
        if bridge is not None:
            bridge.send(b'{"cmd":"display_off"}\n')
            time.sleep(0.2)
            bridge.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
