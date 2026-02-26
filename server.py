#!/usr/bin/env python3
"""CRUCIBLE — System monitoring dashboard backend."""

import json
import os
import shutil
import subprocess
import time
import platform
import socket
from pathlib import Path
from datetime import datetime, timezone

import psutil
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, Response

app = FastAPI(title="Crucible Dashboard")

# ---------------------------------------------------------------------------
# GPU helpers (pynvml)
# ---------------------------------------------------------------------------
_nvml_ok = False


def _init_nvml():
    global _nvml_ok
    if _nvml_ok:
        return True
    try:
        import pynvml
        pynvml.nvmlInit()
        _nvml_ok = True
        return True
    except Exception:
        return False


def _gpu_info():
    if not _init_nvml():
        return []
    import pynvml
    gpus = []
    count = pynvml.nvmlDeviceGetCount()
    for i in range(count):
        h = pynvml.nvmlDeviceGetHandleByIndex(i)
        mem = pynvml.nvmlDeviceGetMemoryInfo(h)
        util = pynvml.nvmlDeviceGetUtilizationRates(h)
        try:
            temp = pynvml.nvmlDeviceGetTemperature(h, pynvml.NVML_TEMPERATURE_GPU)
        except Exception:
            temp = None
        try:
            power = pynvml.nvmlDeviceGetPowerUsage(h) / 1000.0
        except Exception:
            power = None
        try:
            power_limit = pynvml.nvmlDeviceGetEnforcedPowerLimit(h) / 1000.0
        except Exception:
            power_limit = None
        try:
            fan = pynvml.nvmlDeviceGetFanSpeed(h)
        except Exception:
            fan = None
        try:
            clk_gpu = pynvml.nvmlDeviceGetClockInfo(h, pynvml.NVML_CLOCK_GRAPHICS)
        except Exception:
            clk_gpu = None
        try:
            clk_mem = pynvml.nvmlDeviceGetClockInfo(h, pynvml.NVML_CLOCK_MEM)
        except Exception:
            clk_mem = None
        gpus.append({
            "index": i,
            "name": pynvml.nvmlDeviceGetName(h),
            "utilization": util.gpu,
            "memory_used": mem.used,
            "memory_total": mem.total,
            "memory_percent": round(mem.used / mem.total * 100, 1) if mem.total else 0,
            "temperature": temp,
            "power_draw": round(power, 1) if power is not None else None,
            "power_limit": round(power_limit, 1) if power_limit is not None else None,
            "fan_speed": fan,
            "clock_gpu": clk_gpu,
            "clock_mem": clk_mem,
        })
    return gpus


# ---------------------------------------------------------------------------
# HuggingFace cache
# ---------------------------------------------------------------------------
def _hf_models():
    hf_dir = Path.home() / ".cache" / "huggingface" / "hub"
    if not hf_dir.exists():
        return []
    models = []
    for d in sorted(hf_dir.iterdir()):
        if d.name.startswith("models--"):
            parts = d.name.split("--", 2)
            if len(parts) == 3:
                author, name = parts[1], parts[2]
            else:
                author, name = "", parts[1]
            total = 0
            try:
                for f in d.rglob("*"):
                    if f.is_file():
                        total += f.stat().st_size
            except PermissionError:
                pass
            refs_dir = d / "refs"
            revision = None
            if refs_dir.exists():
                for ref_file in refs_dir.iterdir():
                    try:
                        revision = ref_file.read_text().strip()[:12]
                    except Exception:
                        pass
                    break
            models.append({
                "author": author,
                "name": name,
                "full_name": f"{author}/{name}" if author else name,
                "size_bytes": total,
                "size_human": _human_bytes(total),
                "revision": revision,
                "path": str(d),
            })
    return models


def _human_bytes(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024.0:
            return f"{n:.1f} {unit}"
        n /= 1024.0
    return f"{n:.1f} PB"


# ---------------------------------------------------------------------------
# System info
# ---------------------------------------------------------------------------
_boot_time = psutil.boot_time()


def _cpu_model_name():
    """Read CPU model from /proc/cpuinfo (platform.processor() is useless on Linux)."""
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except Exception:
        pass
    return platform.processor() or "Unknown"


def _system_info():
    now = time.time()
    uptime_s = int(now - _boot_time)
    days, rem = divmod(uptime_s, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, _ = divmod(rem, 60)
    uptime_str = ""
    if days:
        uptime_str += f"{days}d "
    uptime_str += f"{hours}h {minutes}m"
    return {
        "hostname": socket.gethostname(),
        "os": f"{platform.system()} {platform.release()}",
        "distro": platform.freedesktop_os_release().get("PRETTY_NAME", "Unknown"),
        "kernel": platform.release(),
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "uptime_seconds": uptime_s,
        "uptime_human": uptime_str,
        "boot_time": datetime.fromtimestamp(_boot_time, tz=timezone.utc).isoformat(),
        "current_time": datetime.now(tz=timezone.utc).isoformat(),
    }


# ---------------------------------------------------------------------------
# Main metrics endpoint
# ---------------------------------------------------------------------------
@app.get("/api/metrics")
def get_metrics():
    cpu_percent_per_core = psutil.cpu_percent(interval=0.3, percpu=True)
    cpu_percent_total = sum(cpu_percent_per_core) / len(cpu_percent_per_core)
    cpu_freq = psutil.cpu_freq()
    load1, load5, load15 = os.getloadavg()
    mem = psutil.virtual_memory()
    swap = psutil.swap_memory()

    disks = []
    for part in psutil.disk_partitions(all=False):
        if part.mountpoint in ("/", "/home", "/boot", "/boot/efi", "/tmp"):
            try:
                usage = psutil.disk_usage(part.mountpoint)
                disks.append({
                    "device": part.device,
                    "mountpoint": part.mountpoint,
                    "fstype": part.fstype,
                    "total": usage.total,
                    "used": usage.used,
                    "free": usage.free,
                    "percent": usage.percent,
                })
            except PermissionError:
                pass

    net = psutil.net_io_counters()
    net_per = psutil.net_io_counters(pernic=True)
    nics = {}
    for nic_name, counters in net_per.items():
        if nic_name == "lo":
            continue
        nics[nic_name] = {
            "bytes_sent": counters.bytes_sent,
            "bytes_recv": counters.bytes_recv,
            "packets_sent": counters.packets_sent,
            "packets_recv": counters.packets_recv,
        }

    procs = []
    for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent", "username", "status"]):
        try:
            info = p.info
            if info["cpu_percent"] is not None and info["cpu_percent"] > 0.0:
                procs.append(info)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    procs.sort(key=lambda x: x.get("cpu_percent", 0), reverse=True)

    temps = {}
    try:
        t = psutil.sensors_temperatures()
        if t:
            for chip, entries in t.items():
                for entry in entries:
                    if entry.current and entry.current > 0:
                        temps[f"{chip}/{entry.label or 'temp'}"] = round(entry.current, 1)
    except Exception:
        pass

    return {
        "system": _system_info(),
        "cpu": {
            "model": _cpu_model_name(),
            "total_percent": round(cpu_percent_total, 1),
            "per_core": cpu_percent_per_core,
            "core_count": psutil.cpu_count(logical=False),
            "thread_count": psutil.cpu_count(logical=True),
            "frequency_current": round(cpu_freq.current, 0) if cpu_freq else None,
            "frequency_max": round(cpu_freq.max, 0) if cpu_freq and cpu_freq.max else None,
            "load_1": round(load1, 2),
            "load_5": round(load5, 2),
            "load_15": round(load15, 2),
            "temperatures": temps,
        },
        "memory": {
            "total": mem.total,
            "used": mem.used,
            "available": mem.available,
            "percent": mem.percent,
            "cached": mem.cached if hasattr(mem, 'cached') else 0,
            "buffers": mem.buffers if hasattr(mem, 'buffers') else 0,
            "swap_total": swap.total,
            "swap_used": swap.used,
            "swap_percent": swap.percent,
        },
        "gpu": _gpu_info(),
        "disk": disks,
        "network": {
            "total_bytes_sent": net.bytes_sent,
            "total_bytes_recv": net.bytes_recv,
            "total_packets_sent": net.packets_sent,
            "total_packets_recv": net.packets_recv,
            "interfaces": nics,
        },
        "processes": procs[:20],
        "process_count": len(psutil.pids()),
        "users": [{"name": u.name, "terminal": u.terminal or "?", "host": u.host or "local"} for u in psutil.users()],
        "huggingface": _hf_models(),
    }


# ---------------------------------------------------------------------------
# Docker helpers
# ---------------------------------------------------------------------------
def _docker_cmd(args, timeout=30):
    """Run a docker CLI command, return (success, stdout)."""
    try:
        r = subprocess.run(
            ["docker"] + args,
            capture_output=True, text=True, timeout=timeout,
        )
        return r.returncode == 0, r.stdout.strip(), r.stderr.strip()
    except FileNotFoundError:
        return False, "", "Docker not found"
    except subprocess.TimeoutExpired:
        return False, "", "Command timed out"
    except Exception as e:
        return False, "", str(e)


def _parse_ndjson(text):
    """Parse newline-delimited JSON."""
    items = []
    for line in text.splitlines():
        line = line.strip()
        if line:
            try:
                items.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return items


@app.get("/api/docker")
def get_docker():
    # Containers
    ok, out, _ = _docker_cmd([
        "ps", "-a", "--format",
        '{{json .}}',
    ])
    containers = _parse_ndjson(out) if ok else []

    # Images
    ok, out, _ = _docker_cmd([
        "images", "--format",
        '{{json .}}',
    ])
    images = _parse_ndjson(out) if ok else []

    # Volumes
    ok, out, _ = _docker_cmd([
        "volume", "ls", "--format",
        '{{json .}}',
    ])
    volumes = _parse_ndjson(out) if ok else []

    # Disk usage summary
    ok, out, _ = _docker_cmd(["system", "df", "--format", '{{json .}}'])
    disk_usage = _parse_ndjson(out) if ok else []

    return {
        "containers": containers,
        "images": images,
        "volumes": volumes,
        "disk_usage": disk_usage,
    }


# --- Docker actions ---

@app.post("/api/docker/container/stop")
def docker_container_stop(id: str):
    ok, out, err = _docker_cmd(["stop", id])
    return {"success": ok, "message": out or err}


@app.post("/api/docker/container/start")
def docker_container_start(id: str):
    ok, out, err = _docker_cmd(["start", id])
    return {"success": ok, "message": out or err}


@app.post("/api/docker/container/remove")
def docker_container_remove(id: str):
    ok, out, err = _docker_cmd(["rm", "-f", id])
    return {"success": ok, "message": out or err}


@app.post("/api/docker/image/remove")
def docker_image_remove(id: str):
    ok, out, err = _docker_cmd(["rmi", id])
    return {"success": ok, "message": out or err}


@app.post("/api/docker/volume/remove")
def docker_volume_remove(id: str):
    ok, out, err = _docker_cmd(["volume", "rm", id])
    return {"success": ok, "message": out or err}


@app.post("/api/docker/prune/containers")
def docker_prune_containers():
    ok, out, err = _docker_cmd(["container", "prune", "-f"])
    return {"success": ok, "message": out or err}


@app.post("/api/docker/prune/images")
def docker_prune_images():
    ok, out, err = _docker_cmd(["image", "prune", "-af"])
    return {"success": ok, "message": out or err}


@app.post("/api/docker/prune/volumes")
def docker_prune_volumes():
    ok, out, err = _docker_cmd(["volume", "prune", "-af"])
    return {"success": ok, "message": out or err}


@app.post("/api/docker/prune/buildcache")
def docker_prune_buildcache():
    ok, out, err = _docker_cmd(["builder", "prune", "-af"], timeout=120)
    return {"success": ok, "message": out or err}


@app.post("/api/docker/prune/system")
def docker_prune_system():
    ok, out, err = _docker_cmd(["system", "prune", "-af", "--volumes"], timeout=120)
    return {"success": ok, "message": out or err}


# ---------------------------------------------------------------------------
# HuggingFace cache management
# ---------------------------------------------------------------------------
@app.post("/api/huggingface/remove")
def hf_remove_model(dir_name: str):
    """Remove a single model from the HF cache by its directory name."""
    hf_dir = Path.home() / ".cache" / "huggingface" / "hub"
    target = hf_dir / dir_name
    if not target.exists() or not target.is_dir():
        return {"success": False, "message": "Model directory not found"}
    if not dir_name.startswith("models--"):
        return {"success": False, "message": "Invalid model directory"}
    try:
        shutil.rmtree(target)
        return {"success": True, "message": f"Removed {dir_name}"}
    except Exception as e:
        return {"success": False, "message": str(e)}


@app.post("/api/huggingface/clear")
def hf_clear_cache():
    """Remove ALL models from the HF cache."""
    hf_dir = Path.home() / ".cache" / "huggingface" / "hub"
    if not hf_dir.exists():
        return {"success": False, "message": "Cache directory not found"}
    removed = 0
    for d in hf_dir.iterdir():
        if d.name.startswith("models--") and d.is_dir():
            try:
                shutil.rmtree(d)
                removed += 1
            except Exception:
                pass
    return {"success": True, "message": f"Removed {removed} models"}


# ---------------------------------------------------------------------------
# Serve the static frontend
# ---------------------------------------------------------------------------
static_dir = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


@app.get("/favicon.ico")
def favicon():
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect width="100" height="100" fill="#0A0C10"/><text y=".88em" x="10" font-size="80" fill="#00D4AA">&#x25A3;</text></svg>'
    return Response(content=svg, media_type="image/svg+xml")


@app.get("/")
def index():
    return FileResponse(str(static_dir / "index.html"))
