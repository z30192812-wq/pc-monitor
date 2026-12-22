"""PC Monitor settings window.

Edits config.json, can start/stop the monitor, wake the PC display,
and add the monitor to Windows startup.
"""

from __future__ import annotations

import os
import random
import subprocess
import sys
import time
from pathlib import Path

import psutil
import serial
from serial.tools import list_ports
import tkinter as tk
from tkinter import messagebox

from config import CONFIG_PATH, load_config, save_config
from display_control import wake_display

APP_DIR = Path(__file__).resolve().parent
MONITOR_PATH = APP_DIR / "monitor_usb.py"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "PC Monitor ESP32"
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def monitor_pids() -> list[int]:
    """PIDs of running monitor_usb.py processes (Python processes only)."""
    result: list[int] = []
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            name = (proc.info.get("name") or "").lower()
            cmdline = proc.info.get("cmdline") or []
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        if not name.startswith("python"):
            continue
        for arg in cmdline:
            if Path(arg).name.lower() == "monitor_usb.py":
                if proc.info["pid"] != os.getpid():
                    result.append(proc.info["pid"])
                break
    return result


def stop_monitor() -> int:
    """Stop all monitor processes and their children (LHM, etc.)."""
    procs = []
    for pid in monitor_pids():
        try:
            proc = psutil.Process(pid)
            procs.extend(proc.children(recursive=True))
            procs.append(proc)
        except psutil.NoSuchProcess:
            continue
    for proc in procs:
        try:
            proc.terminate()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    _, alive = psutil.wait_procs(procs, timeout=3)
    for proc in alive:
        try:
            proc.kill()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return len(monitor_pids())


def start_monitor() -> bool:
    """Start monitor_usb.py without a console window."""
    if monitor_pids():
        return False
    log_path = APP_DIR / "monitor-usb.log"
    log_file = open(log_path, "a", encoding="utf-8", buffering=1)
    subprocess.Popen(
        [sys.executable, str(MONITOR_PATH)],
        cwd=str(APP_DIR),
        stdin=subprocess.DEVNULL,
        stdout=log_file,
        stderr=subprocess.STDOUT,
        creationflags=CREATE_NO_WINDOW,
    )
    log_file.close()
    return True


def _pythonw() -> str:
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    if pythonw.exists():
        return str(pythonw)
    return str(exe)


def is_autostart_installed() -> bool:
    if os.name != "nt":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, RUN_NAME)
            return bool(value)
    except FileNotFoundError:
        return False
    except OSError:
        return False


def find_board_ports() -> list[str]:
    cfg = load_config()
    explicit = cfg.get("port")
    if explicit:
        ports = []
        for item in str(explicit).split(","):
            item = item.strip()
            if item and item not in ports:
                ports.append(item)
        if ports:
            return ports
    esp_ports = [
        port.device
        for port in list_ports.comports()
        if port.vid == 0x303A
    ]
    if esp_ports:
        return esp_ports
    candidates = [
        port.device
        for port in list_ports.comports()
        if port.device.upper() != "COM1"
    ]
    return candidates if len(candidates) == 1 else []


def find_board_port() -> str | None:
    ports = find_board_ports()
    return ports[0] if ports else None


def send_display_off() -> bool:
    """Turn the OLED off on all configured boards."""
    sent = False
    for port in find_board_ports():
        for _ in range(10):
            try:
                with serial.Serial(
                    port, 115200, timeout=0.5, write_timeout=2
                ) as ser:
                    time.sleep(0.1)
                    ser.write(b'{"cmd":"display_off"}\n')
                    ser.flush()
                    time.sleep(0.2)
                sent = True
                break
            except Exception:
                time.sleep(0.2)
    return sent


def set_autostart(enabled: bool) -> tuple[bool, str]:
    if os.name != "nt":
        return False, "Autostart is supported on Windows only."
    import winreg

    try:
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE
        ) as key:
            if enabled:
                command = f'"{_pythonw()}" "{MONITOR_PATH}"'
                winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, command)
            else:
                try:
                    winreg.DeleteValue(key, RUN_NAME)
                except FileNotFoundError:
                    pass
        return True, ""
    except OSError as exc:
        return False, str(exc)


class SettingsApp:
    def __init__(self, root: tk.Tk, start_monitor_on_open: bool = True):
        self.root = root
        self.start_monitor_on_open = start_monitor_on_open
        self.cfg = load_config()

        self.port_var = tk.StringVar()
        self.interval_var = tk.StringVar()
        self.oled_sleep_var = tk.StringVar()
        self.wake_pc_var = tk.BooleanVar()
        self.keep_pc_var = tk.BooleanVar()
        self.start_on_open_var = tk.BooleanVar()
        self.autostart_var = tk.BooleanVar()
        self.theme_var = tk.BooleanVar()
        self.status_var = tk.StringVar()
        self.snow_items: list[list] = []
        self._snow_after: str | None = None

        self._build_ui()
        self._load_into_ui()
        self._refresh_status()
        self.root.protocol("WM_DELETE_WINDOW", self.root.destroy)

        if self.start_monitor_on_open and self.cfg["start_monitor_on_launch"]:
            self.root.after(400, self._auto_start_monitor)

    def _build_ui(self) -> None:
        self.root.title("PC Monitor — settings")
        self.root.geometry("660x820")
        self.root.resizable(False, False)
        self.root.configure(bg="#000000")

        # A canvas covers the window: snow and labels are drawn on it.
        self.canvas = tk.Canvas(
            self.root, bg="#000000", highlightthickness=0
        )
        self.canvas.pack(fill="both", expand=True)

        dark_entry = dict(
            bg="#0b1d2e", fg="#ffffff", insertbackground="#ffffff",
            relief="flat", highlightthickness=1,
            highlightbackground="#3d6487", highlightcolor="#6ab0e8",
            font=("Segoe UI", 10),
        )
        dark_spin = dict(
            bg="#0b1d2e", fg="#ffffff", insertbackground="#ffffff",
            buttonbackground="#15344f", relief="flat",
            highlightthickness=1, highlightbackground="#3d6487",
            highlightcolor="#6ab0e8", font=("Segoe UI", 10),
            width=10,
        )
        check_style = dict(
            bg="#000000", fg="#e6f2ff", selectcolor="#0b1d2e",
            activebackground="#000000", activeforeground="#ffffff",
            highlightthickness=0, bd=0, anchor="w",
            font=("Segoe UI", 10),
        )
        button_style = dict(
            bg="#12314a", fg="#ffffff", activebackground="#1d4a70",
            activeforeground="#ffffff", relief="flat", bd=0,
            highlightthickness=0, padx=14, pady=6, cursor="hand2",
            font=("Segoe UI", 10),
        )

        self.port_entry = tk.Entry(
            self.root, textvariable=self.port_var, width=18, **dark_entry
        )
        self.port_entry.place(x=180, y=108)

        self.interval_spin = tk.Spinbox(
            self.root, from_=0.1, to=10.0, increment=0.1,
            textvariable=self.interval_var, format="%.2f", **dark_spin
        )
        self.interval_spin.place(x=220, y=138)

        self.oled_spin = tk.Spinbox(
            self.root, from_=0, to=86400, increment=5,
            textvariable=self.oled_sleep_var, **dark_spin
        )
        self.oled_spin.place(x=360, y=208)

        self.wake_cb = tk.Checkbutton(
            self.root,
            text="Wake the PC display when the monitor starts",
            variable=self.wake_pc_var, **check_style
        )
        self.wake_cb.place(x=38, y=304)

        self.keep_cb = tk.Checkbutton(
            self.root,
            text="Keep the PC display awake while the monitor runs",
            variable=self.keep_pc_var, **check_style
        )
        self.keep_cb.place(x=38, y=334)

        self.wake_btn = tk.Button(
            self.root, text="Wake PC display now",
            command=self.on_wake, **button_style
        )
        self.wake_btn.place(x=38, y=366)

        self.start_on_open_cb = tk.Checkbutton(
            self.root,
            text="Start monitor when settings window opens",
            variable=self.start_on_open_var, **check_style
        )
        self.start_on_open_cb.place(x=38, y=448)

        self.autostart_cb = tk.Checkbutton(
            self.root,
            text="Start monitor with Windows (in background)",
            variable=self.autostart_var, **check_style
        )
        self.autostart_cb.place(x=38, y=478)

        self.theme_cb = tk.Checkbutton(
            self.root,
            text="Snow on full background",
            variable=self.theme_var,
            command=self._on_theme_toggle, **check_style
        )
        self.theme_cb.place(x=38, y=508)

        self.save_btn = tk.Button(
            self.root, text="Save", command=self.on_save, **button_style
        )
        self.save_btn.place(x=38, y=610)
        self.start_btn = tk.Button(
            self.root, text="Start monitor", command=self.on_start,
            **button_style
        )
        self.start_btn.place(x=145, y=610)
        self.stop_btn = tk.Button(
            self.root, text="Stop monitor", command=self.on_stop,
            **button_style
        )
        self.stop_btn.place(x=293, y=610)
        self.view_btn = tk.Button(
            self.root, text="View...", command=self.open_view_dialog,
            **button_style
        )
        self.view_btn.place(x=475, y=610)
        self.close_btn = tk.Button(
            self.root, text="Close", command=self.root.destroy,
            **button_style
        )
        self.close_btn.place(x=560, y=610)

        self.status_label = tk.Label(
            self.root, textvariable=self.status_var, bg="#000000",
            fg="#1a7f37", font=("Segoe UI", 10, "bold")
        )
        self.status_label.place(x=40, y=665)

    def _load_into_ui(self) -> None:
        self.port_var.set(self.cfg["port"])
        self.interval_var.set(f"{self.cfg['interval']:.2f}")
        self.oled_sleep_var.set(str(self.cfg["oled_sleep_after"]))
        self.wake_pc_var.set(self.cfg["wake_pc_display"])
        self.keep_pc_var.set(self.cfg["keep_pc_display_awake"])
        self.start_on_open_var.set(self.cfg["start_monitor_on_launch"])
        self.autostart_var.set(is_autostart_installed())
        self.theme_var.set(self.cfg.get("newyear_theme", True))
        self._apply_theme()

    # --- Snow on full background ---

    def _on_theme_toggle(self) -> None:
        self._apply_theme()

    def _apply_theme(self) -> None:
        if self._snow_after is not None:
            try:
                self.canvas.after_cancel(self._snow_after)
            except tk.TclError:
                pass
            self._snow_after = None
        self.canvas.delete("all")
        self.snow_items = []
        if self.theme_var.get():
            self._make_snow()
        self._draw_static_text()
        if self.theme_var.get():
            self._start_snow()

    def _draw_static_text(self) -> None:
        c = self.canvas
        c.create_text(
            330, 28, text="PC Monitor on ESP32",
            fill="#ffffff", font=("Segoe UI", 20, "bold"), anchor="center"
        )
        c.create_text(
            330, 56,
            text=f"Settings are stored in {CONFIG_PATH.name}. The monitor runs in the background.",
            fill="#9fb8d0", font=("Segoe UI", 10), anchor="center"
        )
        c.create_line(40, 74, 620, 74, fill="#23415e")

        # Connection.
        c.create_text(
            40, 86, text="Connection", anchor="nw",
            fill="#6fc3ff", font=("Segoe UI", 11, "bold")
        )
        c.create_text(
            40, 112, text="COM ports:", anchor="nw",
            fill="#e6f2ff", font=("Segoe UI", 10)
        )
        c.create_text(
            370, 112, text="empty — all ESP boards, or COM4,COM5", anchor="nw",
            fill="#9fb8d0", font=("Segoe UI", 9)
        )
        c.create_text(
            40, 142, text="Other stats update, sec:", anchor="nw",
            fill="#e6f2ff", font=("Segoe UI", 10)
        )
        c.create_text(
            340, 142, text="0.5 — like High in Task Manager", anchor="nw",
            fill="#9fb8d0", font=("Segoe UI", 9)
        )
        c.create_line(40, 170, 620, 170, fill="#23415e")

        # OLED.
        c.create_text(
            40, 186, text="OLED display", anchor="nw",
            fill="#6fc3ff", font=("Segoe UI", 11, "bold")
        )
        c.create_text(
            40, 212, text="Turn display off after no data, sec:", anchor="nw",
            fill="#e6f2ff", font=("Segoe UI", 10)
        )
        c.create_text(
            460, 212, text="0 — never", anchor="nw",
            fill="#9fb8d0", font=("Segoe UI", 9)
        )
        c.create_text(
            40, 238,
            text="The screen turns on again when data returns.",
            anchor="nw", fill="#9fb8d0", font=("Segoe UI", 9)
        )
        c.create_line(40, 262, 620, 262, fill="#23415e")

        # PC display.
        c.create_text(
            40, 278, text="PC display", anchor="nw",
            fill="#6fc3ff", font=("Segoe UI", 11, "bold")
        )
        c.create_line(40, 406, 620, 406, fill="#23415e")

        # Startup and background.
        c.create_text(
            40, 422, text="Startup and background", anchor="nw",
            fill="#6fc3ff", font=("Segoe UI", 11, "bold")
        )
        c.create_text(
            40, 536,
            text="Autostart adds the monitor to Windows startup (HKCU Run).\nThe settings window does not open.",
            anchor="nw", fill="#9fb8d0", font=("Segoe UI", 9), width=580
        )
        c.create_line(40, 592, 620, 592, fill="#23415e")

    def _make_snow(self) -> None:
        self.snow_items = []
        for _ in range(95):
            x = random.uniform(0, 660)
            y = random.uniform(0, 820)
            r = random.choice((0.8, 1.0, 1.3, 1.7))
            item = self.canvas.create_oval(
                x - r, y - r, x + r, y + r,
                fill="#ffffff", outline=""
            )
            self.snow_items.append(
                [item, x, y, random.uniform(0.6, 1.9), r]
            )

    def _start_snow(self) -> None:
        self._snow_after = self.canvas.after(70, self._animate_snow)

    def _animate_snow(self) -> None:
        if not self.theme_var.get():
            self._snow_after = None
            return
        try:
            for entry in self.snow_items:
                item, x, y, speed, r = entry
                y += speed
                if y > 824:
                    y = -2
                    x = random.uniform(0, 660)
                entry[1] = x
                entry[2] = y
                self.canvas.coords(item, x - r, y - r, x + r, y + r)
            self._snow_after = self.canvas.after(70, self._animate_snow)
        except tk.TclError:
            self._snow_after = None

    def open_view_dialog(self) -> None:
        existing = getattr(self, "view_dialog", None)
        try:
            if existing is not None and existing.winfo_exists():
                existing.lift()
                existing.focus_set()
                return
        except tk.TclError:
            pass
        self.view_dialog = ViewDialog(self.root)

    def _read_ui_into_config(self) -> dict | None:
        try:
            interval = float(self.interval_var.get().replace(",", "."))
        except ValueError:
            messagebox.showerror("Error", "The interval must be a number.")
            return None
        if not (0.1 <= interval <= 10.0):
            messagebox.showerror("Error", "The interval must be 0.1–10 sec.")
            return None
        try:
            oled_sleep = int(self.oled_sleep_var.get())
        except ValueError:
            messagebox.showerror("Error", "The OLED timeout must be an integer.")
            return None
        if oled_sleep < 0:
            messagebox.showerror("Error", "The OLED timeout cannot be negative.")
            return None
        if oled_sleep > 86400:
            messagebox.showerror("Error", "The OLED timeout is too large.")
            return None

        cfg = load_config()  # preserve unknown keys if any appear
        cfg.update(
            {
                "port": self.port_var.get().strip(),
                "interval": interval,
                "oled_sleep_after": oled_sleep,
                "wake_pc_display": self.wake_pc_var.get(),
                "keep_pc_display_awake": self.keep_pc_var.get(),
                "start_monitor_on_launch": self.start_on_open_var.get(),
                "autostart": self.autostart_var.get(),
                "newyear_theme": self.theme_var.get(),
            }
        )
        return cfg

    def _save_only(self, show_message: bool = True) -> dict | None:
        cfg = self._read_ui_into_config()
        if cfg is None:
            return None
        save_config(cfg)
        ok, error = set_autostart(cfg["autostart"])
        if not ok:
            messagebox.showerror("Autostart", error)
        self.cfg = cfg
        if show_message:
            messagebox.showinfo("PC Monitor", "Settings saved.")
        return cfg

    def on_save(self) -> None:
        was_running = bool(monitor_pids())
        cfg = self._save_only(show_message=False)
        if cfg is None:
            return
        if was_running:
            stop_monitor()
            time.sleep(0.4)
            start_monitor()
        messagebox.showinfo(
            "PC Monitor",
            "Settings saved."
            + (" Monitor restarted." if was_running else ""),
        )
        self._refresh_status()

    def on_start(self) -> None:
        cfg = self._save_only(show_message=False)
        if cfg is None:
            return
        if monitor_pids():
            stop_monitor()
            time.sleep(0.4)
        if start_monitor():
            messagebox.showinfo("PC Monitor", "Monitor started.")
        else:
            messagebox.showinfo("PC Monitor", "Monitor is already running.")
        self._refresh_status()

    def on_stop(self) -> None:
        stop_monitor()
        send_display_off()
        self._refresh_status()

    def on_wake(self) -> None:
        if wake_display():
            messagebox.showinfo("PC Monitor", "Sent a wake-up signal to the PC display.")
        else:
            messagebox.showwarning(
                "PC Monitor", "Failed to wake the display (Windows required)."
            )

    def _auto_start_monitor(self) -> None:
        if self.cfg["start_monitor_on_launch"] and not monitor_pids():
            start_monitor()
        self._refresh_status()

    def _refresh_status(self) -> None:
        running = bool(monitor_pids())
        self.status_var.set(
            "● Monitor running"
            if running
            else "● Monitor stopped"
        )
        try:
            self.status_label.configure(
                foreground="#1a7f37" if running else "#b42318"
            )
        except tk.TclError:
            return
        self.root.after(1000, self._refresh_status)


class ViewDialog(tk.Toplevel):
    CHECKBOXES = (
        ("show_cpu", "CPU — load (%)"),
        ("show_freq", "CPU frequency"),
        ("show_cpu_graph", "CPU graph"),
        ("show_temp", "CPU temperature"),
        ("show_ram", "RAM — used/total"),
        ("show_ram_graph", "RAM graph"),
        ("show_gpu", "GPU"),
        ("show_net", "NET MIN"),
        ("show_vram", "VRAM (large screens)"),
        ("show_net_speed", "Network speed (large)"),
        ("show_disk", "Disk usage (large)"),
        ("show_fans", "Fan speed (large)"),
        ("show_fps", "FPS (large, RTSS)"),
    )

    def __init__(self, parent):
        super().__init__(parent)
        self.cfg = load_config()
        self.title("Display view")
        self.geometry("620x560")
        self.resizable(False, False)
        self.configure(bg="#000000")
        self.transient(parent)

        self.canvas = tk.Canvas(self, bg="#000000", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)

        self.vars = {}
        for key, _ in self.CHECKBOXES:
            self.vars[key] = tk.BooleanVar(value=self.cfg.get(key, True))
        self.cpu_interval_var = tk.StringVar(
            value=f"{self.cfg['cpu_interval']:.2f}"
        )
        self.snow_enabled = bool(self.cfg.get("newyear_theme", True))
        self.snow_items = []
        self._snow_after = None

        self._build_widgets()
        self._redraw()
        self.protocol("WM_DELETE_WINDOW", self.close)

    def _build_widgets(self) -> None:
        check_style = dict(
            bg="#000000", fg="#e6f2ff", selectcolor="#0b1d2e",
            activebackground="#000000", activeforeground="#ffffff",
            highlightthickness=0, bd=0, anchor="w",
            font=("Segoe UI", 10),
        )
        positions = (
            (30, 112), (330, 112),
            (30, 142), (330, 142),
            (30, 172), (330, 172),
            (30, 202), (330, 202),
            (30, 232), (330, 232),
            (30, 262), (330, 262),
            (30, 292), (330, 292),
        )
        for (key, text), (x, y) in zip(self.CHECKBOXES, positions):
            cb = tk.Checkbutton(
                self, text=text, variable=self.vars[key], **check_style
            )
            cb.place(x=x, y=y)

        tk.Label(
            self, text="CPU update, sec:", bg="#000000", fg="#e6f2ff",
            font=("Segoe UI", 10)
        ).place(x=28, y=342)
        tk.Spinbox(
            self, from_=0.5, to=10.0, increment=0.5,
            textvariable=self.cpu_interval_var, width=10,
            bg="#0b1d2e", fg="#ffffff", insertbackground="#ffffff",
            buttonbackground="#15344f", relief="flat",
            highlightthickness=1, highlightbackground="#3d6487",
            highlightcolor="#6ab0e8", font=("Segoe UI", 10),
        ).place(x=230, y=336)
        tk.Label(
            self, text="0.5 = faster, 10 = slower", bg="#000000", fg="#9fb8d0",
            font=("Segoe UI", 9)
        ).place(x=365, y=342)

        button_style = dict(
            bg="#12314a", fg="#ffffff", activebackground="#1d4a70",
            activeforeground="#ffffff", relief="flat", bd=0,
            highlightthickness=0, padx=14, pady=6, cursor="hand2",
            font=("Segoe UI", 10),
        )
        tk.Button(
            self, text="Save", command=self.save, **button_style
        ).place(x=30, y=430)
        tk.Button(
            self, text="Cancel", command=self.close, **button_style
        ).place(x=135, y=430)

    def _redraw(self) -> None:
        if self._snow_after is not None:
            try:
                self.canvas.after_cancel(self._snow_after)
            except tk.TclError:
                pass
            self._snow_after = None
        self.canvas.delete("all")
        self.snow_items = []
        if self.snow_enabled:
            self._make_snow()
        self._draw_text()
        if self.snow_enabled:
            self._start_snow()

    def _draw_text(self) -> None:
        c = self.canvas
        c.create_text(
            310, 28, text="Display view", fill="#ffffff",
            font=("Segoe UI", 18, "bold"), anchor="center"
        )
        c.create_text(
            310, 54, text="Select what to show on the board's screen.",
            fill="#9fb8d0", font=("Segoe UI", 10), anchor="center"
        )
        c.create_text(
            28, 84, text="Items", anchor="nw",
            fill="#6fc3ff", font=("Segoe UI", 11, "bold")
        )
        c.create_text(
            28, 378,
            text="Graphs hold 60 samples; the window depends on the update interval.\n"
                 "VRAM, network speed, disk, fans and FPS appear on screens 96 px or taller.",
            anchor="nw", fill="#9fb8d0", font=("Segoe UI", 9), width=560
        )
        c.create_line(28, 414, 592, 414, fill="#23415e")

    def _make_snow(self) -> None:
        self.snow_items = []
        for _ in range(60):
            x = random.uniform(0, 620)
            y = random.uniform(0, 560)
            r = random.choice((0.8, 1.0, 1.3, 1.7))
            item = self.canvas.create_oval(
                x - r, y - r, x + r, y + r,
                fill="#ffffff", outline=""
            )
            self.snow_items.append(
                [item, x, y, random.uniform(0.6, 1.9), r]
            )

    def _start_snow(self) -> None:
        self._snow_after = self.canvas.after(70, self._animate_snow)

    def _animate_snow(self) -> None:
        if not self.snow_enabled:
            self._snow_after = None
            return
        try:
            for entry in self.snow_items:
                item, x, y, speed, r = entry
                y += speed
                if y > 564:
                    y = -2
                    x = random.uniform(0, 620)
                entry[1] = x
                entry[2] = y
                self.canvas.coords(item, x - r, y - r, x + r, y + r)
            self._snow_after = self.canvas.after(70, self._animate_snow)
        except tk.TclError:
            self._snow_after = None

    def save(self) -> None:
        try:
            cpu_interval = float(
                self.cpu_interval_var.get().replace(",", ".")
            )
        except ValueError:
            messagebox.showerror("Error", "The CPU interval must be a number.")
            return
        if not (0.5 <= cpu_interval <= 10.0):
            messagebox.showerror(
                "Error", "The CPU interval must be 0.5–10 sec."
            )
            return

        cfg = load_config()
        cfg["cpu_interval"] = cpu_interval
        for key, var in self.vars.items():
            cfg[key] = var.get()
        save_config(cfg)

        was_running = bool(monitor_pids())
        if was_running:
            stop_monitor()
            time.sleep(0.4)
            start_monitor()
        messagebox.showinfo(
            "PC Monitor",
            "View settings saved."
            + (" Monitor restarted." if was_running else ""),
        )
        self.close()

    def close(self) -> None:
        if self._snow_after is not None:
            try:
                self.canvas.after_cancel(self._snow_after)
            except tk.TclError:
                pass
            self._snow_after = None
        self.destroy()


def main() -> int:
    show_start = "--no-start" not in sys.argv
    root = tk.Tk()
    SettingsApp(root, start_monitor_on_open=show_start)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
