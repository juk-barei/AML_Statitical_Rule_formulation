"""Step 7 effect sizes: eta-squared, omega-squared, Cliff's delta (O(n log n)), and bootstrap CIs."""
from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import numpy as np
from scipy import stats


def _label_eta_omega(val: float) -> str:
    if not np.isfinite(val):
        return "undefined"
    if val < 0.01:
        return "negligible"
    if val < 0.06:
        return "small"
    if val < 0.14:
        return "medium"
    return "large"


def _label_cliffs_delta(delta: float) -> str:
    if not np.isfinite(delta):
        return "undefined"
    abs_d = abs(delta)
    if abs_d < 0.147:
        return "negligible"
    if abs_d < 0.33:
        return "small"
    if abs_d < 0.474:
        return "medium"
    return "large"


def eta_and_omega_squared(groups: Mapping[str, np.ndarray]) -> dict[str, Any]:
    """Compute exact ANOVA eta-squared and bias-corrected omega-squared."""
    arrays = [
        np.asarray(vals, dtype=float)[np.isfinite(np.asarray(vals, dtype=float))]
        for vals in groups.values()
    ]
    arrays = [a for a in arrays if a.size >= 2]
    k = len(arrays)
    if k < 2:
        return {"eta_squared": float("nan"), "omega_squared": float("nan"), "magnitude": "undefined"}

    pooled = np.concatenate(arrays)
    n_total = float(pooled.size)
    grand_mean = float(np.mean(pooled))
    ss_between = float(sum(a.size * (float(np.mean(a)) - grand_mean) ** 2 for a in arrays))
    ss_within = float(sum(float(np.sum((a - float(np.mean(a))) ** 2)) for a in arrays))
    ss_total = ss_between + ss_within
    if ss_total <= 1e-18:
        return {"eta_squared": 0.0, "omega_squared": 0.0, "magnitude": "negligible"}

    eta_sq = ss_between / ss_total
    ms_within = ss_within / max(n_total - k, 1.0)
    omega_sq = max(0.0, (ss_between - (k - 1.0) * ms_within) / (ss_total + ms_within))
    return {
        "eta_squared": float(eta_sq),
        "omega_squared": float(omega_sq),
        "magnitude": _label_eta_omega(omega_sq),
    }


def cliffs_delta(
    x: np.ndarray,
    y: np.ndarray,
    *,
    n_boot: int = 1_000,
    boot_cap: int = 10_000,
    seed: int = 42,
) -> dict[str, Any]:
    """Compute exact rank-based Cliff's delta via Mann-Whitney U plus bootstrap 95% CI."""
    ax = np.asarray(x, dtype=float)
    ay = np.asarray(y, dtype=float)
    ax = ax[np.isfinite(ax)]
    ay = ay[np.isfinite(ay)]
    if ax.size == 0 or ay.size == 0:
        return {
            "cliffs_delta": float("nan"),
            "ci_low": float("nan"),
            "ci_high": float("nan"),
            "magnitude": "undefined",
            "n_a": int(ax.size),
            "n_b": int(ay.size),
            "boot_cap": int(boot_cap),
            "boot_capped": False,
        }

    u_stat, _ = stats.mannwhitneyu(ax, ay, alternative="two-sided", method="asymptotic")
    delta = (2.0 * float(u_stat)) / (float(ax.size) * float(ay.size)) - 1.0

    rng = np.random.default_rng(seed)
    capped = bool(ax.size > boot_cap or ay.size > boot_cap)
    bx = ax if ax.size <= boot_cap else rng.choice(ax, size=boot_cap, replace=False)
    by = ay if ay.size <= boot_cap else rng.choice(ay, size=boot_cap, replace=False)
    boot_vals = np.empty(n_boot, dtype=float)
    for b in range(n_boot):
        dx = bx[rng.integers(0, bx.size, size=bx.size)]
        dy = by[rng.integers(0, by.size, size=by.size)]
        ub, _ = stats.mannwhitneyu(dx, dy, alternative="two-sided", method="asymptotic")
        boot_vals[b] = (2.0 * float(ub)) / (float(dx.size) * float(dy.size)) - 1.0
    ci_low, ci_high = np.percentile(boot_vals, [2.5, 97.5])

    return {
        "cliffs_delta": float(delta),
        "ci_low": float(ci_low),
        "ci_high": float(ci_high),
        "magnitude": _label_cliffs_delta(delta),
        "n_a": int(ax.size),
        "n_b": int(ay.size),
        "boot_cap": int(boot_cap),
        "boot_capped": capped,
    }


def cohens_d_welch(x: np.ndarray, y: np.ndarray) -> float:
    """Compute unequal-variance standardized mean difference."""
    ax = np.asarray(x, dtype=float)
    ay = np.asarray(y, dtype=float)
    ax = ax[np.isfinite(ax)]
    ay = ay[np.isfinite(ay)]
    if ax.size < 2 or ay.size < 2:
        return float("nan")
    denom = math.sqrt((float(np.var(ax, ddof=1)) + float(np.var(ay, ddof=1))) / 2.0)
    if denom <= 1e-18:
        return 0.0
    return float((np.mean(ax) - np.mean(ay)) / denom)
