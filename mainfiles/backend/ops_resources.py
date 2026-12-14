"""ops_resources.py — host resource strip data (Phase F P3-74, #55 K7).

CPU / memory / disk / health for the local machine, shown on the Runs
page beside the live run board. Honest values only: anything that
cannot be measured is None (rendered "unavailable"), never invented.
No web terminal — Sangam is not a server manager (D-P3-74-5).
"""

from __future__ import annotations

import contextlib
import os
import shutil
from pathlib import Path
from typing import Any

from .config import BASE_DIR


def _memory() -> dict[str, Any]:
    try:
        import psutil  # noqa: PLC0415 — optional dependency, probed lazily

        vm = psutil.virtual_memory()
        return {"total_bytes": int(vm.total), "available_bytes": int(vm.available),
                "used_percent": float(vm.percent)}
    except Exception:  # noqa: BLE001 — fall back to /proc, then unavailable
        pass
    try:
        info: dict[str, int] = {}
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            key, _, rest = line.partition(":")
            parts = rest.split()
            if parts and parts[0].isdigit():
                info[key.strip()] = int(parts[0]) * 1024
        total = info.get("MemTotal")
        available = info.get("MemAvailable")
        if total and available is not None:
            return {"total_bytes": total, "available_bytes": available,
                    "used_percent": round(100.0 * (1 - available / total), 1)}
    except OSError:
        pass
    return {"total_bytes": None, "available_bytes": None, "used_percent": None}


def _cpu() -> dict[str, Any]:
    cores = os.cpu_count()
    load1 = load5 = load15 = None
    with contextlib.suppress(OSError, AttributeError):
        load1, load5, load15 = (round(v, 2) for v in os.getloadavg())
    percent = None
    try:
        import psutil  # noqa: PLC0415 — optional dependency, probed lazily

        percent = float(psutil.cpu_percent(interval=0.1))
    except Exception:  # noqa: BLE001 — load average still reported
        percent = None
    return {"cores": cores, "load_1m": load1, "load_5m": load5,
            "load_15m": load15, "used_percent": percent}


def host_resources(data_dir: Path | None = None) -> dict[str, Any]:
    """Host CPU/memory/disk snapshot (disk measured on the data dir)."""
    target = Path(data_dir) if data_dir else BASE_DIR
    try:
        usage = shutil.disk_usage(target)
        disk = {"path": str(target), "total_bytes": usage.total,
                "free_bytes": usage.free,
                "used_percent": round(100.0 * usage.used / usage.total, 1)
                if usage.total else None}
    except OSError:
        disk = {"path": str(target), "total_bytes": None, "free_bytes": None,
                "used_percent": None}
    return {"cpu": _cpu(), "memory": _memory(), "disk": disk}
