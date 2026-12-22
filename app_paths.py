"""Paths used by the source checkout and by the frozen Windows application."""

from __future__ import annotations

import os
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))

def _writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write-test"
        probe.write_text("x", encoding="ascii")
        probe.unlink()
        return True
    except OSError:
        return False


if FROZEN:
    # Onedir build: executable, firmware and README live in the install folder.
    APP_DIR = Path(sys.executable).resolve().parent
    RESOURCE_DIR = APP_DIR
    preferred = Path(os.environ.get("APPDATA") or Path.home()) / "PC Monitor"
    DATA_DIR = preferred if _writable(preferred) else APP_DIR
else:
    APP_DIR = Path(__file__).resolve().parent
    RESOURCE_DIR = APP_DIR
    DATA_DIR = APP_DIR

try:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
except OSError:
    pass

LOG_PATH = DATA_DIR / "monitor-usb.log"
