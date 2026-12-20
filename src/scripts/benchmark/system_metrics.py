"""System, CPU, swap, and RAM latency helpers for benchmarking."""
from __future__ import annotations

import os
import platform
import time
from typing import Any

import numpy as np

RESULT_PREFIX = "__BENCHMARK_RESULT__:"


def resolve_n_jobs(raw: str | int, *, no_cpu_margin: bool = False) -> int:
    """Resolve and validate ``--n-jobs`` (``1``, ``N``, or ``max``).

    Rejects values ``<= 0`` or ``> os.cpu_count()``. When ``raw == 'max'`` and
    ``no_cpu_margin`` is False, reserves 2 cores (minimum 1) to avoid freezing
    interactive machines.
    """
    avail = os.cpu_count() or 1
    if isinstance(raw, str):
        cleaned = raw.strip().lower()
        if cleaned == "max":
            return avail if no_cpu_margin else max(1, avail - 2)
        try:
            n = int(cleaned)
        except ValueError as exc:
            raise ValueError(f"n_jobs must be a positive integer or 'max', got {raw!r}") from exc
    else:
        n = int(raw)

    if n <= 0:
        raise ValueError(f"n_jobs must be >= 1, got {n}")
    if n > avail:
        raise ValueError(f"n_jobs ({n}) exceeds available CPU cores ({avail})")
    return n


def read_swap_mb() -> tuple[float | None, float | None]:
    """Return ``(swap_total_mb, swap_used_mb)`` using ``/proc/meminfo`` on Linux."""
    meminfo = Path_read_meminfo()
    if meminfo is not None:
        total_kb = meminfo.get("SwapTotal")
        free_kb = meminfo.get("SwapFree")
        if total_kb is not None and free_kb is not None:
            used_kb = max(0, total_kb - free_kb)
            return round(total_kb / 1024.0, 2), round(used_kb / 1024.0, 2)
    return None, None


def Path_read_meminfo() -> dict[str, int] | None:
    try:
        with open("/proc/meminfo", encoding="utf-8") as f:
            out: dict[str, int] = {}
            for line in f:
                parts = line.split(":")
                if len(parts) != 2:
                    continue
                val_parts = parts[1].strip().split()
                if val_parts and val_parts[0].isdigit():
                    out[parts[0]] = int(val_parts[0])
            return out
    except OSError:
        return None


def read_total_ram_gb() -> float | None:
    try:
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        return round((pages * page_size) / (1024.0**3), 2)
    except (ValueError, OSError, AttributeError):
        return None


def measure_ram_latency_ns(n_elements: int = 4_000_000, n_hops: int = 100_000) -> float | None:
    """Measure approximate random-access RAM latency (ns per dependent hop)."""
    try:
        rng = np.random.default_rng(42)
        perm = rng.permutation(n_elements).astype(np.int32)
        idx = 0
        t0 = time.perf_counter_ns()
        for _ in range(n_hops):
            idx = int(perm[idx])
        elapsed_ns = time.perf_counter_ns() - t0
        # Keep idx observable to prevent dead-code elimination.
        if idx < 0:
            return None
        return round(elapsed_ns / n_hops, 2)
    except Exception:  # noqa: BLE001 — optional RAM latency probe
        return None


def collect_environment_metadata(*, include_latency: bool = True) -> dict[str, Any]:
    """Collect OS, CPU, RAM, swap, and optional RAM latency metadata."""
    swap_total_mb, swap_used_mb = read_swap_mb()
    return {
        "os": platform.system(),
        "os_release": platform.release(),
        "platform": platform.platform(),
        "cpu_count": os.cpu_count() or 1,
        "total_ram_gb": read_total_ram_gb(),
        "swap_total_mb": swap_total_mb,
        "swap_used_mb": swap_used_mb,
        "ram_latency_ns": measure_ram_latency_ns() if include_latency else None,
    }
