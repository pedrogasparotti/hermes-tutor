#!/usr/bin/env python3
"""Sample CPU, memory and GPU use once a second into a CSV, to join with drill runs by time.

usage: python3 -I scripts/resmon.py [--until 2026-12-16T08:40] [--interval 1] [--out FILE]

Read-only, no sudo: ps (CPU time and RSS per process), ioreg (GPU busy % and GPU memory in use),
vm_stat and sysctl (system memory, swap, memory level), Ollama's /api/ps every 5 samples (loaded
models and their GPU memory). CPU is the change in cumulative CPU time between samples divided by
the wall time (cores busy), not ps's decaying %CPU. Process groups:
  runner  'ollama runner' processes (the loaded model; its name is in --model)
  server  'ollama serve'
  hermes  every process of Hermes's bundled Python (gateway, one-shot clients, code kernels)
The GPU numbers are system-wide; during a drill the model runner is the main GPU user.
"""
import argparse
import csv
import json
import re
import subprocess
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERMES_PY = str(Path.home() / ".hermes/tools/python")
FIELDS = ["ts", "runner_model", "runner_cpu", "runner_rss_mb", "server_cpu", "server_rss_mb", "hermes_cpu",
          "hermes_rss_mb", "gpu_busy_pct", "gpu_mem_mb", "sys_used_mb", "swap_used_mb", "mem_level", "loaded"]


def cpu_seconds(text):
    """ps TIME: 'M:SS.ss', 'H:MM:SS.ss' or 'D-HH:MM:SS' -> seconds."""
    days, _, rest = text.rpartition("-")
    parts = [float(p) for p in rest.split(":")]
    secs = sum(v * 60 ** i for i, v in enumerate(reversed(parts)))
    return secs + (int(days) * 86400 if days else 0)


def processes():
    out = subprocess.run(["ps", "-axo", "pid=,time=,rss=,args="], capture_output=True, text=True).stdout
    procs = {}
    for line in out.splitlines():
        m = re.match(r"\s*(\d+)\s+(\S+)\s+(\d+)\s+(.*)", line)
        if not m:
            continue
        args = m.group(4)
        group = ("runner" if "ollama runner" in args else "server" if "ollama serve" in args
                 else "hermes" if args.startswith(HERMES_PY) else None)
        if group:
            procs[int(m.group(1))] = (group, cpu_seconds(m.group(2)), int(m.group(3)) / 1024, args)
    return procs


def gpu():
    out = subprocess.run(["ioreg", "-r", "-d", "1", "-w", "0", "-c", "IOAccelerator"], capture_output=True, text=True).stdout
    busy = re.search(r'"Device Utilization %"=(\d+)', out)
    mem = re.search(r'"In use system memory"=(\d+)', out)
    return (int(busy.group(1)) if busy else "", round(int(mem.group(1)) / 2 ** 20) if mem else "")


def system_memory():
    vm = subprocess.run(["vm_stat"], capture_output=True, text=True).stdout
    page = int(re.search(r"page size of (\d+)", vm).group(1))
    pages = {k: int(v) for k, v in re.findall(r"^(.+?):\s+(\d+)\.", vm, re.M)}
    used = (pages.get("Pages active", 0) + pages.get("Pages wired down", 0)
            + pages.get("Pages occupied by compressor", 0)) * page / 2 ** 20
    swap = subprocess.run(["sysctl", "-n", "vm.swapusage"], capture_output=True, text=True).stdout
    m = re.search(r"used = ([\d.]+)M", swap)
    level = subprocess.run(["sysctl", "-n", "kern.memorystatus_level"], capture_output=True, text=True).stdout.strip()
    return round(used), (round(float(m.group(1))) if m else ""), level


def loaded_models():
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/ps", timeout=2) as r:
            models = json.load(r).get("models", [])
        return ";".join(f"{m['name']}:{round(m.get('size_vram', 0) / 2 ** 20)}" for m in models)
    except (OSError, ValueError):
        return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--until", default="9999")
    ap.add_argument("--interval", type=float, default=1.0)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    out = Path(a.out or ROOT / f"exercises/resources/resmon-{datetime.now():%Y%m%dT%H%M%S}.csv")
    out.parent.mkdir(parents=True, exist_ok=True)
    prev, prev_t, loaded, n = processes(), time.monotonic(), loaded_models(), 0
    with out.open("w", newline="", buffering=1) as f:
        w = csv.writer(f)
        w.writerow(FIELDS)
        while datetime.now().isoformat() < a.until:
            time.sleep(max(0.0, a.interval - (time.monotonic() - prev_t)))
            now, t = processes(), time.monotonic()
            dt = t - prev_t
            cpu, rss, model = {"runner": 0.0, "server": 0.0, "hermes": 0.0}, {"runner": 0.0, "server": 0.0, "hermes": 0.0}, ""
            for pid, (group, secs, mb, args) in now.items():
                before = prev.get(pid)
                cpu[group] += max(0.0, secs - before[1]) if before else secs if n else 0.0  # a new process: all its CPU is recent
                rss[group] += mb
                if group == "runner":
                    m = re.search(r"--model\s+(\S+)", args)
                    model = m.group(1) if m else model
            n += 1
            if n % 5 == 0:
                loaded = loaded_models()
            busy, gmem = gpu()
            used, swap, level = system_memory()
            w.writerow([datetime.now().isoformat(timespec="seconds"), model,
                        round(cpu["runner"] / dt, 3), round(rss["runner"]), round(cpu["server"] / dt, 3),
                        round(rss["server"]), round(cpu["hermes"] / dt, 3), round(rss["hermes"]),
                        busy, gmem, used, swap, level, loaded])
            prev, prev_t = now, t


if __name__ == "__main__":
    main()
