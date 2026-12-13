"""Ordered-trend statistics for the H5 proximity gradient (pure, no DB)."""
from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from scipy import stats


def cochran_armitage_trend(
    x: Sequence[float],
    successes: Sequence[float],
    totals: Sequence[float],
) -> dict[str, float]:
    """Cochran–Armitage trend test for a binary response across ordered groups.

    ``x`` are the ordinal group scores (here hop level), ``successes`` and
    ``totals`` the per-group counts. Returns the z statistic and two-sided p.
    """
    xa = np.asarray(x, dtype=float)
    ra = np.asarray(successes, dtype=float)
    na = np.asarray(totals, dtype=float)
    mask = np.isfinite(xa) & np.isfinite(ra) & np.isfinite(na) & (na > 0)
    xa, ra, na = xa[mask], ra[mask], na[mask]
    n = float(na.sum())
    if n <= 0 or xa.size < 2:
        return {"z": float("nan"), "p_value": float("nan"), "n": int(n)}
    r = float(ra.sum())
    p = r / n
    if p <= 0.0 or p >= 1.0:
        return {"z": float("nan"), "p_value": float("nan"), "n": int(n)}
    t = float(np.sum(xa * (ra - na * p)))
    var = p * (1.0 - p) * (float(np.sum(na * xa**2)) - float(np.sum(na * xa)) ** 2 / n)
    if var <= 0.0:
        return {"z": float("nan"), "p_value": float("nan"), "n": int(n)}
    z = t / float(np.sqrt(var))
    return {"z": float(z), "p_value": float(2.0 * stats.norm.sf(abs(z))), "n": int(n)}


def spearman_trend(x: Sequence[float], y: Sequence[float]) -> dict[str, float]:
    """Spearman rank correlation between the ordered group and a continuous response."""
    xa = np.asarray(x, dtype=float)
    ya = np.asarray(y, dtype=float)
    mask = np.isfinite(xa) & np.isfinite(ya)
    if mask.sum() < 3:
        return {"rho": float("nan"), "p_value": float("nan"), "n": int(mask.sum())}
    rho, p = stats.spearmanr(xa[mask], ya[mask])
    return {"rho": float(rho), "p_value": float(p), "n": int(mask.sum())}
