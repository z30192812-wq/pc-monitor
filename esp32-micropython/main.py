"""PC monitor: ESP32-S3 + OLED 128x64, data arrives over USB (stdin).

Display pins: SDA = GPIO 10, SCL = GPIO 11.
Run monitor_usb.py on the PC; by default data arrives twice per second,
and the CPU and other update intervals can be changed in settings.

Screen:
  CPU 37% 2.90GHz
  [CPU graph, 60 samples]
  TEMP 43C
  RAM 4.3/5.9G 73%
  [RAM graph, 60 samples]
  GPU 0% N/A
  NET MIN 12ms

If no data arrives for more than 3 seconds (the PC is asleep), the display
alternates between a wireframe 3D cube and a scene where a little person
fires a beam at a bomb.
"""

import json
import math
import os
import sys
import time

import machine
try:
    import uselect
except ImportError:
    import select as uselect

try:
    from machine import I2C, Pin, SoftI2C, SPI
except ImportError:
    from machine import I2C, Pin
    SoftI2C = getattr(machine, "SoftI2C", None)
    SPI = getattr(machine, "SPI", None)

import ssd1306


DISPLAY_DEFAULTS = {
    "driver": "ssd1306",
    "width": 128,
    "height": 64,
    "sda": None,
    "scl": None,
    "addr": 0x3C,
    "rotate": False,
    # SPI color displays (e.g. ST7789):
    "sck": None,
    "mosi": None,
    "cs": None,
    "dc": None,
    "rst": None,
    "bl": None,
    "spi_id": 1,
    "baud": 40000000,
}


def _board_pins():
    try:
        name = os.uname().machine.lower()
    except Exception:
        name = ""
    if "esp8266" in name:
        return 4, 5
    if "esp32s3" in name or "esp32-s3" in name:
        return 10, 11
    if "esp32s2" in name or "esp32-s2" in name:
        return 8, 9
    if "esp32c3" in name or "esp32-c3" in name:
        return 8, 9
    if "esp32c6" in name or "esp32-c6" in name:
        return 8, 9
    if "esp32h2" in name or "esp32-h2" in name:
        return 8, 9
    if "esp32c2" in name or "esp32-c2" in name:
        return 8, 9
    if "esp32c5" in name or "esp32-c5" in name:
        return 8, 9
    if "esp32h4" in name or "esp32-h4" in name:
        return 8, 9
    if "esp32p4" in name or "esp32-p4" in name:
        return 8, 9
    return 21, 22


def _load_display_config():
    cfg = DISPLAY_DEFAULTS.copy()
    try:
        with open("display.json") as f:
            raw = json.load(f)
    except Exception:
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    if "driver" in raw:
        cfg["driver"] = str(raw["driver"]).lower()
    for key in ("width", "height", "addr"):
        if key in raw:
            try:
                cfg[key] = int(raw[key])
            except Exception:
                pass
    for key in ("sda", "scl", "sck", "mosi", "cs", "dc", "rst", "bl"):
        if key in raw and raw[key] is not None:
            try:
                cfg[key] = int(raw[key])
            except Exception:
                pass
    for key in ("spi_id", "baud"):
        if key in raw:
            try:
                cfg[key] = int(raw[key])
            except Exception:
                pass
    cfg["rotate"] = bool(raw.get("rotate", False))
    if cfg["sda"] is None or cfg["scl"] is None:
        default_sda, default_scl = _board_pins()
        if cfg["sda"] is None:
            cfg["sda"] = default_sda
        if cfg["scl"] is None:
            cfg["scl"] = default_scl
    return cfg


def _make_i2c(sda, scl):
    try:
        return I2C(0, sda=Pin(sda), scl=Pin(scl), freq=400000)
    except Exception:
        if SoftI2C is None:
            raise
        return SoftI2C(sda=Pin(sda), scl=Pin(scl), freq=400000)


def _load_wifi_config():
    """Return (ssid, password) from wifi.json, or None if not configured."""
    try:
        with open("wifi.json") as f:
            raw = json.load(f)
    except Exception:
        return None
    if not isinstance(raw, dict):
        return None
    ssid = str(raw.get("ssid") or "")
    password = str(raw.get("password") or "")
    if not ssid or ssid.upper() == "YOUR_WIFI":
        return None
    return ssid, password


def _start_wifi(cfg):
    """Join Wi-Fi and listen for UDP stats broadcasts on port 5005."""
    if not cfg:
        return None
    try:
        import network
        import socket
    except ImportError:
        print("WiFi unavailable")
        return None
    global wifi_wlan
    ssid, password = cfg
    try:
        wifi_wlan = network.WLAN(network.STA_IF)
        wifi_wlan.active(True)
        if not wifi_wlan.isconnected():
            wifi_wlan.connect(ssid, password)
            deadline = time.ticks_ms() + 15000
            while not wifi_wlan.isconnected():
                if time.ticks_diff(time.ticks_ms(), deadline) >= 0:
                    break
                time.sleep(0.25)
        if not wifi_wlan.isconnected():
            print("WIFI FAIL", ssid)
            return None
        print("WIFI OK", wifi_wlan.ifconfig()[0])
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            except Exception:
                pass
            sock.bind(("", 5005))
            sock.setblocking(False)
            try:
                sock.sendto(b"PCMON_DISCOVER", ("255.255.255.255", 5005))
            except Exception:
                pass
            return sock
        except Exception as exc:
            print("WIFI FAIL", exc)
            try:
                sock.close()
            except Exception:
                pass
            return None
    except Exception as exc:
        print("WIFI FAIL", exc)
        return None


def _pin_out(value):
    if value is None:
        return None
    return Pin(value, Pin.OUT)


def _init_ssd1351(cfg):
    if SPI is None:
        raise RuntimeError("SPI is not available")
    for key in ("sck", "mosi", "cs", "dc", "rst"):
        if cfg.get(key) is None:
            raise RuntimeError("SSD1351 needs %s in display.json" % key)
    import ssd1351

    spi = SPI(
        cfg.get("spi_id", 1),
        baudrate=cfg.get("baud", 16000000),
        sck=Pin(cfg["sck"]),
        mosi=Pin(cfg["mosi"]),
    )
    return ssd1351.SSD1351(
        spi,
        Pin(cfg["cs"], Pin.OUT),
        Pin(cfg["dc"], Pin.OUT),
        Pin(cfg["rst"], Pin.OUT),
        cfg["width"],
        cfg["height"],
    )


def _init_st7789(cfg):
    if SPI is None:
        raise RuntimeError("SPI is not available")
    if cfg.get("sck") is None or cfg.get("mosi") is None or cfg.get("dc") is None:
        raise RuntimeError("Color display needs sck, mosi and dc in display.json")
    if cfg["driver"] == "ili9341":
        import ili9341
        cls = ili9341.ILI9341
    elif cfg["driver"] == "st7735":
        import st7735
        cls = st7735.ST7735
    else:
        import st7789
        cls = st7789.ST7789

    spi = SPI(
        cfg.get("spi_id", 1),
        baudrate=cfg.get("baud", 40000000),
        sck=Pin(cfg["sck"]),
        mosi=Pin(cfg["mosi"]),
    )
    return cls(
        spi,
        cfg["width"],
        cfg["height"],
        reset=_pin_out(cfg.get("rst")),
        dc=_pin_out(cfg["dc"]),
        cs=_pin_out(cfg.get("cs")),
        backlight=_pin_out(cfg.get("bl")),
        rotation=0,
    )


def _init_display(cfg):
    width = cfg["width"]
    height = cfg["height"]
    addr = cfg["addr"]
    driver = cfg["driver"]
    if driver in ("st7789", "ili9341", "st7735"):
        return _init_st7789(cfg)
    if driver == "ssd1351":
        return _init_ssd1351(cfg)
    i2c = _make_i2c(cfg["sda"], cfg["scl"])
    if driver == "sh1106":
        import sh1106
        cls = sh1106.SH1106_I2C
    elif driver == "sh1107":
        import sh1107
        try:
            return sh1107.SH1107_I2C(width, height, i2c, address=addr)
        except OSError:
            alt = 0x3D if addr == 0x3C else 0x3C
            print("OLED address", hex(addr), "failed, trying", hex(alt))
            return sh1107.SH1107_I2C(width, height, i2c, address=alt)
    else:
        if driver not in ("ssd1306", "ssd1309"):
            print("Unknown driver", driver, "- using ssd1306")
        cls = ssd1306.SSD1306_I2C
    try:
        return cls(width, height, i2c, addr=addr)
    except OSError:
        alt = 0x3D if addr == 0x3C else 0x3C
        print("OLED address", hex(addr), "failed, trying", hex(alt))
        return cls(width, height, i2c, addr=alt)


DISPLAY = _load_display_config()
SCREEN_W = DISPLAY["width"]
SCREEN_H = DISPLAY["height"]
TEXT_COLS = SCREEN_W // 8
FULL_ANIMATIONS = (
    SCREEN_W == 128
    and SCREEN_H == 64
    and DISPLAY["driver"] not in ("st7789", "ili9341", "st7735", "ssd1351")
)
LARGE_SCREEN = SCREEN_H >= 96
COLOR_DISPLAY = DISPLAY["driver"] in ("st7789", "ili9341", "st7735", "ssd1351")
if COLOR_DISPLAY:
    C_BG = 0x0000
    C_FG = 0xFFFF
    C_WARN = 0xFFE0       # yellow
    C_CRIT = 0xF800       # red
    C_GRID = 0x4208       # dark grey
else:
    C_BG = 0
    C_FG = 1
    C_WARN = 1
    C_CRIT = 1
    C_GRID = 1
WARN_LEVEL = 80
CRIT_LEVEL = 90

oled = _init_display(DISPLAY)
try:
    if DISPLAY["rotate"] and not COLOR_DISPLAY:
        oled.rotate(1)
except Exception:
    pass
if COLOR_DISPLAY:
    print(
        "DISPLAY %s %dx%d SPI sck=%s mosi=%s dc=%s"
        % (
            DISPLAY["driver"],
            SCREEN_W,
            SCREEN_H,
            DISPLAY["sck"],
            DISPLAY["mosi"],
            DISPLAY["dc"],
        )
    )
else:
    print(
        "OLED %s %dx%d SDA%d SCL%d"
        % (
            DISPLAY["driver"],
            SCREEN_W,
            SCREEN_H,
            DISPLAY["sda"],
            DISPLAY["scl"],
        )
    )

def screen_off():
    try:
        if hasattr(oled, "poweroff"):
            oled.poweroff()
        else:
            oled.sleep_mode(True)
    except Exception:
        pass


def screen_on():
    try:
        if hasattr(oled, "poweron"):
            oled.poweron()
        else:
            oled.sleep_mode(False)
    except Exception:
        pass


# Two history graphs: 60 samples each. The window length depends on
# the selected CPU and other update intervals.
GRAPH_X = 1
GRAPH_W = SCREEN_W - 2
GRAPH_SAMPLES = 60
cpu_history = [0] * GRAPH_SAMPLES
ram_history = [0] * GRAPH_SAMPLES

# Screen state and View settings coming from the PC.
full_interval_ms = 500
cpu_interval_ms = 500
stats_initialized = False
last_cpu_update = 0
last_full_update = 0
cur_cpu = 0
cur_freq = 0
cur_cput = 0
cur_ram = 0
cur_ram_used_mb = 0
cur_ram_total_mb = 0
cur_gpu = 0
cur_gput = 0
cur_net_ok = 0
cur_net_ms = 0
cur_vram_used_mb = 0
cur_vram_total_mb = 0
cur_net_up = 0
cur_net_down = 0
cur_disk = 0
cur_fan = 0
cur_fps = 0
show_cpu = True
show_freq = True
show_cpu_graph = True
show_temp = True
show_ram = True
show_ram_graph = True
show_gpu = True
show_net = True
show_vram = True
show_net_speed = True
show_disk = True
show_fans = True
show_fps = True


def show_message(line1, line2=""):
    max_cols = max(1, TEXT_COLS)
    if len(line1) > max_cols:
        line1 = "PC" if line1 == "PC Monitor" else line1[:max_cols]
    if len(line2) > max_cols:
        if line2 == "Waiting USB data" and max_cols >= 8:
            line2 = "Wait USB"
        else:
            line2 = line2[:max_cols]
    line1_y = max(0, SCREEN_H // 2 - 10)
    line2_y = min(SCREEN_H - 8, line1_y + 16) if line2 else 0
    oled.fill(C_BG)
    oled.text(
        line1,
        max(0, (SCREEN_W - len(line1) * 8) // 2),
        line1_y,
        C_FG,
    )
    if line2:
        oled.text(
            line2,
            max(0, (SCREEN_W - len(line2) * 8) // 2),
            line2_y,
            C_FG,
        )
    oled.show()


def draw_graph(history, top, height, color=None):
    """Full-width graph. top is the top edge, height is the inner height."""
    if height < 1 or GRAPH_W < 2:
        return
    if color is None:
        color = C_FG
    oled.rect(0, top, SCREEN_W, height + 2, color)
    inner_y = top + 1
    count = len(history)
    span = GRAPH_W - 1

    # Interpolate the history across the graph width to get a smooth area,
    # like Task Manager.
    for x in range(GRAPH_X, GRAPH_X + GRAPH_W):
        if count > 1:
            pos = (x - GRAPH_X) * (count - 1) / span
        else:
            pos = count - 1
        index = int(pos)
        frac = pos - index
        if index >= count - 1:
            value = history[count - 1]
        else:
            value = history[index] + (history[index + 1] - history[index]) * frac
        bar = int(value * height / 100)
        if bar > 0:
            oled.fill_rect(x, inner_y + height - bar, 1, bar, color)

    # 25/50/75% grid; on color screens use a dark grid, on mono XOR keeps it
    # visible on both filled and empty background.
    for percent in (25, 50, 75):
        y = inner_y + height - (height * percent // 100)
        for x in range(GRAPH_X, GRAPH_X + GRAPH_W, 8):
            if COLOR_DISPLAY:
                oled.pixel(x, y, C_GRID)
            else:
                oled.pixel(x, y, oled.pixel(x, y) ^ 1)


def _value_color(value):
    if value >= CRIT_LEVEL:
        return C_CRIT
    if value >= WARN_LEVEL:
        return C_WARN
    return C_FG


def _fit(text):
    return text[:max(1, TEXT_COLS)]


def _freq_full(freq):
    if freq <= 0:
        return "N/A"
    if freq >= 10000:
        return "%dGHz" % (freq // 1000)
    return "%d.%02dGHz" % (freq // 1000, (freq % 1000) // 10)


def _freq_short(freq):
    if freq <= 0:
        return "N/A"
    return "%dG" % ((freq + 500) // 1000)


def _cpu_text():
    cols = TEXT_COLS
    if show_cpu and show_freq:
        if cur_freq <= 0:
            if cols >= 12:
                return _fit("CPU %d%% N/A" % cur_cpu)
            return _fit("CPU %d%%" % cur_cpu)
        if cols >= 16:
            return _fit("CPU %d%% %s" % (cur_cpu, _freq_full(cur_freq)))
        if cols >= 13:
            return _fit(
                "CPU %d%% %d.%dG"
                % (
                    cur_cpu,
                    cur_freq // 1000,
                    ((cur_freq % 1000) // 100),
                )
            )
        if cols >= 11:
            return _fit("CPU %d%% %s" % (cur_cpu, _freq_short(cur_freq)))
        return _fit("CPU %d%%" % cur_cpu)
    if show_cpu:
        return _fit("CPU %d%%" % cur_cpu)
    if show_freq:
        if cur_freq <= 0:
            return _fit("CPU N/A")
        if cols >= 11:
            return _fit("CPU %s" % _freq_full(cur_freq))
        return _fit("CPU %s" % _freq_short(cur_freq))
    return None


def _temp_text():
    if cur_cput > 0:
        text = "TEMP %dC" % cur_cput
        if len(text) <= TEXT_COLS:
            return text
        return _fit("T%dC" % cur_cput)
    if TEXT_COLS >= 8:
        return _fit("TEMP N/A")
    return _fit("T N/A")


def _ram_text():
    cols = TEXT_COLS
    if cur_ram_total_mb > 0:
        used_tenths = (cur_ram_used_mb * 10) // 1024
        total_tenths = (cur_ram_total_mb * 10) // 1024
        full = "RAM %d.%d/%d.%dG" % (
            used_tenths // 10,
            used_tenths % 10,
            total_tenths // 10,
            total_tenths % 10,
        )
        if cols >= 16:
            with_percent = full + " %d%%" % cur_ram
            if len(with_percent) <= cols:
                return with_percent
            return _fit(full)
        if cols >= 12 and len(full) <= cols:
            return full
        return _fit("RAM %d%%" % cur_ram)
    if cols >= 7:
        return _fit("RAM %d%%" % cur_ram)
    return _fit("R%d%%" % cur_ram)


def _gpu_text():
    cols = TEXT_COLS
    if cur_gput > 0:
        full = "GPU %d%% %dC" % (cur_gpu, cur_gput)
        if len(full) <= cols:
            return full
        if cols >= 8:
            return _fit("GPU %d%%" % cur_gpu)
        return _fit("G%d%%" % cur_gpu)
    if cols >= 10:
        return _fit("GPU %d%% N/A" % cur_gpu)
    if cols >= 8:
        return _fit("GPU %d%%" % cur_gpu)
    return _fit("G%d%%" % cur_gpu)


def _net_text():
    cols = TEXT_COLS
    if cur_net_ok:
        full = "NET MIN %3dms" % min(cur_net_ms, 999)
        if len(full) <= cols:
            return full
        short = "NET %dms" % min(cur_net_ms, 999)
        if len(short) <= cols:
            return short
        return _fit("N%dms" % min(cur_net_ms, 999))
    if cols >= 7:
        return _fit("NET OFF")
    return _fit("NO NET")


def _vram_text():
    if cur_vram_total_mb > 0:
        used_tenths = (cur_vram_used_mb * 10) // 1024
        total_tenths = (cur_vram_total_mb * 10) // 1024
        full = "VRAM %d.%d/%d.%dG" % (
            used_tenths // 10,
            used_tenths % 10,
            total_tenths // 10,
            total_tenths % 10,
        )
        if len(full) <= TEXT_COLS:
            return full
        short = "V%d/%dM" % (cur_vram_used_mb, cur_vram_total_mb)
        if len(short) <= TEXT_COLS:
            return short
    return _fit("VRAM N/A")


def _net_speed_text():
    full = "NET D%d U%dK" % (cur_net_down, cur_net_up)
    if len(full) <= TEXT_COLS:
        return full
    short = "D%d/U%dK" % (cur_net_down, cur_net_up)
    if len(short) <= TEXT_COLS:
        return short
    return _fit("NET %d/%dK" % (cur_net_down, cur_net_up))


def _disk_text():
    return _fit("DISK %d%%" % cur_disk)


def _fan_text():
    if cur_fan > 0:
        return _fit("FAN %dRPM" % cur_fan)
    return _fit("FAN N/A")


def _fps_text():
    if cur_fps > 0:
        return _fit("FPS %d" % cur_fps)
    return _fit("FPS N/A")


# PC sleep mode: if no data arrives for longer than SLEEP_DELAY_MS, show
# the 3D cube and the "person shoots a bomb" scene in turn.
SLEEP_DELAY_MS = 3000
SLEEP_SCENE_MS = 8000
CUBE_SCALE = 14 if FULL_ANIMATIONS else max(
    4, min(SCREEN_W, SCREEN_H) // 6
)
CUBE_VERTICES = (
    (-1, -1, -1),
    (1, -1, -1),
    (1, 1, -1),
    (-1, 1, -1),
    (-1, -1, 1),
    (1, -1, 1),
    (1, 1, 1),
    (-1, 1, 1),
)
CUBE_EDGES = (
    (0, 1), (1, 2), (2, 3), (3, 0),
    (4, 5), (5, 6), (6, 7), (7, 4),
    (0, 4), (1, 5), (2, 6), (3, 7),
)


def draw_cube(now):
    """Rotating wireframe 3D cube for PC sleep mode."""
    oled.fill(C_BG)
    oled.text(
        "PC SLEEP",
        max(0, (SCREEN_W - 8 * 8) // 2),
        0,
        C_FG,
    )

    t = now / 1000.0
    ay = t * 1.15
    ax = t * 0.72
    az = t * 0.33
    cy, sy = math.cos(ay), math.sin(ay)
    cx, sx = math.cos(ax), math.sin(ax)
    cz, sz = math.cos(az), math.sin(az)

    points = []
    for x, y, z in CUBE_VERTICES:
        # Rotation around Y.
        x1 = x * cy + z * sy
        z1 = -x * sy + z * cy
        # Rotation around X.
        y1 = y * cx - z1 * sx
        z2 = y * sx + z1 * cx
        # Rotation around Z.
        x2 = x1 * cz - y1 * sz
        y2 = x1 * sz + y1 * cz
        # Slight perspective.
        k = 1.0 / (1.0 - z2 * 0.16)
        points.append(
            (
                int(SCREEN_W // 2 + x2 * CUBE_SCALE * k),
                int(SCREEN_H // 2 + 5 + y2 * CUBE_SCALE * k),
            )
        )

    for a, b in CUBE_EDGES:
        ax0, ay0 = points[a]
        bx0, by0 = points[b]
        oled.line(ax0, ay0, bx0, by0, C_FG)
    oled.show()


# Scene from the picture: a little person fires a beam at a bomb, then an explosion.
NUKE_LOOP_S = 4.0
CITY_BUILDINGS = (
    (0, 12, 8),
    (13, 8, 5),
    (22, 11, 10),
    (34, 9, 6),
    (44, 10, 8),
    (55, 9, 6),
    (65, 12, 10),
    (78, 8, 5),
    (87, 9, 8),
    (97, 10, 12),
    (108, 20, 15),
)


def _fill_ellipse(cx, cy, rx, ry):
    if ry <= 0:
        return
    for dy in range(-ry, ry + 1):
        k = 1.0 - (dy * dy) / (ry * ry)
        half = int(rx * math.sqrt(k)) if k > 0 else 0
        oled.fill_rect(cx - half, cy + dy, half * 2 + 1, 1, 1)


def draw_nuke(t):
    """Scene: shooting at the bomb (t < 3 s), then the explosion (3..4 s)."""
    oled.fill(0)
    oled.text("PC SLEEP", 32, 0)

    # City at the bottom.
    for bx, bw, bh in CITY_BUILDINGS:
        top = 64 - bh
        oled.fill_rect(bx, top, bw, bh, 1)
        for wy in range(top + 2, 62, 4):
            for wx in range(bx + 2, bx + bw - 1, 4):
                oled.pixel(wx, wy, 0)

    bob = int(round(2.0 * math.sin(t * 3.0)))

    if t >= 3.0:
        # Explosion: diverging rays.
        u = t - 3.0
        if u > 1.0:
            u = 1.0
        cx, cy = 36, 30
        inner = 3 + int(4 * u)
        outer = 9 + int(12 * u)
        for deg in range(0, 360, 30):
            a = deg * 3.14159265 / 180.0
            ca, sa = math.cos(a), math.sin(a)
            oled.line(
                cx + int(ca * inner),
                cy + int(sa * inner),
                cx + int(ca * outer),
                cy + int(sa * outer),
                1,
            )
        _fill_ellipse(cx, cy, 2 + int(3 * u), 2 + int(3 * u))
    else:
        # Bomb: body, tail fins, dark stripe.
        bd = int(round(1.5 * math.sin(t * 2.2)))
        oled.fill_rect(7, 27 + bd, 6, 7, 1)
        _fill_ellipse(20, 30 + bd, 8, 8)
        _fill_ellipse(44, 30 + bd, 8, 8)
        oled.fill_rect(20, 22 + bd, 25, 17, 1)
        oled.fill_rect(29, 22 + bd, 2, 17, 0)
        oled.fill_rect(38, 22 + bd, 1, 17, 0)
        oled.line(47, 22 + bd, 60, 14 + bd, 1)
        oled.line(60, 14 + bd, 60, 22 + bd, 1)
        oled.line(47, 38 + bd, 60, 46 + bd, 1)
        oled.line(60, 46 + bd, 60, 38 + bd, 1)
        oled.line(54, 17 + bd, 54, 43 + bd, 1)

        # Beam from the gun to the bomb, slightly flickering.
        gun_y = 29 + bob
        if int(t * 18) % 2 == 0:
            oled.line(89, gun_y + 1, 58, 30, 1)
            oled.fill_rect(57, 28, 3, 3, 1)
        else:
            for bx in range(89, 57, -4):
                frac = (89 - bx) / 31.0
                by = int(gun_y + 1 + (30 - (gun_y + 1)) * frac)
                oled.pixel(bx, by, 1)
            oled.pixel(58, 30, 1)

    # Little person (remains during the explosion too).
    _fill_ellipse(104, 18 + bob, 3, 3)
    oled.line(104, 21 + bob, 101, 33 + bob, 1)
    oled.line(101, 33 + bob, 97, 45 + bob, 1)
    oled.line(101, 33 + bob, 106, 44 + bob, 1)
    oled.line(103, 25 + bob, 94, 29 + bob, 1)
    oled.line(101, 29 + bob, 94, 31 + bob, 1)
    oled.fill_rect(88, 29 + bob, 7, 2, 1)
    oled.line(92, 31 + bob, 92, 35 + bob, 1)
    oled.show()


def draw_stats(data, now):
    global full_interval_ms, cpu_interval_ms
    global stats_initialized, last_cpu_update, last_full_update
    global cur_cpu, cur_freq, cur_cput, cur_ram
    global cur_ram_used_mb, cur_ram_total_mb, cur_gpu, cur_gput
    global cur_net_ok, cur_net_ms
    global cur_vram_used_mb, cur_vram_total_mb, cur_net_up, cur_net_down
    global cur_disk, cur_fan, cur_fps
    global show_cpu, show_freq, show_cpu_graph, show_temp
    global show_ram, show_ram_graph, show_gpu, show_net
    global show_vram, show_net_speed, show_disk, show_fans, show_fps
    global cpu_history, ram_history

    # View settings and update intervals arrive in every packet.
    try:
        full_interval_ms = int(
            max(0.1, min(10.0, float(data.get("interval", 0.5)))) * 1000
        )
    except Exception:
        full_interval_ms = 500
    try:
        cpu_interval_ms = int(
            max(0.5, min(10.0, float(data.get("cpu_interval", 0.5)))) * 1000
        )
    except Exception:
        cpu_interval_ms = 500
    show_cpu = bool(int(data.get("show_cpu", 1)))
    show_freq = bool(int(data.get("show_freq", 1)))
    show_cpu_graph = bool(int(data.get("show_cpu_graph", 1)))
    show_temp = bool(int(data.get("show_temp", 1)))
    show_ram = bool(int(data.get("show_ram", 1)))
    show_ram_graph = bool(int(data.get("show_ram_graph", 1)))
    show_gpu = bool(int(data.get("show_gpu", 1)))
    show_net = bool(int(data.get("show_net", 1)))
    show_vram = bool(int(data.get("show_vram", 1)))
    show_net_speed = bool(int(data.get("show_net_speed", 1)))
    show_disk = bool(int(data.get("show_disk", 1)))
    show_fans = bool(int(data.get("show_fans", 1)))
    show_fps = bool(int(data.get("show_fps", 1)))

    if not stats_initialized:
        cur_cpu = max(0, min(100, int(data.get("cpu", 0))))
        cur_freq = int(data.get("freq", 0))
        cur_cput = int(data.get("cput", 0))
        cur_ram = max(0, min(100, int(data.get("ram", 0))))
        cur_ram_used_mb = int(data.get("ram_used_mb", 0))
        cur_ram_total_mb = int(data.get("ram_total_mb", 0))
        cur_gpu = max(0, min(100, int(data.get("gpu", 0))))
        cur_gput = int(data.get("gput", 0))
        cur_net_ok = int(data.get("net_ok", 0))
        cur_net_ms = int(data.get("net_ms", 0))
        cur_vram_used_mb = int(data.get("vram_used_mb", 0))
        cur_vram_total_mb = int(data.get("vram_total_mb", 0))
        cur_net_up = int(data.get("net_up", 0))
        cur_net_down = int(data.get("net_down", 0))
        cur_disk = int(data.get("disk", 0))
        cur_fan = int(data.get("fan", 0))
        cur_fps = int(data.get("fps", 0))
        cpu_history = [cur_cpu] * GRAPH_SAMPLES
        ram_history = [cur_ram] * GRAPH_SAMPLES
        last_cpu_update = now
        last_full_update = now
        stats_initialized = True
    else:
        if time.ticks_diff(now, last_cpu_update) >= cpu_interval_ms:
            cur_cpu = max(0, min(100, int(data.get("cpu", 0))))
            cur_freq = int(data.get("freq", 0))
            cpu_history.append(cur_cpu)
            del cpu_history[0]
            last_cpu_update = now

        if time.ticks_diff(now, last_full_update) >= full_interval_ms:
            cur_cput = int(data.get("cput", 0))
            cur_ram = max(0, min(100, int(data.get("ram", 0))))
            cur_ram_used_mb = int(data.get("ram_used_mb", 0))
            cur_ram_total_mb = int(data.get("ram_total_mb", 0))
            cur_gpu = max(0, min(100, int(data.get("gpu", 0))))
            cur_gput = int(data.get("gput", 0))
            cur_net_ok = int(data.get("net_ok", 0))
            cur_net_ms = int(data.get("net_ms", 0))
            cur_vram_used_mb = int(data.get("vram_used_mb", 0))
            cur_vram_total_mb = int(data.get("vram_total_mb", 0))
            cur_net_up = int(data.get("net_up", 0))
            cur_net_down = int(data.get("net_down", 0))
            cur_disk = int(data.get("disk", 0))
            cur_fan = int(data.get("fan", 0))
            cur_fps = int(data.get("fps", 0))
            ram_history.append(cur_ram)
            del ram_history[0]
            last_full_update = now

    oled.fill(C_BG)
    gpu_level = max(cur_gpu, cur_gput if cur_gput > 0 else 0)
    items = []
    if show_cpu or show_freq:
        items.append(("text", _cpu_text(), _value_color(cur_cpu)))
    if show_cpu_graph:
        items.append(("graph", cpu_history, _value_color(cur_cpu)))
    if show_temp:
        items.append(("text", _temp_text(), _value_color(cur_cput)))
    if show_ram:
        items.append(("text", _ram_text(), _value_color(cur_ram)))
    if show_ram_graph:
        items.append(("graph", ram_history, _value_color(cur_ram)))
    if show_gpu:
        items.append(("text", _gpu_text(), _value_color(gpu_level)))
    if show_net:
        items.append(
            ("text", _net_text(), _value_color(cur_net_ms if cur_net_ok else 0))
        )
    if LARGE_SCREEN:
        if show_vram:
            vram_pct = (
                (cur_vram_used_mb * 100) // cur_vram_total_mb
                if cur_vram_total_mb > 0
                else 0
            )
            items.append(("text", _vram_text(), _value_color(vram_pct)))
        if show_net_speed:
            items.append(("text", _net_speed_text(), C_FG))
        if show_disk:
            items.append(("text", _disk_text(), _value_color(cur_disk)))
        if show_fans:
            items.append(("text", _fan_text(), C_FG))
        if show_fps:
            items.append(("text", _fps_text(), C_FG))

    text_count = sum(1 for kind, _, _ in items if kind == "text")
    graph_count = sum(1 for kind, _, _ in items if kind == "graph")
    plan = []

    if SCREEN_H < 64:
        # Small screens: text rows first; graphs only when no text is shown.
        if text_count:
            remaining = SCREEN_H // 8
            for kind, value, color in items:
                if kind == "text" and remaining > 0:
                    plan.append(("text", value, color, 8))
                    remaining -= 1
        elif graph_count:
            outer = SCREEN_H // graph_count
            for kind, value, color in items:
                if kind == "graph":
                    plan.append(("graph", value, color, max(1, outer - 2)))
    else:
        graph_outer = []
        available = SCREEN_H - text_count * 8
        if graph_count and available >= graph_count * 4:
            base = available // graph_count
            rem = available % graph_count
            graph_outer = [
                base + (1 if i < rem else 0) for i in range(graph_count)
            ]
        gi = 0
        for kind, value, color in items:
            if kind == "text":
                plan.append(("text", value, color, 8))
            elif gi < len(graph_outer):
                outer = graph_outer[gi]
                plan.append(("graph", value, color, outer - 2))
                gi += 1

    y = 0
    for kind, value, color, height in plan:
        if kind == "text":
            oled.text(value, 0, y, color)
            y += 8
        else:
            draw_graph(value, y, height, color)
            y += height + 2

    if not plan:
        show_message("PC Monitor")
        return
    oled.show()


show_message("PC Monitor", "Waiting USB data")
print("PC Monitor USB ready")
first_data = True

# Watchdog: if OLED or USB communication hangs, the board reboots itself
# after 10 seconds and continues receiving data. Some boards (notably
# ESP8266) have no WDT or use a different constructor; continue without it.
try:
    wdt = machine.WDT(timeout=10000)
except Exception:
    try:
        wdt = machine.WDT()
    except Exception:
        wdt = None
draw_count = 0
last_data = time.ticks_ms()
last_wifi_data = None
sleeping = False
sleep_start = 0
sleep_scene = -1
# 0 means never turn the OLED off; otherwise the screen turns off after that
# many milliseconds without data and turns back on when data arrives.
display_sleep_after_ms = 0
display_off = False

# Optional Wi-Fi mode: wifi.json enables UDP reception. USB stays active
# regardless, so the board can use either source.
wifi_wlan = None
wifi_sock = _start_wifi(_load_wifi_config())

# Poll USB (and the Wi-Fi socket, if configured) without blocking: while there
# is no data, animations can be drawn, and as soon as a line arrives, return
# to the normal screen.
try:
    poller = uselect.poll()
    poller.register(sys.stdin, uselect.POLLIN)
    if wifi_sock is not None:
        poller.register(wifi_sock, uselect.POLLIN)
except Exception:
    poller = None

try:
    while True:
        if poller is not None:
            events = poller.poll(20)
        else:
            try:
                events = uselect.select([sys.stdin], [], [], 0.02)[0]
            except Exception:
                events = []
        if wdt is not None:
            wdt.feed()
        now = time.ticks_ms()

        if events:
            line = None
            line_source = None
            if poller is not None:
                for source, event in events:
                    if source is sys.stdin:
                        line = sys.stdin.readline()
                        line_source = "usb"
                    elif wifi_sock is not None and source is wifi_sock:
                        try:
                            packet, _addr = wifi_sock.recvfrom(2048)
                            line = packet.decode("utf-8", "replace")
                            line_source = "wifi"
                        except Exception:
                            line = None
                    if line:
                        break
            else:
                line = sys.stdin.readline()
                line_source = "usb"
            if not line:
                continue
            line = line.strip()
            if line == "PCMON_HERE":
                print("PC FOUND")
                continue
            # If Wi-Fi is configured and delivering data, prefer it over USB
            # so the same statistics are not drawn twice.
            if (
                line_source == "usb"
                and wifi_sock is not None
                and last_wifi_data is not None
                and time.ticks_diff(now, last_wifi_data) < 3000
            ):
                continue
            if line_source == "wifi":
                last_wifi_data = now
            try:
                data = json.loads(line)
            except Exception:
                continue
            if isinstance(data, dict) and data.get("cmd") == "display_off":
                if not display_off:
                    screen_off()
                    display_off = True
                    print("DISPLAY OFF")
                sleeping = True
                sleep_start = now
                sleep_scene = -1
                continue
            if not isinstance(data, dict) or "cpu" not in data:
                continue

            if "oled_sleep_after" in data:
                try:
                    display_sleep_after_ms = (
                        max(0, int(data["oled_sleep_after"])) * 1000
                    )
                except (TypeError, ValueError):
                    pass

            if display_off:
                screen_on()
                display_off = False
                print("DISPLAY ON")

            draw_stats(data, now)
            last_data = now
            sleeping = False
            sleep_scene = -1
            draw_count += 1
            if draw_count % 5 == 0:
                # Periodic response to verify the board really updates the screen
                # (visible in the monitor_usb.py log).
                print(
                    "RX CPU %d%% TEMP %dC"
                    % (
                        int(data.get("cpu", 0)),
                        int(data.get("cput", 0)),
                    )
                )
            if first_data:
                first_data = False
                print("RX OK")
        elif time.ticks_diff(now, last_data) > SLEEP_DELAY_MS:
            idle_ms = time.ticks_diff(now, last_data)
            if (
                display_sleep_after_ms > 0
                and idle_ms >= display_sleep_after_ms
            ):
                if not display_off:
                    screen_off()
                    display_off = True
                    print("DISPLAY OFF")
            elif not display_off:
                if not sleeping:
                    sleeping = True
                    sleep_start = now
                    sleep_scene = -1
                    print("SLEEP")

                if not FULL_ANIMATIONS:
                    if sleep_scene != 0:
                        sleep_scene = 0
                        print("SCENE CUBE")
                    draw_cube(now)
                else:
                    phase = time.ticks_diff(now, sleep_start) % (
                        2 * SLEEP_SCENE_MS
                    )
                    if phase < SLEEP_SCENE_MS:
                        if sleep_scene != 0:
                            sleep_scene = 0
                            print("SCENE CUBE")
                        draw_cube(now)
                    else:
                        if sleep_scene != 1:
                            sleep_scene = 1
                            print("SCENE NUKE")
                        nuke_t = ((phase - SLEEP_SCENE_MS) % 4000) / 1000.0
                        draw_nuke(nuke_t)
except KeyboardInterrupt:
    show_message("PC Monitor", "Stopped")
except Exception:
    # If the USB stream or display fails, do not hang in the REPL; reboot
    # and wait for PC data again.
    machine.reset()
