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
import sys
import time

import machine
import uselect
from machine import I2C, Pin
import ssd1306

OLED_SDA = 10
OLED_SCL = 11

i2c = I2C(0, sda=Pin(OLED_SDA), scl=Pin(OLED_SCL), freq=400000)
oled = ssd1306.SSD1306_I2C(128, 64, i2c)

# Two history graphs: 60 samples each. The window length depends on
# the selected CPU and other update intervals.
GRAPH_X = 1
GRAPH_W = 126
GRAPH_H = 10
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
show_cpu = True
show_freq = True
show_cpu_graph = True
show_temp = True
show_ram = True
show_ram_graph = True
show_gpu = True
show_net = True


def show_message(line1, line2=""):
    oled.fill(0)
    oled.text(line1, 0, 22)
    if line2:
        oled.text(line2, 0, 38)
    oled.show()


def draw_graph(history, top):
    """Full-width graph. top is the y coordinate of the frame's top edge."""
    oled.rect(0, top, 128, 12, 1)
    inner_y = top + 1
    count = len(history)
    span = GRAPH_W - 1

    # Interpolate the history across 126 pixels to get a smooth area,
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
        height = int(value * GRAPH_H / 100)
        if height > 0:
            oled.fill_rect(x, inner_y + GRAPH_H - height, 1, height, 1)

    # 25/50/75% grid; XOR keeps it visible on both filled and empty background.
    for percent in (25, 50, 75):
        y = inner_y + GRAPH_H - (GRAPH_H * percent // 100)
        for x in range(GRAPH_X, GRAPH_X + GRAPH_W, 8):
            oled.pixel(x, y, oled.pixel(x, y) ^ 1)


# PC sleep mode: if no data arrives for longer than SLEEP_DELAY_MS, show
# the 3D cube and the "person shoots a bomb" scene in turn.
SLEEP_DELAY_MS = 3000
SLEEP_SCENE_MS = 8000
CUBE_SCALE = 14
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
    oled.fill(0)
    oled.text("PC SLEEP", 32, 0)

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
                int(64 + x2 * CUBE_SCALE * k),
                int(37 + y2 * CUBE_SCALE * k),
            )
        )

    for a, b in CUBE_EDGES:
        ax0, ay0 = points[a]
        bx0, by0 = points[b]
        oled.line(ax0, ay0, bx0, by0, 1)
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
    global show_cpu, show_freq, show_cpu_graph, show_temp
    global show_ram, show_ram_graph, show_gpu, show_net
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
            ram_history.append(cur_ram)
            del ram_history[0]
            last_full_update = now

    oled.fill(0)
    y = 0

    if cur_freq > 0:
        if cur_freq >= 10000:
            freq_text = "%dGHz" % (cur_freq // 1000)
        else:
            freq_text = "%d.%02dGHz" % (
                cur_freq // 1000, (cur_freq % 1000) // 10
            )
    else:
        freq_text = "N/A"

    if show_cpu or show_freq:
        if show_cpu and show_freq:
            if cur_freq > 0:
                cpu_line = "CPU %d%% %s" % (cur_cpu, freq_text)
                if len(cpu_line) > 16:
                    cpu_line = "CPU %d%% %dGHz" % (
                        cur_cpu, cur_freq // 1000
                    )
            else:
                cpu_line = "CPU %d%% N/A" % cur_cpu
        elif show_cpu:
            cpu_line = "CPU %d%%" % cur_cpu
        else:
            if cur_freq > 0:
                cpu_line = "CPU %s" % freq_text
            else:
                cpu_line = "CPU N/A"
        oled.text(cpu_line, 0, y)
        y += 8

    if show_cpu_graph:
        draw_graph(cpu_history, y)
        y += 10

    if show_temp:
        if cur_cput > 0:
            oled.text("TEMP %dC" % cur_cput, 0, y)
        else:
            oled.text("TEMP N/A", 0, y)
        y += 8

    if show_ram:
        if cur_ram_total_mb > 0:
            used_tenths = (cur_ram_used_mb * 10) // 1024
            total_tenths = (cur_ram_total_mb * 10) // 1024
            ram_text = "RAM %d.%d/%d.%dG" % (
                used_tenths // 10,
                used_tenths % 10,
                total_tenths // 10,
                total_tenths % 10,
            )
            percent_text = " %d%%" % cur_ram
            if len(ram_text) + len(percent_text) <= 16:
                ram_text += percent_text
            oled.text(ram_text, 0, y)
        else:
            oled.text("RAM %d%%" % cur_ram, 0, y)
        y += 8

    if show_ram_graph:
        draw_graph(ram_history, y)
        y += 10

    if show_gpu:
        if cur_gput > 0:
            oled.text("GPU %d%% %dC" % (cur_gpu, cur_gput), 0, y)
        else:
            oled.text("GPU %d%% N/A" % cur_gpu, 0, y)
        y += 8

    if show_net:
        if cur_net_ok:
            oled.text("NET MIN %3dms" % min(cur_net_ms, 999), 0, y)
        else:
            oled.text("NET OFF", 0, y)
        y += 8

    if y == 0:
        oled.text("PC Monitor", 28, 24)

    oled.show()


show_message("PC Monitor", "Waiting USB data")
print("PC Monitor USB ready")
first_data = True

# Watchdog: if OLED or USB communication hangs, the board reboots itself
# after 10 seconds and continues receiving data.
wdt = machine.WDT(timeout=10000)
draw_count = 0
last_data = time.ticks_ms()
sleeping = False
sleep_start = 0
sleep_scene = -1
# 0 means never turn the OLED off; otherwise the screen turns off after that
# many milliseconds without data and turns back on when data arrives.
display_sleep_after_ms = 0
display_off = False

# Poll USB without blocking: while there is no data, animations can be drawn,
# and as soon as a line arrives, return to the normal screen.
poller = uselect.poll()
poller.register(sys.stdin, uselect.POLLIN)

try:
    while True:
        events = poller.poll(20)
        wdt.feed()
        now = time.ticks_ms()

        if events:
            line = sys.stdin.readline()
            if not line:
                continue
            try:
                data = json.loads(line)
            except Exception:
                continue
            if isinstance(data, dict) and data.get("cmd") == "display_off":
                if not display_off:
                    oled.poweroff()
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
                oled.poweron()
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
                    oled.poweroff()
                    display_off = True
                    print("DISPLAY OFF")
            elif not display_off:
                if not sleeping:
                    sleeping = True
                    sleep_start = now
                    sleep_scene = -1
                    print("SLEEP")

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
