# PC Monitor on ESP32 + OLED / TFT

[English](README.md) | [Русский](README.ru.md)

[![Release](https://img.shields.io/github/v/release/z30192812-wq/pc-monitor?style=flat-square)](https://github.com/z30192812-wq/pc-monitor/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-2ea44f?style=flat-square)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-0078d4?style=flat-square)](#windows-installer)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776ab?style=flat-square)](#quick-start-download-and-upload)

[![Download installer](https://img.shields.io/badge/Download-Windows%20installer-2ea44f?style=for-the-badge&logo=windows&logoColor=white)](https://github.com/z30192812-wq/pc-monitor/releases/latest)

![PC Monitor](docs/social-preview.png)

A small, practical hardware monitor: the PC sends CPU, RAM, GPU, temperatures,
graphs, and extra metrics to an **ESP32** over USB or Wi-Fi, and the board draws
them on an **OLED or color TFT**. The Windows application includes a first-run
firmware installer, so you do not need to use `mpremote` by hand.

The board runs **MicroPython**. USB works without a router or IP address; an
optional Wi-Fi/UDP mode and an Arduino Wi-Fi variant are also included.

**If this project is useful, please give it a ⭐ — it helps other people find
it.** Contributions, display tests, and board reports are welcome.

## Windows installer

Download `PC-Monitor-Setup-1.2.0.exe` from the
[Releases](https://github.com/z30192812-wq/pc-monitor/releases) page. The
installer:

- needs no Python — the application and firmware tools are bundled;
- installs per-user to `%LOCALAPPDATA%\Programs\PC Monitor`;
- creates Start Menu and optional desktop shortcuts;
- can start the monitor automatically after Windows signs in (enabled by
  default; uncheck **Start the monitor automatically** during setup if you do
  not want it);
- finds ESP32 boards automatically — leave **COM ports** empty and the monitor
  scans for Espressif USB devices, common USB-UART bridges, and reconnects
  when the board reappears;
- includes the MicroPython firmware, display drivers, and ESP32-S3 image;
- keeps settings in `%APPDATA%\PC Monitor` (or next to the application if that
  folder is not writable).

The first run still offers to upload the firmware to the board. If Windows
shows an unsigned-app warning, choose **More info → Run anyway**; the installer
is not code-signed.

The source instructions below remain available for development or portable use.

## Screenshots

| Settings | Display view |
|---|---|
| <img src="docs/settings.png" width="360" alt="PC Monitor settings window"> | <img src="docs/view.png" width="360" alt="Display item toggles"> |

| First-run firmware installer |
|---|
| <img src="docs/setup.png" width="360" alt="Install firmware dialog"> |

## Quick start: download and upload

On the **first launch** the settings window offers to install the firmware on
the board. Connect the ESP32 by USB, choose its COM port and click **Install**.
The same dialog can be reopened later with the **Install firmware...** button.

The manual steps below do the same thing:

1. Download the repository:
   - on GitHub click **Code → Download ZIP**;
   - or clone it: `git clone https://github.com/z30192812-wq/pc-monitor.git`.
2. On the PC, install the requirements:

   ```powershell
   cd pc-monitor
   python -m pip install -r requirements.txt
   python -m pip install mpremote esptool
   ```

3. Flash MicroPython **only if the board does not have it**. The bundled image
   is for ESP32-S3:

   ```powershell
   python -m esptool --chip esp32s3 --port COM4 erase_flash
   python -m esptool --chip esp32s3 --port COM4 write_flash 0x0 esp32-micropython\ESP32_GENERIC_S3-20260824-v1.29.0.bin
   ```

   For another ESP board, download its MicroPython build and use the matching
   `--chip` value.

4. Stop the monitor, then upload the firmware files (replace `COM4` with your
   board's port):

   ```powershell
   python -m mpremote connect COM4 fs cp esp32-micropython\ssd1306.py :ssd1306.py
   python -m mpremote connect COM4 fs cp esp32-micropython\sh1106.py :sh1106.py
   python -m mpremote connect COM4 fs cp esp32-micropython\sh1107.py :sh1107.py
   python -m mpremote connect COM4 fs cp esp32-micropython\st7789.py :st7789.py
   python -m mpremote connect COM4 fs cp esp32-micropython\ili9341.py :ili9341.py
   python -m mpremote connect COM4 fs cp esp32-micropython\st7735.py :st7735.py
   python -m mpremote connect COM4 fs cp esp32-micropython\ssd1351.py :ssd1351.py
   python -m mpremote connect COM4 fs cp esp32-micropython\display.json :display.json
   python -m mpremote connect COM4 fs cp esp32-micropython\main.py :main.py
   python -m mpremote connect COM4 reset
   ```

5. Start the monitor:

   ```powershell
   python monitor_usb.py
   ```

   Or run `settings.bat` for the settings window.

For another ESP board, the same firmware files are used; set the OLED pins and
size in `display.json` if the defaults do not match. On the board, `main.py` is
the only file that needs to start automatically at boot.

## First-run firmware installer

The first time `settings_gui.py` starts, it opens **Install firmware**:

- it lists the available COM ports and preselects an ESP32 port;
- **Install** stops the monitor, uploads all firmware files, and restarts the
  board;
- the optional **Flash MicroPython first** checkbox erases the board flash and
  writes the bundled ESP32-S3 MicroPython image, then uploads the files;
- **I already have it** marks the setup as done;
- **Later** closes the dialog; the **Install firmware...** button in the main
  window remains available for later.

The setup state is stored as `firmware_prompted` in `config.json`, so the
automatic prompt is shown only once. The installer needs `mpremote` (and
`esptool` for the flash option); both are listed in `requirements.txt`. Flashing
MicroPython erases all board data, including a previously configured
`wifi.json`.

## Files

- `stats.py` — collects PC statistics.
- `monitor_usb.py` — sends statistics to ESP boards over USB and/or Wi-Fi/UDP.
- `udp_bridge.py` — LAN broadcast/discovery helper for the Wi-Fi mode.
- `settings_gui.py` — settings window with monitor start/stop controls.
- `firmware_installer.py` — first-run firmware upload/flash helpers.
- `app_entry.py`, `app_paths.py` — frozen Windows entry point and data paths.
- `packaging/` — PyInstaller/Inno Setup build files, icon, and default config.
- `settings.bat` — quick launch for the settings window.
- `config.py`, `config.json` — monitor and window settings.
- `display_control.py` — wakes and keeps the PC display awake.
- `monitor.py` — HTTP server for the Wi-Fi variant.
- `esp32-micropython/` — current firmware:
  - `main.py` — receives JSON over USB and draws it on the OLED;
  - `ssd1306.py` — SSD1306/SSD1309 driver;
  - `sh1106.py` — SH1106 driver;
  - `sh1107.py` — SH1107 driver (128×128 / 128×64, based on Peter Lumb's MIT-licensed driver);
  - `st7789.py` — ST7789 color TFT driver (SPI, RGB565);
  - `ili9341.py` — ILI9341 color TFT driver (uses the ST7789 base);
  - `st7735.py` — ST7735 color TFT driver (uses the ST7789 base);
  - `ssd1351.py` — SSD1351 color OLED driver (128×128);
  - `display.json` — display driver, size, address, rotation, and pins;
  - `wifi.json.example` — Wi-Fi credentials template for the network mode;
  - `ESP32_GENERIC_S3-20260824-v1.29.0.bin` — MicroPython 1.29.0 image for
    ESP32-S3 (other boards need their own MicroPython build).
- `esp32-usb/` — alternative Arduino firmware (PlatformIO).
- `esp32/pc_monitor_esp32s3/pc_monitor_esp32s3.ino` — Wi-Fi sketch for Arduino IDE.
- `requirements.txt` — Python dependencies.

## Display wiring

| Display | ESP32-S3 (default) |
|---------|----------|
| VCC     | 3.3V |
| GND     | GND |
| SDA     | GPIO 10 |
| SCL     | GPIO 11 |

The MicroPython firmware reads the OLED settings from `display.json` on the
board. If `sda` or `scl` is `null`, it uses the board defaults below:

| Board | SDA | SCL |
|-------|-----|-----|
| ESP32-S3 | 10 | 11 |
| ESP32-S2 | 8 | 9 |
| ESP32-C3 / C6 / H2 | 8 | 9 |
| ESP32-C2 / C5 / H4 / P4 | 8 | 9 |
| ESP32 (classic) | 21 | 22 |
| ESP8266 | 4 | 5 |

These are only defaults; check your board's pinout and wiring. Put explicit
numbers in `display.json` if your wiring differs. If the display does not
respond, try swapping SDA and SCL.

Example `display.json` for a 1.3" SH1106 display:

```json
{
  "driver": "sh1106",
  "width": 128,
  "height": 64,
  "sda": 10,
  "scl": 11,
  "addr": 60,
  "rotate": false
}
```

`addr` is decimal (`60` = `0x3C`, `61` = `0x3D`). The firmware also tries the
other address if initialization fails.

Example `display.json` for an ST7789 240×240 color TFT (SPI pins are examples;
match them to your wiring):

```json
{
  "driver": "st7789",
  "width": 240,
  "height": 240,
  "sck": 12,
  "mosi": 11,
  "cs": 10,
  "dc": 9,
  "rst": 8,
  "bl": 7,
  "spi_id": 1,
  "baud": 40000000
}
```

ST7789 wiring: VCC 3.3V, GND, SCK, MOSI, CS, DC, RST, and optionally BL
(backlight). Use the same pin names in `display.json`.

Other color controllers use the same `sck`/`mosi`/`cs`/`dc`/`rst`/`bl` fields:

- `"driver": "ili9341"`, width 240, height 320;
- `"driver": "st7735"`, width 128, height 160;
- `"driver": "ssd1351"`, width 128, height 128 (`cs`, `dc`, and `rst` are required).

## Hardware support

### OLED controllers and sizes

The MicroPython firmware includes drivers for:

- **SSD1306** (and **SSD1309**, which uses the `ssd1306` driver);
- **SH1106**;
- **SH1107** (128×128 and 128×64);
- **ST7789** color TFT (240×240, 240×320, 135×240, 128×128) over SPI;
- **ILI9341** color TFT (240×320) over SPI;
- **ST7735** color TFT (128×160) over SPI;
- **SSD1351** color OLED (128×128) over SPI.

On color displays, values turn **yellow from 80** and **red from 90** (for CPU,
temperature, RAM, GPU, ping, VRAM, and disk). The same thresholds color the
graphs.

The layout adapts to the configured `width` and `height`:

- 128×64 — full layout (CPU line, both graphs, TEMP, RAM, GPU, NET);
- 128×32 / 64×48 / 64×32 — compact text layout; graphs are shown only when all
  text items are hidden;
- 128×128 — full layout with taller graphs.

The **minimum supported resolution is 64×32** (compact text only; graphs appear
when all text items are hidden). The full interface requires at least 128×64.
Only **SSD1306 128×64 on ESP32-S3** has been physically tested. SH1106, SH1107,
ST7789, ILI9341, ST7735, SSD1351, and the other sizes are implemented but
should be verified on your display. The color components were imported and
instantiated on the board, but no physical color panel was available. ST7735
128×160 uses the common 0,0 offset; some modules need a small offset.
SSD1327 and other controllers are not included in the MicroPython drivers; the
Arduino/U8g2 variant can use the matching U8g2 constructor.

### ESP boards

The same MicroPython firmware is intended for boards with an I2C OLED and a
USB/UART serial connection:

- ESP32, ESP32-S2, ESP32-S3, ESP32-C3, ESP32-C6, ESP32-H2;
- ESP32-C2, ESP32-C5, ESP32-H4, ESP32-P4 — experimental profiles using
  GPIO 8/9 for I2C; set `sda`/`scl` explicitly if your board differs;
- ESP8266 is experimental (no watchdog by default; use a USB-UART adapter and
  the pin defaults above).

The firmware uses hardware I2C first, then falls back to `SoftI2C`; the
watchdog and USB polling are also guarded for boards that lack those APIs.
The PC sender does not care which board model is connected.

Newer chips may require a custom MicroPython build if no official port exists
yet. The firmware itself is board-independent: only the I2C pins, display
driver, and display size in `display.json` differ.

## Running (USB, current variant)

Connect the board over USB: native USB on ESP32-S2/S3/C3, or the USB-UART
port on classic ESP32/ESP8266. Install the dependencies on the PC:

```powershell
cd pc-monitor
pip install -r requirements.txt
```

Start sending statistics:

```powershell
python monitor_usb.py
```

The script auto-detects all ESP32 USB ports (VID `303A`) and sends to every one
of them. To target specific ports, pass a comma-separated list:

```powershell
python monitor_usb.py COM4
python monitor_usb.py COM4,COM5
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

### Multiple ESP boards

Leave the `COM ports` field empty to send to **every** detected ESP32 USB port,
or enter a list such as `COM4,COM5`. All boards receive the same statistics, so
each ESP/OLED pair can be placed in a different room or used with a different
display configuration in its own `display.json`. The monitor reconnects a port
automatically and picks up newly connected ESP boards while it is running.

The same list can be passed on the command line:

```powershell
python monitor_usb.py COM4,COM5
```

### Wi-Fi / UDP mode

The board can also receive statistics over the local network, without a COM
port or a hard-coded PC IP address.

1. Copy `wifi.json.example` to `esp32-micropython/wifi.json` and set your SSID
   and password.
2. Upload it to the board as `wifi.json`:

   ```powershell
   python -m mpremote connect COM4 fs cp esp32-micropython\wifi.json :wifi.json
   ```

3. Start the PC sender:

   ```powershell
   python monitor_usb.py
   ```

   Use `--wifi-only` if the board is not connected over USB at all:

   ```powershell
   python monitor_usb.py --wifi-only
   ```

The PC broadcasts the JSON statistics on UDP port **5005**. On startup the
board broadcasts `PCMON_DISCOVER`; the PC answers `PCMON_HERE`, and the board
prints `PC FOUND`. The board listens on the same port, so no PC IP is needed.

USB and Wi-Fi can both be enabled. If `wifi.json` is present and Wi-Fi data is
arriving, the board uses it and ignores duplicate USB updates; if Wi-Fi is not
configured or stops working, USB remains active. Windows Firewall may ask for
permission for UDP port 5005 — allow it on private networks.

### Settings window

Open the settings window:

```powershell
python settings_gui.py
```

or double-click `settings.bat`.

In the window you can configure:

- COM ports, comma-separated (empty — all ESP boards);
- update interval for the other stats;
- OLED timeout (0 — never turn off);
- wake the PC display when the monitor starts;
- keep the PC display awake while the monitor runs;
- start the monitor when the settings window opens;
- start the monitor with Windows;
- snow across the whole window background;
- the **Install firmware...** button — upload the MicroPython files again, with
  an optional ESP32-S3 MicroPython flash;
- the **View...** button — what to show on the OLED and a separate CPU interval.

Settings are saved in `config.json`; the monitor reads them on startup. If it is
already running, the **Save** button restarts it with the new values. You can
close the settings window — the monitor keeps running in the background. The
**Start monitor** and **Stop monitor** buttons control it manually. **Stop
monitor** also turns the OLED off immediately on every connected board; starting
the monitor turns the screens back on.

Autostart creates an entry in
`HKCU\Software\Microsoft\Windows\CurrentVersion\Run` named `PC Monitor ESP32`;
only the monitor starts, without a window. You can disable autostart with the
same checkbox in the settings window.

The **Snow on full background** checkbox enables animated snow across the whole
black background of the settings window. Clear it if you do not want snow.

The **View...** button opens a separate window. There you can enable or disable
each display item: CPU load, CPU frequency, CPU graph, CPU temperature, RAM,
RAM graph, GPU, NET MIN, VRAM, network speed, disk usage, fan speed, and FPS.
This is also where the separate CPU update interval is set (0.5–10 s); the other
stats use the interval from the main window. The board updates the CPU and the
other blocks according to their own timers.

VRAM, network speed, disk, fan speed, and FPS are shown only on screens **96 px
or taller**; on the usual 128×64 OLED the display stays compact. Fan speed comes
from SpeedFan and FPS from RivaTuner Statistics Server (RTSS); if those programs
are not running, the corresponding line shows `N/A`. VRAM comes from
GPUtil/nvidia-smi. Network speed is shown in KiB/s (`NET D… U…K`).

### If the board is back in the bootloader

For **ESP32-S3**, you can reflash MicroPython like this (use the matching
`--chip` and firmware image for other boards):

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
python -m mpremote connect COM4 fs cp esp32-micropython\sh1106.py :sh1106.py
python -m mpremote connect COM4 fs cp esp32-micropython\sh1107.py :sh1107.py
python -m mpremote connect COM4 fs cp esp32-micropython\display.json :display.json
python -m mpremote connect COM4 fs cp esp32-micropython\main.py :main.py
python -m mpremote connect COM4 reset
```

Edit `display.json` for your display size, controller, and pins before copying
it to the board. If you only use the default SSD1306 128×64 on ESP32-S3, the
prepared file already works.

### PC sleep mode

If no data arrives from the PC for more than **3 seconds** (the PC is asleep or
the monitor is stopped), the board shows a rotating wireframe **3D cube**. On a
128×64 display it alternates with a scene showing a little person firing a beam
at a bomb (then an explosion); each scene lasts 8 seconds and repeats. Smaller
or differently sized displays use the cube scene only. USB is still polled.
When data returns, the display shows statistics again. The watchdog keeps being
fed, so the animations are not interrupted by a reboot.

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
`ESP32[COM4]: RX OK`, then every 5 responses (about every 2.5 seconds at 0.5 s)
`ESP32[COM4]: RX CPU ... TEMP ...` (this confirms that the board is really
updating the display). `monitor_usb.py` waits for the COM port to appear after a
board reset.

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

On screens 96 px or taller, additional lines appear below the usual ones:
`VRAM 1.2/8.0G`, `NET D120 U30K`, `DISK 73%`, `FAN 1200RPM`, and `FPS 60`.
Each can be turned off in the **View...** window.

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

## SSD1306 / SH1106 / SH1107 / SSD1309

The **SSD1306**, **SH1106**, and **SH1107** drivers are included. Select the
controller in `display.json`:

- `ssd1306` — SSD1306 (also used for SSD1309);
- `sh1106` — SH1106 (usually 1.3");
- `sh1107` — SH1107 (128×128 / 128×64);
- `ssd1309` — alias of the SSD1306 driver.

Address `0x3C` (`60`) is the default; `0x3D` (`61`) is also common. If the
display is blank, first check the address, then the driver and wiring.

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

## Building the Windows installer

Build requirements:

- Windows 10/11 x64;
- Python 3.10+ with the packages from `requirements.txt`;
- PyInstaller (`python -m pip install pyinstaller`);
- Inno Setup 6 (`winget install JRSoftware.InnoSetup`).

Build from the `pc-monitor` directory:

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
```

The script builds the standalone application with PyInstaller and then the
installer with Inno Setup. Results:

- `dist\PCMonitor\` — application folder;
- `dist\PC-Monitor-Setup-1.2.0.exe` — installer.

Use `-SkipInstaller` to build only the application folder.

## Credits

The SH1107 driver is based on [peter-l5/SH1107](https://github.com/peter-l5/SH1107)
(MIT license; the license header is preserved in `sh1107.py`). The SSD1306 driver
is derived from the MicroPython SSD1306 driver. The ST7789/ILI9341/ST7735
framebuf base is derived from
[echo-lalia/st7789fbuf](https://github.com/echo-lalia/st7789fbuf) (MIT). The
SSD1351 driver is based on
[rdagger/micropython-ssd1351](https://github.com/rdagger/micropython-ssd1351)
(MIT).
