"""Local capacity measurements and admission rules for independent Isaac workers."""
import json
import os
from pathlib import Path
import shutil
import subprocess


def save(path, value):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2))
    temp.replace(path)


def measure(directory):
    mem = next(line for line in Path("/proc/meminfo").read_text().splitlines()
               if line.startswith("MemAvailable:"))
    stats = dict(available_ram_gib=round(int(mem.split()[1]) / 1024**2, 2),
                 free_disk_gib=round(shutil.disk_usage(directory).free / 1024**3, 2),
                 cpu_count=len(os.sched_getaffinity(0)), load_1m=os.getloadavg()[0])
    try:
        values = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=utilization.gpu,memory.free",
             "--format=csv,noheader,nounits", "-i", "0"], text=True, timeout=3)
        stats["gpu_busy_pct"], stats["free_vram_mib"] = map(int, values.split(","))
    except (OSError, ValueError, subprocess.SubprocessError):
        stats["free_vram_mib"] = None
    return stats


def capacity(stats, active, maximum, threads, remaining_hours):
    # Reserve space for the desktop and for the remaining SQLite writes.
    limits = [maximum, max(0, stats["cpu_count"] - 2) // threads,
              active + int((stats["available_ram_gib"] - 6) // 3),
              int((stats["free_disk_gib"] - 5) / max(.25, .25 * remaining_hours))]
    vram = stats["free_vram_mib"]
    limits.append(active if vram is None and active else
                  1 if vram is None else active + (vram - 1024) // 768)
    if stats["load_1m"] > stats["cpu_count"]:
        limits.append(max(1, active - 1))
    return max(0, min(limits))
