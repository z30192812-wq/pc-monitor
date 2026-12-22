"""PC monitor settings shared by the monitor and the settings window."""

from __future__ import annotations

import json
from pathlib import Path

from app_paths import DATA_DIR, RESOURCE_DIR

CONFIG_PATH = DATA_DIR / "config.json"
DEFAULT_CONFIG_PATH = RESOURCE_DIR / "config.json"

# The installer places a default config.json next to the application. Copy it
# into the per-user data folder on first use.
if not CONFIG_PATH.exists() and DEFAULT_CONFIG_PATH.exists():
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(
            DEFAULT_CONFIG_PATH.read_text(encoding="utf-8"),
            encoding="utf-8",
        )
    except OSError:
        pass

DEFAULTS = {
    "port": "",
    "interval": 0.5,
    "cpu_interval": 0.5,
    "oled_sleep_after": 60,
    "wake_pc_display": True,
    "keep_pc_display_awake": False,
    "start_monitor_on_launch": True,
    "autostart": False,
    "firmware_prompted": False,
    "newyear_theme": True,
    "show_cpu": True,
    "show_freq": True,
    "show_cpu_graph": True,
    "show_temp": True,
    "show_ram": True,
    "show_ram_graph": True,
    "show_gpu": True,
    "show_net": True,
    "show_vram": True,
    "show_net_speed": True,
    "show_disk": True,
    "show_fans": True,
    "show_fps": True,
}


def _as_bool(value, default):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return default


def normalize_config(raw: dict | None) -> dict:
    cfg = DEFAULTS.copy()
    if not isinstance(raw, dict):
        return cfg
    port = raw.get("port", "")
    if isinstance(port, (list, tuple)):
        port = ",".join(str(item).strip() for item in port if str(item).strip())
    cfg["port"] = str(port or "").strip()
    try:
        cfg["interval"] = max(0.1, min(10.0, float(raw.get("interval", 0.5))))
    except (TypeError, ValueError):
        cfg["interval"] = DEFAULTS["interval"]
    try:
        cfg["cpu_interval"] = max(
            0.5, min(10.0, float(raw.get("cpu_interval", 0.5)))
        )
    except (TypeError, ValueError):
        cfg["cpu_interval"] = DEFAULTS["cpu_interval"]
    try:
        cfg["oled_sleep_after"] = max(
            0, int(round(float(raw.get("oled_sleep_after", 60))))
        )
    except (TypeError, ValueError):
        cfg["oled_sleep_after"] = DEFAULTS["oled_sleep_after"]
    for key in (
        "wake_pc_display",
        "keep_pc_display_awake",
        "start_monitor_on_launch",
        "autostart",
        "firmware_prompted",
        "newyear_theme",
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
    ):
        cfg[key] = _as_bool(raw.get(key), DEFAULTS[key])
    return cfg


def load_config(path: Path | None = None) -> dict:
    target = path or CONFIG_PATH
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    return normalize_config(raw)


def save_config(cfg: dict, path: Path | None = None) -> None:
    target = path or CONFIG_PATH
    data = normalize_config(cfg)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
