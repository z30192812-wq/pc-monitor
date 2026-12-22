"""PC display power control (Windows).

wake_display() briefly wakes the display (resets the idle timer and nudges the mouse).
start_keep_awake() keeps the display awake while the thread is alive.
"""

from __future__ import annotations

import os
import threading
import time

ES_CONTINUOUS = 0x80000000
ES_DISPLAY_REQUIRED = 0x00000002
MOUSEEVENTF_MOVE = 0x0001

_keep_stop = None
_keep_thread = None


def _windows_api():
    if os.name != "nt":
        return None
    import ctypes

    return ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL(
        "kernel32", use_last_error=True
    )


def wake_display() -> bool:
    """Wake the PC display if it is in sleep mode."""
    api = _windows_api()
    if api is None:
        return False
    user32, kernel32 = api
    try:
        # Without ES_CONTINUOUS, this resets the display idle timer once.
        kernel32.SetThreadExecutionState(ES_DISPLAY_REQUIRED)
        user32.mouse_event(MOUSEEVENTF_MOVE, 1, 0, 0, 0)
        time.sleep(0.05)
        user32.mouse_event(MOUSEEVENTF_MOVE, -1, 0, 0, 0)
        return True
    except Exception:
        return False


def start_keep_awake() -> bool:
    """Keep the PC display on while the process/thread is alive."""
    global _keep_stop, _keep_thread
    api = _windows_api()
    if api is None:
        return False
    if _keep_thread is not None and _keep_thread.is_alive():
        return True
    _keep_stop = threading.Event()

    def worker():
        _, kernel32 = api
        try:
            while not _keep_stop.is_set():
                kernel32.SetThreadExecutionState(
                    ES_CONTINUOUS | ES_DISPLAY_REQUIRED
                )
                _keep_stop.wait(20.0)
        finally:
            try:
                kernel32.SetThreadExecutionState(ES_CONTINUOUS)
            except Exception:
                pass

    _keep_thread = threading.Thread(
        target=worker, daemon=True, name="keep-display-awake"
    )
    _keep_thread.start()
    return True


def stop_keep_awake() -> None:
    global _keep_stop
    if _keep_stop is not None:
        _keep_stop.set()
