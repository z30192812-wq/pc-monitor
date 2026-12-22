"""PC statistics collection (shared by USB and HTTP modes)."""

from __future__ import annotations

import atexit
import os
import shutil
import socket
import struct
import subprocess
import threading
import time
from pathlib import Path

import psutil

try:
    import GPUtil
except ImportError:  # package is optional
    GPUtil = None

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def clamp(value: int, low: int = 0, high: int = 100) -> int:
    return max(low, min(high, value))


# CPU load: a 1-second moving average, like Task Manager.
_cpu_samples: list[tuple[float, float]] = []
_cpu_lock = threading.Lock()
_CPU_AVG_WINDOW = 1.0


def cpu_usage() -> int:
    # Task Manager calculates load from the "% Processor Utility" counter.
    # If it is unavailable (non-Windows), fall back to psutil.
    with _freq_lock:
        utility = _cpu_utility
    if utility >= 0:
        return clamp(int(round(utility)))

    value = psutil.cpu_percent(interval=None)
    now = time.monotonic()
    with _cpu_lock:
        _cpu_samples.append((now, value))
        while _cpu_samples and now - _cpu_samples[0][0] > _CPU_AVG_WINDOW:
            _cpu_samples.pop(0)
        total = sum(sample for _, sample in _cpu_samples)
        count = len(_cpu_samples)
    return int(round(total / count)) if count else 0


# --- CPU temperature on Windows via LibreHardwareMonitor CLI ---

_lhm_temp = 0
_lhm_lock = threading.Lock()
_lhm_process = None
_lhm_started = False
_lhm_has_core_max = False


def _find_lhm() -> Path | None:
    env_path = os.environ.get("LIBREMONITOR_EXE")
    candidates = []
    if env_path:
        candidates.append(Path(env_path))
    candidates.extend(
        [
            Path(r"C:\pcmon\LibreMonitor.exe"),
            Path(r"C:\esp3\LibreMonitor.exe"),
            Path(__file__).resolve().parent / "tools" / "LibreMonitor.exe",
        ]
    )
    for path in candidates:
        try:
            if path.is_file():
                return path
        except OSError:
            continue
    return None


def _lhm_reader(proc) -> None:
    global _lhm_temp, _lhm_has_core_max
    batch = 0
    for line in proc.stdout:
        if "Fetched sensor data" in line:
            batch += 1
            continue
        is_core_max = "CPU Core Max" in line
        is_total = "CPU Total" in line
        if not is_core_max and not is_total:
            continue
        # The first batch after LibreMonitor starts can be garbage (up to ~99°C).
        if batch <= 1:
            continue
        # If Core Max exists, take the maximum across cores instead of CPU Total.
        if is_total and _lhm_has_core_max:
            continue
        try:
            value = float(line.rsplit("|", 1)[1].strip())
        except (IndexError, ValueError):
            continue
        if 0 < value < 150:
            with _lhm_lock:
                _lhm_temp = int(round(value))
            if is_core_max:
                _lhm_has_core_max = True


def _lhm_worker(path: Path) -> None:
    global _lhm_process
    temp_dir = path.parent / "tmp"
    try:
        temp_dir.mkdir(exist_ok=True)
    except OSError:
        pass

    while True:
        env = os.environ.copy()
        env["TMP"] = str(temp_dir)
        env["TEMP"] = str(temp_dir)
        try:
            proc = subprocess.Popen(
                [str(path), "--CPU", "--no-table", "--time", "1"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
                creationflags=CREATE_NO_WINDOW,
            )
        except OSError:
            time.sleep(5)
            continue

        _lhm_process = proc
        try:
            _lhm_reader(proc)
        except Exception:
            pass
        finally:
            _lhm_process = None
            try:
                proc.wait(timeout=2)
            except Exception:
                pass
            time.sleep(3)


def start_temperature_reader() -> None:
    global _lhm_started
    if os.name != "nt" or _lhm_started:
        return
    # SpeedFan is the preferred source. If its config exists, cpu_temperature()
    # deliberately ignores LibreHardwareMonitor (its readings are unreliable on
    # some older CPUs), so do not keep a ~100 MB LibreMonitor process alive.
    if _speedfan_config_path() is not None:
        _lhm_started = True
        return
    path = _find_lhm()
    if path is None:
        return
    _lhm_started = True
    threading.Thread(target=_lhm_worker, args=(path,), daemon=True, name="lhm").start()


def _stop_lhm() -> None:
    proc = _lhm_process
    if proc is None:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                creationflags=CREATE_NO_WINDOW,
            )
        except Exception:
            pass
    if proc.poll() is None:
        try:
            proc.terminate()
        except Exception:
            pass


atexit.register(_stop_lhm)


# --- CPU temperature via SpeedFan shared memory ---
# On this old Core2 Duo, LibreHardwareMonitor is unreliable (it can show 15–26 °C
# when the real temperature is ~48 °C). SpeedFan already reads the cores correctly
# and publishes values in SFSharedMemory_ALM. Take the CPU core maximum from it.

_speedfan_config_checked = False
_speedfan_cpu_indices: list[int] | None = None
_speedfan_api = None


def _speedfan_config_path() -> Path | None:
    for candidate in (
        Path(r"C:\Program Files (x86)\SpeedFan\speedfansens.cfg"),
        Path(r"C:\Program Files\SpeedFan\speedfansens.cfg"),
    ):
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


def _load_speedfan_cpu_indices() -> list[int] | None:
    global _speedfan_config_checked, _speedfan_cpu_indices
    if _speedfan_config_checked:
        return _speedfan_cpu_indices
    _speedfan_config_checked = True

    path = _speedfan_config_path()
    if path is None:
        return None
    try:
        text = path.read_text(encoding="latin-1", errors="replace")
    except OSError:
        return None

    sections: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.startswith("xxx Temp "):
            current = {"header": line, "name": ""}
        elif current is not None:
            if line == "xxx end":
                sections.append(current)
                current = None
            elif line.startswith("name="):
                current["name"] = line[5:].strip()

    indices: list[int] = []
    for index, section in enumerate(sections):
        header = section["header"].upper()
        if "INTEL CORE" in header or "AMD" in header:
            indices.append(index)

    if not indices:
        for index, section in enumerate(sections):
            if section["name"].upper().startswith("CORE"):
                indices.append(index)

    _speedfan_cpu_indices = indices or None
    return _speedfan_cpu_indices


def _read_speedfan_temps() -> list[float] | None:
    global _speedfan_api
    if os.name != "nt":
        return None
    if _speedfan_api is None:
        import ctypes
        import ctypes.wintypes as wt

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        open_mapping = kernel32.OpenFileMappingW
        open_mapping.argtypes = [wt.DWORD, wt.BOOL, wt.LPCWSTR]
        open_mapping.restype = wt.HANDLE
        map_view = kernel32.MapViewOfFile
        map_view.argtypes = [wt.HANDLE, wt.DWORD, wt.DWORD, wt.DWORD, ctypes.c_size_t]
        map_view.restype = ctypes.c_void_p
        unmap_view = kernel32.UnmapViewOfFile
        unmap_view.argtypes = [ctypes.c_void_p]
        close_handle = kernel32.CloseHandle
        close_handle.argtypes = [wt.HANDLE]
        _speedfan_api = (ctypes, open_mapping, map_view, unmap_view, close_handle)

    ctypes_mod, open_mapping, map_view, unmap_view, close_handle = _speedfan_api
    handle = open_mapping(0x0004, False, "SFSharedMemory_ALM")
    if not handle:
        return None
    try:
        view = map_view(handle, 0x0004, 0, 0, 0)
        if not view:
            return None
        try:
            raw = ctypes_mod.string_at(view, 512)
            (
                _version,
                _flags,
                _memsize,
                _sm_handle,
                num_temps,
                _num_fans,
                _num_volts,
            ) = struct.unpack_from("<HHIIHHH", raw, 0)
            if num_temps == 0 or num_temps > 32:
                return None
            values = struct.unpack_from(f"<{num_temps}i", raw, 18)
            return [value / 100.0 for value in values]
        finally:
            unmap_view(view)
    finally:
        close_handle(handle)


def _speedfan_cpu_temp() -> int | None:
    try:
        temps = _read_speedfan_temps()
    except Exception:
        return None
    if not temps:
        return None

    indices = _load_speedfan_cpu_indices()
    values: list[float] = []
    if indices:
        values = [
            temps[index]
            for index in indices
            if 0 <= index < len(temps) and 0 < temps[index] < 150
        ]
    if not values:
        # If the SpeedFan config is missing or the layout differs, take
        # the maximum over all valid SpeedFan sensors.
        values = [value for value in temps if 0 < value < 150]
    if not values:
        return None
    return int(round(max(values)))


def cpu_temperature() -> int:
    if os.name == "nt":
        speedfan_temp = _speedfan_cpu_temp()
        if speedfan_temp is not None:
            return speedfan_temp
        # If SpeedFan is installed but not running, do not substitute its noisy
        # LibreHardwareMonitor readings: on this Core2 Duo it can show 15–98 °C.
        # An honest N/A is better.
        if _speedfan_config_path() is not None:
            return 0
        with _lhm_lock:
            return _lhm_temp

    sensors = getattr(psutil, "sensors_temperatures", None)
    if sensors is None:
        return 0
    try:
        temps = sensors()
    except Exception:
        return 0

    for name in ("coretemp", "k10temp", "zenpower", "cpu_thermal", "cpu-thermal", "acpitz"):
        entries = temps.get(name)
        if entries:
            try:
                return int(round(entries[0].current))
            except Exception:
                continue
    return 0


# --- CPU frequency and load on Windows: like Task Manager ---

_freq_mhz = 0
_cpu_utility = -1
_freq_lock = threading.Lock()
_freq_started = False


def _base_mhz() -> int:
    if os.name == "nt":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            ) as key:
                value, _ = winreg.QueryValueEx(key, "~MHz")
                if value:
                    return int(value)
        except Exception:
            pass
    try:
        freq = psutil.cpu_freq()
        if freq and (freq.max or freq.current):
            return int(round(freq.max or freq.current))
    except Exception:
        pass
    return 0


def _freq_worker() -> None:
    global _freq_mhz, _cpu_utility
    try:
        import ctypes
        import ctypes.wintypes as wt

        pdh = ctypes.WinDLL("pdh")

        class PDH_FMT_COUNTERVALUE(ctypes.Structure):
            _fields_ = [("CStatus", wt.DWORD), ("doubleValue", ctypes.c_double)]

        PDH_FMT_DOUBLE = 0x00000200

        PdhOpenQueryW = pdh.PdhOpenQueryW
        PdhOpenQueryW.argtypes = [
            ctypes.c_wchar_p,
            ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        PdhOpenQueryW.restype = wt.LONG

        PdhAddEnglishCounterW = pdh.PdhAddEnglishCounterW
        PdhAddEnglishCounterW.argtypes = [
            ctypes.c_void_p,
            ctypes.c_wchar_p,
            ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        PdhAddEnglishCounterW.restype = wt.LONG

        PdhCollectQueryData = pdh.PdhCollectQueryData
        PdhCollectQueryData.argtypes = [ctypes.c_void_p]
        PdhCollectQueryData.restype = wt.LONG

        PdhGetFormattedCounterValue = pdh.PdhGetFormattedCounterValue
        PdhGetFormattedCounterValue.argtypes = [
            ctypes.c_void_p,
            wt.DWORD,
            ctypes.POINTER(wt.DWORD),
            ctypes.POINTER(PDH_FMT_COUNTERVALUE),
        ]
        PdhGetFormattedCounterValue.restype = wt.LONG

        PdhCloseQuery = pdh.PdhCloseQuery
        PdhCloseQuery.argtypes = [ctypes.c_void_p]
        PdhCloseQuery.restype = wt.LONG

        query = ctypes.c_void_p()
        if PdhOpenQueryW(None, 0, ctypes.byref(query)) != 0:
            return
        counter_perf = ctypes.c_void_p()
        if (
            PdhAddEnglishCounterW(
                query,
                r"\Processor Information(_Total)\% Processor Performance",
                0,
                ctypes.byref(counter_perf),
            )
            != 0
        ):
            PdhCloseQuery(query)
            return
        counter_util = ctypes.c_void_p()
        if (
            PdhAddEnglishCounterW(
                query,
                r"\Processor Information(_Total)\% Processor Utility",
                0,
                ctypes.byref(counter_util),
            )
            != 0
        ):
            PdhCloseQuery(query)
            return

        base = _base_mhz()
        PdhCollectQueryData(query)
        time.sleep(0.1)
        while True:
            if PdhCollectQueryData(query) != 0:
                time.sleep(1.0)
                continue

            perf_value = PDH_FMT_COUNTERVALUE()
            perf_status = PdhGetFormattedCounterValue(
                counter_perf, PDH_FMT_DOUBLE, None, ctypes.byref(perf_value)
            )
            util_value = PDH_FMT_COUNTERVALUE()
            util_status = PdhGetFormattedCounterValue(
                counter_util, PDH_FMT_DOUBLE, None, ctypes.byref(util_value)
            )

            with _freq_lock:
                if (
                    perf_status == 0
                    and perf_value.CStatus == 0
                    and perf_value.doubleValue > 0
                    and base > 0
                ):
                    mhz = int(round(base * perf_value.doubleValue / 100.0))
                    if mhz > 0:
                        _freq_mhz = mhz
                if util_status == 0 and util_value.CStatus == 0:
                    _cpu_utility = max(0.0, min(100.0, util_value.doubleValue))
            time.sleep(0.5)
    except Exception:
        return


def start_frequency_reader() -> None:
    global _freq_started
    if os.name != "nt" or _freq_started:
        return
    _freq_started = True
    threading.Thread(target=_freq_worker, daemon=True, name="cpu-freq").start()


# --- GPU ---

def gpu_from_gputil() -> tuple[int, int, int, int] | None:
    if GPUtil is None:
        return None
    try:
        gpus = GPUtil.getGPUs()
    except Exception:
        return None
    if not gpus:
        return None

    gpu = gpus[0]
    try:
        load = int(round(float(gpu.load) * 100))
    except Exception:
        load = 0
    try:
        temp = int(round(float(gpu.temperature)))
    except Exception:
        temp = 0
    try:
        used = max(0, int(round(float(gpu.memoryUsed))))
        total = max(0, int(round(float(gpu.memoryTotal))))
    except Exception:
        used, total = 0, 0
    return clamp(load), clamp(temp, 0, 150), used, total


def gpu_from_nvidia_smi() -> tuple[int, int, int, int] | None:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        result = subprocess.run(
            [
                exe,
                "--query-gpu=utilization.gpu,temperature.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=3,
            creationflags=CREATE_NO_WINDOW,
        )
    except Exception:
        return None
    if result.returncode != 0 or not result.stdout.strip():
        return None

    try:
        first = result.stdout.strip().splitlines()[0]
        load_str, temp_str, used_str, total_str = (
            part.strip() for part in first.split(",", 3)
        )
        load = clamp(int(float(load_str)))
        temp = clamp(int(float(temp_str)), 0, 150)
        used = max(0, int(float(used_str)))
        total = max(0, int(float(total_str)))
        return load, temp, used, total
    except Exception:
        return None


def gpu_stats() -> tuple[int, int, int, int]:
    stats = gpu_from_gputil()
    if stats is None:
        stats = gpu_from_nvidia_smi()
    if stats is None:
        return 0, 0, 0, 0
    return stats
    return stats if stats is not None else (0, 0)


# --- Internet ---

_net_ok = 0
_net_ms = 0
_net_lock = threading.Lock()


def _probe_host(host: str, port: int) -> int | None:
    started = time.monotonic()
    try:
        with socket.create_connection((host, port), timeout=0.5):
            pass
    except OSError:
        return None
    return int(round((time.monotonic() - started) * 1000))


def _probe_internet() -> tuple[int, int]:
    for host, port in (("1.1.1.1", 443), ("8.8.8.8", 443)):
        first = _probe_host(host, port)
        if first is None:
            continue
        best = first
        # Two more attempts; show the minimum ping, not a random one.
        for _ in range(2):
            value = _probe_host(host, port)
            if value is not None and value < best:
                best = value
        return 1, best
    return 0, 0


def _internet_worker() -> None:
    global _net_ok, _net_ms
    while True:
        ok, latency = _probe_internet()
        with _net_lock:
            _net_ok = ok
            _net_ms = latency
        time.sleep(2.0)


start_temperature_reader()
_initial_net = _probe_internet()
_net_ok, _net_ms = _initial_net
threading.Thread(target=_internet_worker, daemon=True, name="internet").start()
start_frequency_reader()
psutil.cpu_percent(interval=None)  # initial point for subsequent samples


def cpu_frequency() -> int:
    """Current effective CPU frequency in MHz (like Task Manager)."""
    with _freq_lock:
        freq = _freq_mhz
    if freq > 0:
        return freq
    try:
        f = psutil.cpu_freq()
    except Exception:
        return 0
    if not f or not f.current:
        return 0
    try:
        return int(round(f.current))
    except Exception:
        return 0


_net_speed_prev = None


def _network_speed(net) -> tuple[int, int]:
    """Return (upload, download) in KiB/s since the previous call."""
    global _net_speed_prev
    now = time.monotonic()
    prev = _net_speed_prev
    _net_speed_prev = (now, net.bytes_sent, net.bytes_recv)
    if prev is None:
        return 0, 0
    prev_time, prev_sent, prev_recv = prev
    elapsed = now - prev_time
    if elapsed <= 0:
        return 0, 0
    up = max(0, int((net.bytes_sent - prev_sent) / elapsed / 1024))
    down = max(0, int((net.bytes_recv - prev_recv) / elapsed / 1024))
    return up, down


def _disk_percent() -> int:
    try:
        path = "C:\\" if os.name == "nt" else "/"
        return int(round(psutil.disk_usage(path).percent))
    except Exception:
        return 0


def _fan_speed() -> int:
    """Maximum fan speed in RPM from SpeedFan (or psutil where supported)."""
    if os.name == "nt":
        try:
            values = _read_speedfan_fans()
            if values:
                return int(round(max(values)))
        except Exception:
            pass
    fans = getattr(psutil, "sensors_fans", None)
    if fans is not None:
        try:
            found = []
            for entries in fans().values():
                for entry in entries:
                    current = getattr(entry, "current", 0)
                    if current:
                        found.append(current)
            if found:
                return int(round(max(found)))
        except Exception:
            pass
    return 0


def _read_speedfan_fans() -> list[float] | None:
    global _speedfan_api
    if os.name != "nt":
        return None
    if _speedfan_api is None:
        # Reuse the mapping setup performed by the temperature reader.
        _read_speedfan_temps()
    if _speedfan_api is None:
        return None
    ctypes_mod, open_mapping, map_view, unmap_view, close_handle = _speedfan_api
    handle = open_mapping(0x0004, False, "SFSharedMemory_ALM")
    if not handle:
        return None
    try:
        view = map_view(handle, 0x0004, 0, 0, 0)
        if not view:
            return None
        try:
            raw = ctypes_mod.string_at(view, 1024)
            (
                _version,
                _flags,
                _memsize,
                _sm_handle,
                num_temps,
                num_fans,
                _num_volts,
            ) = struct.unpack_from("<HHIIHHH", raw, 0)
            if num_temps > 32 or num_fans > 32:
                return None
            if num_fans == 0:
                return []
            offset = 18 + num_temps * 4
            values = struct.unpack_from(f"<{num_fans}i", raw, offset)
            return [value for value in values if value > 0]
        finally:
            unmap_view(view)
    finally:
        close_handle(handle)


def _rtss_fps() -> int:
    """Read the current FPS from RivaTuner Statistics Server, if running."""
    if os.name != "nt":
        return 0
    try:
        import ctypes
        import ctypes.wintypes as wt

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        open_mapping = kernel32.OpenFileMappingW
        open_mapping.argtypes = [wt.DWORD, wt.BOOL, wt.LPCWSTR]
        open_mapping.restype = wt.HANDLE
        map_view = kernel32.MapViewOfFile
        map_view.argtypes = [
            wt.HANDLE,
            wt.DWORD,
            wt.DWORD,
            wt.DWORD,
            ctypes.c_size_t,
        ]
        map_view.restype = ctypes.c_void_p
        unmap_view = kernel32.UnmapViewOfFile
        unmap_view.argtypes = [ctypes.c_void_p]
        close_handle = kernel32.CloseHandle
        close_handle.argtypes = [wt.HANDLE]

        handle = open_mapping(0x0004, False, "RTSSSharedMemoryV2")
        if not handle:
            return 0
        try:
            view = map_view(handle, 0x0004, 0, 0, 0)
            if not view:
                return 0
            try:
                raw = ctypes.string_at(view, 65536)
                if len(raw) < 36:
                    return 0
                signature, _version, entry_size, arr_offset, arr_size = (
                    struct.unpack_from("<IIIII", raw, 0)
                )
                if signature != 0x52545353 or entry_size < 284:
                    return 0
                count = arr_size // entry_size
                best = 0
                for index in range(min(count, 64)):
                    offset = arr_offset + index * entry_size
                    if offset + 284 > len(raw):
                        break
                    _pid, _name, _flags, time0, time1, frames, _frame_time = (
                        struct.unpack_from("<I260sIIIII", raw, offset)
                    )
                    if time1 > time0 and frames:
                        fps = int(round(1000.0 * frames / (time1 - time0)))
                        if fps > best:
                            best = fps
                return best
            finally:
                unmap_view(view)
        finally:
            close_handle(handle)
    except Exception:
        return 0


def collect_stats() -> dict[str, int]:
    gpu_load, gpu_temp, vram_used, vram_total = gpu_stats()
    net = psutil.net_io_counters()
    vm = psutil.virtual_memory()
    net_up, net_down = _network_speed(net)
    with _net_lock:
        net_ok, net_ms = _net_ok, _net_ms
    return {
        "cpu": cpu_usage(),
        "ram": int(round(vm.percent)),
        "ram_used_mb": vm.used // (1024 * 1024),
        "ram_total_mb": vm.total // (1024 * 1024),
        "gpu": gpu_load,
        "gput": gpu_temp,
        "vram_used_mb": vram_used,
        "vram_total_mb": vram_total,
        "cput": cpu_temperature(),
        "freq": cpu_frequency(),
        "net_ok": net_ok,
        "net_ms": net_ms,
        "net_up": net_up,
        "net_down": net_down,
        "net_sent": net.bytes_sent // 1024,
        "net_recv": net.bytes_recv // 1024,
        "disk": _disk_percent(),
        "fan": _fan_speed(),
        "fps": _rtss_fps(),
        "uptime": int(time.time() - psutil.boot_time()),
    }
