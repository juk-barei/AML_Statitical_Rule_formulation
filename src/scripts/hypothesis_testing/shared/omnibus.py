"""Step 5 omnibus tests: Welch primary, Kruskal-Wallis sensitivity, classic ANOVA reference, and seed-cluster bootstrap."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats


def _clean_groups(groups: Mapping[str, np.ndarray]) -> dict[str, np.ndarray]:
    cleaned: dict[str, np.ndarray] = {}
    for name, values in groups.items():
        arr = np.asarray(values, dtype=float)
        arr = arr[np.isfinite(arr)]
        if arr.size >= 2:
            cleaned[str(name)] = arr
    if len(cleaned) < 2:
        raise ValueError(f"At least 2 non-empty groups (>=2 obs each) are required, got {list(cleaned)}.")
    return cleaned


def welch_oneway_anova(groups: Mapping[str, np.ndarray]) -> dict[str, Any]:
    """Run exact Welch's one-way ANOVA (primary unequal-variance mean test)."""
    cleaned = _clean_groups(groups)
    names = list(cleaned.keys())
    arrays = [cleaned[name] for name in names]
    k = len(arrays)
    ns = np.array([a.size for a in arrays], dtype=float)
    means = np.array([float(np.mean(a)) for a in arrays], dtype=float)
    variances = np.array([float(np.var(a, ddof=1)) for a in arrays], dtype=float)
    weights = ns / np.maximum(variances, 1e-18)
    w_sum = float(np.sum(weights))
    weighted_mean = float(np.sum(weights * means) / w_sum)

    numerator = float(np.sum(weights * (means - weighted_mean) ** 2)) / (k - 1)
    lambda_term = float(np.sum(((1.0 - weights / w_sum) ** 2) / np.maximum(ns - 1.0, 1.0)))
    denom = 1.0 + (2.0 * (k - 2) / (k * k - 1.0)) * lambda_term
    f_stat = numerator / max(denom, 1e-18)
    df1 = float(k - 1)
    df2 = (k * k - 1.0) / max(3.0 * lambda_term, 1e-18)
    p_val = float(stats.f.sf(f_stat, df1, df2))

    return {
        "test": "welch_anova",
        "role": "primary",
        "arms": ",".join(names),
        "n_total": int(ns.sum()),
        "statistic": float(f_stat),
        "df1": df1,
        "df2": float(df2),
        "p_value": p_val,
    }


def classic_oneway_anova(groups: Mapping[str, np.ndarray]) -> dict[str, Any]:
    """Run classic equal-variance one-way ANOVA (reference only; Welch is primary)."""
    cleaned = _clean_groups(groups)
    names = list(cleaned.keys())
    arrays = [cleaned[name] for name in names]
    f_stat, p_val = stats.f_oneway(*arrays)
    n_total = sum(a.size for a in arrays)
    return {
        "test": "classic_anova",
        "role": "reference_only",
        "arms": ",".join(names),
        "n_total": int(n_total),
        "statistic": float(f_stat),
        "df1": float(len(arrays) - 1),
        "df2": float(n_total - len(arrays)),
        "p_value": float(p_val),
    }


def kruskal_wallis_test(groups: Mapping[str, np.ndarray]) -> dict[str, Any]:
    """Run Kruskal-Wallis distributional sensitivity test (does not fix dependence)."""
    cleaned = _clean_groups(groups)
    names = list(cleaned.keys())
    arrays = [cleaned[name] for name in names]
    h_stat, p_val = stats.kruskal(*arrays)
    return {
        "test": "kruskal_wallis",
        "role": "distributional_sensitivity",
        "arms": ",".join(names),
        "n_total": int(sum(a.size for a in arrays)),
        "statistic": float(h_stat),
        "df1": float(len(arrays) - 1),
        "df2": float("nan"),
        "p_value": float(p_val),
    }


def seed_cluster_bootstrap_diff(
    reference_values: np.ndarray,
    clustered_frame: pd.DataFrame,
    *,
    value_col: str,
    cluster_col: str = "primary_seed_address",
    reference_label: str = "illicit",
    clustered_label: str = "suspicious",
    n_boot: int = 1_000,
    seed: int = 42,
) -> dict[str, Any]:
    """Cluster-bootstrap mean difference ``mean(reference) - mean(clustered)`` resampling seeds."""
    ref_arr = np.asarray(reference_values, dtype=float)
    ref_arr = ref_arr[np.isfinite(ref_arr)]
    valid_cl = clustered_frame[[cluster_col, value_col]].dropna()
    if ref_arr.size < 2 or valid_cl.empty:
        return {
            "contrast": f"{reference_label}_minus_{clustered_label}",
            "n_reference": int(ref_arr.size),
            "n_clustered": int(len(valid_cl)),
            "n_clusters": 0,
            "mean_diff": float("nan"),
            "ci_low": float("nan"),
            "ci_high": float("nan"),
            "p_boot_two_sided": float("nan"),
            "n_boot": int(n_boot),
        }

    # Pre-aggregate per-seed sums and counts so each bootstrap draw is O(n_clusters), not O(n_wallets).
    cl_agg = (
        valid_cl.groupby(cluster_col, sort=False)[value_col]
        .agg(["count", "sum"])
        .reset_index(drop=True)
    )
    cl_counts = cl_agg["count"].to_numpy(dtype=float)
    cl_sums = cl_agg["sum"].to_numpy(dtype=float)
    n_clusters = int(len(cl_counts))
    obs_diff = float(np.mean(ref_arr) - (np.sum(cl_sums) / np.sum(cl_counts)))

    rng = np.random.default_rng(seed)
    boot_diffs = np.empty(n_boot, dtype=float)
    ref_n = ref_arr.size
    for b in range(n_boot):
        ref_draw = ref_arr[rng.integers(0, ref_n, size=ref_n)]
        cl_idx = rng.integers(0, n_clusters, size=n_clusters)
        cl_mean = float(np.sum(cl_sums[cl_idx]) / max(float(np.sum(cl_counts[cl_idx])), 1.0))
        boot_diffs[b] = float(np.mean(ref_draw)) - cl_mean

    ci_low, ci_high = np.percentile(boot_diffs, [2.5, 97.5])
    # Two-sided bootstrap p-value centered around observed shift vs 0.
    centered = boot_diffs - np.mean(boot_diffs)
    p_boot = float((np.sum(np.abs(centered) >= abs(obs_diff)) + 1.0) / (n_boot + 1.0))

    return {
        "contrast": f"{reference_label}_minus_{clustered_label}",
        "n_reference": int(ref_n),
        "n_clustered": int(cl_counts.sum()),
        "n_clusters": n_clusters,
        "mean_diff": obs_diff,
        "ci_low": float(ci_low),
        "ci_high": float(ci_high),
        "p_boot_two_sided": p_boot,
        "n_boot": int(n_boot),
    }
