# PC Monitor on ESP32-S3 + OLED 128×64

The display shows CPU load, RAM, GPU, and CPU/GPU temperatures. By default,
data is sent from the PC to the ESP32 twice per second.

The board is currently flashed with **MicroPython** and works over a USB cable:
Wi-Fi, a router, and the PC's IP address are not needed. The project also
includes an alternative Wi-Fi variant based on Arduino.

## Files

- `stats.py` — collects PC statistics.
- `monitor_usb.py` — sends statistics to the ESP32 over a COM port (USB).
- `settings_gui.py` — settings window with monitor start/stop controls.
- `settings.bat` — quick launch for the settings window.
- `config.py`, `config.json` — monitor and window settings.
- `display_control.py` — wakes and keeps the PC display awake.
- `monitor.py` — HTTP server for the Wi-Fi variant.
- `esp32-micropython/` — current firmware:
  - `main.py` — receives JSON over USB and draws it on the OLED;
  - `ssd1306.py` — display driver;
  - `ESP32_GENERIC_S3-20260824-v1.29.0.bin` — MicroPython 1.29.0 image.
- `esp32-usb/` — alternative Arduino firmware (PlatformIO).
- `esp32/pc_monitor_esp32s3/pc_monitor_esp32s3.ino` — Wi-Fi sketch for Arduino IDE.
- `requirements.txt` — Python dependencies.

## Display wiring

| Display | ESP32-S3 |
|---------|----------|
| VCC     | 3.3V |
| GND     | GND |
| SDA     | GPIO 10 |
| SCL     | GPIO 11 |

The firmware uses exactly these pins. If the display does not respond, try
swapping SDA and SCL.

## Running (USB, current variant)

The board must be connected to its native USB port. Install the dependencies
on the PC:

```powershell
cd pc-monitor
pip install -r requirements.txt
```

Start sending statistics:

```powershell
python monitor_usb.py
```

The script auto-detects the ESP32 port (VID `303A`). If there are several ports
or you need a specific one:

```powershell
python monitor_usb.py COM4
```

By default, data is sent **twice per second (0.5 s)**. The CPU frequency is
configured separately — see the settings window and the **View...** dialog. To
update the other stats more often:

```powershell
python monitor_usb.py --interval 0.25
```

A separate CPU interval:

```powershell
python monitor_usb.py --cpu-interval 0.5
```

Press `Ctrl+C` to exit. The board shows statistics while the script is running.

### Settings window

Open the settings window:

```powershell
python settings_gui.py
```

or double-click `settings.bat`.

In the window you can configure:

- COM port (empty — auto-detect);
- update interval for the other stats;
- OLED timeout (0 — never turn off);
- wake the PC display when the monitor starts;
- keep the PC display awake while the monitor runs;
- start the monitor when the settings window opens;
- start the monitor with Windows;
- snow across the whole window background;
- the **View...** button — what to show on the OLED and a separate CPU interval.

Settings are saved in `config.json`; the monitor reads them on startup. If it is
already running, the **Save** button restarts it with the new values. You can
close the settings window — the monitor keeps running in the background. The
**Start monitor** and **Stop monitor** buttons control it manually. **Stop
monitor** also turns the OLED off immediately; starting the monitor turns the
screen back on.

Autostart creates an entry in
`HKCU\Software\Microsoft\Windows\CurrentVersion\Run` named `PC Monitor ESP32`;
only the monitor starts, without a window. You can disable autostart with the
same checkbox in the settings window.

The **Snow on full background** checkbox enables animated snow across the whole
black background of the settings window. Clear it if you do not want snow.

The **View...** button opens a separate window. There you can enable or disable
each OLED item: CPU load, CPU frequency, CPU graph, CPU temperature, RAM,
RAM graph, GPU, and NET MIN. This is also where the separate CPU update interval
is set (0.5–10 s); the other stats use the interval from the main window. The
board updates the CPU and the other blocks according to their own timers.

### If the board is back in the bootloader

You can reflash MicroPython like this:

```powershell
python -m esptool --chip esp32s3 --port COM4 erase_flash
python -m esptool --chip esp32s3 --port COM4 write_flash 0x0 esp32-micropython\ESP32_GENERIC_S3-20260824-v1.29.0.bin
```

If the board is still in the bootloader after flashing (port with PID `1001`),
run:

```powershell
python -m esptool --chip esp32s3 --port COM4 --before no_reset --after watchdog_reset run
```

After that, the board appears as MicroPython CDC (PID `4001`, usually COM4).
Upload the firmware files with:

```powershell
python -m mpremote connect COM4 fs cp esp32-micropython\ssd1306.py :ssd1306.py
python -m mpremote connect COM4 fs cp esp32-micropython\main.py :main.py
python -m mpremote connect COM4 reset
```

### PC sleep mode

If no data arrives from the PC for more than **3 seconds** (the PC is asleep or
the monitor is stopped), the board alternates between two animations: a rotating
wireframe **3D cube** and a scene with a little person firing a beam at a bomb
(then an explosion). Each scene lasts 8 seconds and repeats; USB is still
polled. When data returns, the display shows statistics again. The watchdog
keeps being fed, so the animations are not interrupted by a reboot.

After **60 seconds** without data, the screen turns off (the **Turn display off
after no data, sec** setting in the settings window; `0` disables it). As soon
as data arrives from the PC again, the screen **turns on automatically** and
shows statistics. This also works after a PC reboot if monitor autostart is
enabled.

If you click **Stop monitor** in the settings window or stop `monitor_usb.py`
with `Ctrl+C`, the board immediately receives the `display_off` command and
turns the OLED off without waiting 60 seconds. The screen turns itself back on
when the monitor starts again or when data arrives.

### If the screen hangs

The firmware reboots itself if the USB stream or display drawing throws an
exception. There is also a watchdog: if the display or communication hangs
without an exception, the board reboots after 10 seconds. The sender
`monitor_usb.py` reads the board's responses — its log should contain
`ESP32: RX OK`, then every 5 responses (about every 2.5 seconds at 0.5 s)
`ESP32: RX CPU ... TEMP ...` (this confirms that the board is really updating
the display). `monitor_usb.py` waits for the COM port to appear after a board
reset.

## Variant 2: Wi-Fi (Arduino)

1. On the PC, run:

   ```powershell
   cd pc-monitor
   python monitor.py
   ```

2. Check that `http://<PC_IP>:5000/stats` returns JSON.
3. In `esp32/pc_monitor_esp32s3/pc_monitor_esp32s3.ino`, replace `WIFI_SSID`,
   `WIFI_PASS`, and `STATS_URL`, then upload it from Arduino IDE. The required
   libraries are **U8g2** and **ArduinoJson** (v6 or v7).

The PC and ESP32 must be on the same 2.4 GHz network. Windows Firewall may block
port 5000 — allow Python inbound connections.

## What the display shows

```
CPU 37% 2.90GHz
┌──────────────────────────────┐
│ CPU graph (60 samples)       │
└──────────────────────────────┘
TEMP 43C
RAM 4.3/5.9G 73%
┌──────────────────────────────┐
│ RAM graph (60 samples)       │
└──────────────────────────────┘
GPU 0% N/A
NET MIN 12ms
```

CPU frequency and load are shown at the top. By default they update **twice per
second (0.5 s)** — like the **High** rate in Task Manager; the **View...** window
lets you choose another CPU interval (0.5–10 s). Both graphs hold 60 samples;
the window length depends on the update interval. The grid is 25/50/75%.
`RAM 4.3/5.9G 73%` means used/total and percentage. The temperature may be
`N/A` if the sensor is unavailable. `NET MIN ...` is the minimum ping out of
three quick probes; if the PC has no internet, it shows `NET OFF`. If data stops
arriving, the screen keeps the last values.

### Why values may differ from Task Manager

- **CPU %**: taken from the same Windows counter, `% Processor Utility`, as Task
  Manager; the CPU update interval is 0.5 s by default (change it in the
  **View...** window). Small differences of a few percent are possible only
  because of the sampling moment.
- **CPU frequency**: the current effective frequency is shown (base × %
  performance), not the nominal frequency. On this PC it may be about `2.90GHz`
  instead of `3.16GHz`. Task Manager uses the same Windows counters.
- **RAM**: taken from Windows (used/total); small differences of tens of
  megabytes are possible because of the sampling moment.
- **GPU**: on the integrated Intel G45 we only read `nvidia-smi`/GPUtil, so the
  load is `0%` and the temperature is `N/A`. Task Manager may report the
  integrated graphics differently.

## SSD1306 / SH1106

The **SSD1306** driver (address `0x3C`) is currently used. If your display has an
**SH1106** controller (usually 1.3"), the image may be blank or shifted — you
need the SH1106 driver.

## About temperatures

- **CPU on Windows** — when **SpeedFan** is running, the temperature is read
  from its shared memory (`SFSharedMemory_ALM`), taking the maximum over the
  core sensors (in the SpeedFan config they are named `Core 0`, `Core 1` — the
  `INTEL CORE` section). SpeedFan shows realistic ~45–55 °C; its own `CPU`
  sensor may be `0 °C`, so the core sensors are used.
- If SpeedFan is **installed but not running**, the display shows `TEMP N/A`:
  on this Core2 Duo LibreHardwareMonitor is unreliable (it may show 15–26 °C at
  idle and 60–98 °C under load), so an honest `N/A` is better. Start SpeedFan
  (it runs as administrator) and the temperature appears immediately.
- If SpeedFan is not installed, the fallback is `LibreMonitor.exe`
  (LibreHardwareMonitor CLI) at `C:\pcmon\LibreMonitor.exe`; `CPU Core Max` is
  used. The first batch from LibreMonitor is discarded because it can contain
  garbage (up to ~99 °C).
- **CPU on Linux** is read from `coretemp`/`k10temp` via `psutil`.
- **GPU** is read via `GPUtil` / `nvidia-smi`. Integrated graphics (for example,
  Intel G45) have no separate temperature sensor — the screen shows `N/A`.
- CPU/GPU load still works without temperature sensors.
