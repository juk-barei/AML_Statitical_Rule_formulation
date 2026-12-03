"""Step 6 post-hoc tests: Games-Howell, Dunn rank-sum, and Holm-Bonferroni multiplicity control."""
from __future__ import annotations

import itertools
import math
from collections.abc import Mapping, Sequence

import numpy as np
import pandas as pd
from scipy import stats


def holm_adjust(p_values: Sequence[float]) -> list[float]:
    """Compute exact Holm-Bonferroni step-down adjusted p-values."""
    p_arr = np.asarray(p_values, dtype=float)
    m = len(p_arr)
    if m == 0:
        return []
    adjusted = np.full(m, np.nan, dtype=float)
    valid_idx = np.where(np.isfinite(p_arr))[0]
    k = len(valid_idx)
    if k == 0:
        return adjusted.tolist()
    order = valid_idx[np.argsort(p_arr[valid_idx])]
    running_max = 0.0
    for rank_idx, orig_idx in enumerate(order):
        val = min(1.0, float(p_arr[orig_idx]) * (k - rank_idx))
        running_max = max(running_max, val)
        adjusted[orig_idx] = running_max
    return adjusted.tolist()


def games_howell_posthoc(
    groups: Mapping[str, np.ndarray],
    *,
    alpha: float = 0.05,
) -> pd.DataFrame:
    """Run exact pairwise Games-Howell post-hoc test with Studentized range CIs and Holm p-values."""
    cleaned = {
        str(name): np.asarray(vals, dtype=float)[np.isfinite(np.asarray(vals, dtype=float))]
        for name, vals in groups.items()
    }
    names = [name for name, arr in cleaned.items() if arr.size >= 2]
    k = len(names)
    rows: list[dict[str, object]] = []
    if k < 2:
        return pd.DataFrame(rows)

    for left, right in itertools.combinations(names, 2):
        x = cleaned[left]
        y = cleaned[right]
        nx, ny = float(x.size), float(y.size)
        mx, my = float(np.mean(x)), float(np.mean(y))
        vx, vy = float(np.var(x, ddof=1)), float(np.var(y, ddof=1))
        se_sq = vx / nx + vy / ny
        se = math.sqrt(max(se_sq, 1e-18))
        diff = mx - my
        t_stat = abs(diff) / se
        q_stat = t_stat * math.sqrt(2.0)
        df_num = se_sq * se_sq
        df_den = ((vx / nx) ** 2) / max(nx - 1.0, 1.0) + ((vy / ny) ** 2) / max(ny - 1.0, 1.0)
        df_welch = df_num / max(df_den, 1e-18)
        p_val = float(stats.studentized_range.sf(q_stat, k, df_welch))
        q_crit = float(stats.studentized_range.isf(alpha, k, df_welch))
        half_width = (q_crit / math.sqrt(2.0)) * se
        rows.append(
            {
                "method": "games_howell",
                "group_a": left,
                "group_b": right,
                "n_a": int(nx),
                "n_b": int(ny),
                "mean_a": mx,
                "mean_b": my,
                "mean_diff": diff,
                "se": se,
                "df_welch": float(df_welch),
                "q_stat": float(q_stat),
                "p_value": p_val,
                "ci_low": diff - half_width,
                "ci_high": diff + half_width,
            }
        )

    frame = pd.DataFrame(rows)
    frame["p_holm"] = holm_adjust(frame["p_value"].tolist())
    frame["reject_holm"] = frame["p_holm"] < alpha
    return frame


def dunn_posthoc(
    groups: Mapping[str, np.ndarray],
    *,
    alpha: float = 0.05,
) -> pd.DataFrame:
    """Run pairwise Dunn rank-sum test with exact tie correction and Holm adjustment."""
    cleaned = {
        str(name): np.asarray(vals, dtype=float)[np.isfinite(np.asarray(vals, dtype=float))]
        for name, vals in groups.items()
    }
    names = [name for name, arr in cleaned.items() if arr.size >= 2]
    if len(names) < 2:
        return pd.DataFrame()

    pooled = np.concatenate([cleaned[name] for name in names])
    n_total = float(pooled.size)
    ranks = stats.rankdata(pooled)
    _, tie_counts = np.unique(pooled, return_counts=True)
    tie_corr = float(np.sum(tie_counts.astype(float) ** 3 - tie_counts.astype(float)))
    base_var = (n_total * (n_total + 1.0) / 12.0) - (tie_corr / (12.0 * max(n_total - 1.0, 1.0)))

    mean_ranks: dict[str, float] = {}
    counts: dict[str, int] = {}
    cursor = 0
    for name in names:
        size = int(cleaned[name].size)
        mean_ranks[name] = float(np.mean(ranks[cursor : cursor + size]))
        counts[name] = size
        cursor += size

    rows: list[dict[str, object]] = []
    for left, right in itertools.combinations(names, 2):
        se = math.sqrt(max(base_var * (1.0 / counts[left] + 1.0 / counts[right]), 1e-18))
        z_stat = (mean_ranks[left] - mean_ranks[right]) / se
        p_val = float(2.0 * stats.norm.sf(abs(z_stat)))
        rows.append(
            {
                "method": "dunn",
                "group_a": left,
                "group_b": right,
                "n_a": counts[left],
                "n_b": counts[right],
                "mean_rank_diff": mean_ranks[left] - mean_ranks[right],
                "z_stat": float(z_stat),
                "p_value": p_val,
            }
        )

    frame = pd.DataFrame(rows)
    frame["p_holm"] = holm_adjust(frame["p_value"].tolist())
    frame["reject_holm"] = frame["p_holm"] < alpha
    return frame
