"""Entry point for the frozen Windows application.

Modes:
    PCMonitor.exe                 settings window
    PCMonitor.exe --monitor       background statistics monitor
    PCMonitor.exe --mpremote ...  firmware uploader helper
    PCMonitor.exe --esptool ...   MicroPython flash helper
"""

from __future__ import annotations

import sys


def main() -> int:
    args = sys.argv[1:]

    if "--diag" in args:
        import app_paths
        import config

        print("frozen", app_paths.FROZEN)
        print("app_dir", app_paths.APP_DIR)
        print("resource_dir", app_paths.RESOURCE_DIR)
        print("data_dir", app_paths.DATA_DIR)
        print("config", config.CONFIG_PATH, config.CONFIG_PATH.exists())
        print("default_config", config.DEFAULT_CONFIG_PATH, config.DEFAULT_CONFIG_PATH.exists())
        return 0

    if "--monitor" in args:
        sys.argv = [sys.argv[0]] + [arg for arg in args if arg != "--monitor"]
        import monitor_usb

        return monitor_usb.main()

    if "--mpremote" in args:
        index = args.index("--mpremote")
        sys.argv = ["mpremote"] + args[index + 1 :]
        from mpremote.main import main as mpremote_main

        result = mpremote_main()
        return int(result or 0)

    if "--esptool" in args:
        index = args.index("--esptool")
        sys.argv = ["esptool"] + args[index + 1 :]
        from esptool import _main as esptool_main

        result = esptool_main()
        return int(result or 0)

    import settings_gui

    return settings_gui.main()


if __name__ == "__main__":
    sys.exit(main())
