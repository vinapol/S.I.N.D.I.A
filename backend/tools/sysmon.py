"""Moniteur système SINDIA — CPU, RAM, disque, charge, top process.

100 % local via psutil ; la mesure CPU (cpu_percent) prend 0,2 s par appel,
le reste est quasi gratuit. Aucun état caché : chaque appel est un instantané.
"""

from __future__ import annotations

import os
from typing import Any

_TOP_N = 5


def system_snapshot() -> dict[str, Any]:
    """Instantané de l'état de la machine (valeurs adaptées à l'affichage)."""
    import psutil

    cpu_total = psutil.cpu_percent(interval=0.2)
    per_core = psutil.cpu_percent(interval=0.2, percpu=True)
    vm = psutil.virtual_memory()
    sw = psutil.swap_memory()
    du = psutil.disk_usage(os.path.expanduser("~"))
    load1, load5, load15 = os.getloadavg()
    boot = psutil.boot_time()

    ups = []
    for p in psutil.process_iter(["pid", "name", "memory_percent"]):
        info = p.info
        ups.append({
            "pid": info.get("pid"),
            "name": (info.get("name") or "?")[:30],
            "mem_pct": round(info.get("memory_percent") or 0.0, 1),
        })
    top = sorted(ups, key=lambda x: x["mem_pct"], reverse=True)[:_TOP_N]

    def gib(b: float) -> float:
        return round(b / 1024 ** 3, 2)

    return {
        "ok": True,
        "cpu_pct": cpu_total,
        "cores_pct": [round(c, 1) for c in per_core],
        "n_cores": psutil.cpu_count(),
        "ram_used_gib": gib(vm.used),
        "ram_total_gib": gib(vm.total),
        "ram_pct": round(vm.percent, 1),
        "swap_pct": round(sw.percent, 1),
        "disk_used_gib": gib(du.used),
        "disk_total_gib": gib(du.total),
        "disk_pct": round(du.percent, 1),
        "load5": round(load5, 2),
        "uptime_h": round((psutil.time.time() - boot) / 3600, 1),
        "top_mem": top,
    }
