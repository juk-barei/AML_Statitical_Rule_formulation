"""H1 robustness sensitivities: survey-weighted, activity-stratified, threshold curve.

The matched test in ``main.py`` is unweighted (ATT on the activity-balanced
sample). This module adds three read-only sensitivities on the same frame:

1. ``weighted_contrast`` — post-stratified survey weights (``sampling_weight``):
   illicit is a census (weight 1), licit is reweighted to the eligible
   population, suspicious carries a cluster weight. Reported with a stratified
   bootstrap CI/p; no parametric weighted t (weights are not frequency counts).
2. ``stratified_contrast`` — illicit vs licit inside each ``activity_band`` plus
   a Mantel-Haenszel pooled risk difference / odds ratio.
3. ``threshold_sensitivity`` — pass rates for average and MIN hold across
   ``H1_HOLD_TIME_SENSITIVITY_SEC`` (3m, 15m, 1h, 1d).

Nothing here reads the database or recomputes holds; it consumes the frame
already joined by ``data.py``.
"""
from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from src.scripts.config import H1_HOLD_TIME_SENSITIVITY_SEC, RULE_THRESHOLDS
from src.scripts.hypothesis_testing.shared import write_ht_csv

ARMS_2: tuple[str, ...] = ("illicit", "licit")
_EPS = 1e-12


def math_nan() -> float:
    """Return a float NaN (kept local so the module has no ``math`` import)."""
    return float("nan")


def _prep(frame: pd.DataFrame) -> pd.DataFrame:
    """Restrict to illicit/licit and normalise weight, stratum, and ratio gate."""
    df = frame.copy()
    if "sampling_weight" in df.columns:
        w = pd.to_numeric(df["sampling_weight"], errors="coerce").to_numpy(dtype=float)
    else:
        w = np.ones(len(df), dtype=float)
    w = np.where(np.isfinite(w) & (w > 0.0), w, 1.0)
    df["_w"] = w
    if "stratum_key" in df.columns:
        df["_stratum"] = df["stratum_key"].fillna("all").astype(str)
    else:
        df["_stratum"] = "all"
    if "ratio_ok" in df.columns:
        df["_ratio_ok"] = df["ratio_ok"].fillna(False).astype(bool)
    elif "ratio" in df.columns:
        gate = float(RULE_THRESHOLDS["h1_min_out_in_ratio"])
        ratio = pd.to_numeric(df["ratio"], errors="coerce").to_numpy(dtype=float)
        df["_ratio_ok"] = np.isfinite(ratio) & (ratio >= gate)
    else:
        df["_ratio_ok"] = False
    return df[df["wallet_class"].isin(ARMS_2)].copy()


def _wmean(values: np.ndarray, weights: np.ndarray) -> float:
    v = np.asarray(values, dtype=float)
    w = np.asarray(weights, dtype=float)
    mask = np.isfinite(v) & np.isfinite(w) & (w > 0.0)
    if not mask.any():
        return float("nan")
    return float(np.sum(v[mask] * w[mask]) / np.sum(w[mask]))


def _wpass(pass_flag: np.ndarray, denom: np.ndarray, weights: np.ndarray) -> float:
    p = np.asarray(pass_flag, dtype=float)
    d = np.asarray(denom, dtype=bool)
    w = np.asarray(weights, dtype=float)
    mask = d & np.isfinite(w) & (w > 0.0)
    if not mask.any():
        return float("nan")
    return float(np.sum(p[mask] * w[mask]) / np.sum(w[mask]))


def _boot_stats(boot: np.ndarray, observed: float, n_boot: int) -> dict[str, float]:
    if boot.size == 0 or not np.isfinite(observed):
        return {"ci_low": math_nan(), "ci_high": math_nan(), "p_boot": math_nan()}
    low, high = np.percentile(boot, [2.5, 97.5])
    centered = boot - np.mean(boot)
    p = float((np.sum(np.abs(centered) >= abs(observed)) + 1.0) / (n_boot + 1.0))
    return {"ci_low": float(low), "ci_high": float(high), "p_boot": p}


def _group_index(df: pd.DataFrame) -> dict[str, dict[str, np.ndarray]]:
    """Per (arm, stratum) positional index arrays into ``df``."""
    out: dict[str, dict[str, np.ndarray]] = {}
    for arm in ARMS_2:
        out[arm] = {}
    for (arm, stratum), idx in df.groupby(["wallet_class", "_stratum"], sort=False).indices.items():
        out[str(arm)][str(stratum)] = np.asarray(idx, dtype=int)
    return out


def weighted_contrast(
    frame: pd.DataFrame,
    *,
    n_boot: int = 1_000,
    seed: int = 42,
) -> list[dict[str, Any]]:
    """Post-stratified weighted mean and pass-rate contrasts with bootstrap CI/p."""
    df = _prep(frame)
    if df.empty:
        return []
    log_hold = pd.to_numeric(df["log_hold"], errors="coerce").to_numpy(dtype=float)
    min_hold = pd.to_numeric(df["min_hold"], errors="coerce").to_numpy(dtype=float)
    avg_defined = np.isfinite(log_hold)
    min_defined = np.isfinite(min_hold)
    pass_avg = pd.to_numeric(df["s1_pass_avg"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
    pass_min = pd.to_numeric(df["s1_pass_min"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
    w = df["_w"].to_numpy(dtype=float)
    arm = df["wallet_class"].to_numpy()

    def observed() -> dict[str, float]:
        res: dict[str, float] = {}
        for a in ARMS_2:
            m = arm == a
            res[f"mean_{a}"] = _wmean(log_hold[m], w[m])
            res[f"avg_{a}"] = _wpass(pass_avg[m], avg_defined[m], w[m])
            res[f"min_{a}"] = _wpass(pass_min[m], min_defined[m], w[m])
            res[f"nmean_{a}"] = float(np.sum((m & avg_defined) & np.isfinite(w) & (w > 0)))
            res[f"npass_{a}"] = float(np.sum((m & min_defined) & np.isfinite(w) & (w > 0)))
        return res

    obs = observed()
    mean_diff = obs["mean_illicit"] - obs["mean_licit"]
    avg_rd = obs["avg_illicit"] - obs["avg_licit"]
    min_rd = obs["min_illicit"] - obs["min_licit"]

    groups = _group_index(df)
    rng = np.random.default_rng(seed)
    boot_mean = np.empty(n_boot, dtype=float)
    boot_avg = np.empty(n_boot, dtype=float)
    boot_min = np.empty(n_boot, dtype=float)
    for b in range(n_boot):
        per_arm_mean: dict[str, float] = {}
        per_arm_avg: dict[str, float] = {}
        per_arm_min: dict[str, float] = {}
        for a in ARMS_2:
            num_m = den_m = num_avg = den_avg = 0.0
            num_min = den_min = 0.0
            for idx in groups[a].values():
                n = idx.size
                draw = idx[rng.integers(0, n, size=n)]
                wd = w[draw]
                md = avg_defined[draw]
                num_m += float(np.nansum(log_hold[draw] * wd * md))
                den_m += float(np.nansum(wd[md]))
                num_avg += float(np.nansum(pass_avg[draw] * wd * md))
                den_avg += float(np.nansum(wd[md]))
                mind = min_defined[draw]
                num_min += float(np.nansum(pass_min[draw] * wd * mind))
                den_min += float(np.nansum(wd[mind]))
            per_arm_mean[a] = num_m / den_m if den_m > 0 else math_nan()
            per_arm_avg[a] = num_avg / den_avg if den_avg > 0 else math_nan()
            per_arm_min[a] = num_min / den_min if den_min > 0 else math_nan()
        boot_mean[b] = per_arm_mean["illicit"] - per_arm_mean["licit"]
        boot_avg[b] = per_arm_avg["illicit"] - per_arm_avg["licit"]
        boot_min[b] = per_arm_min["illicit"] - per_arm_min["licit"]

    mean_stats = _boot_stats(boot_mean, mean_diff, n_boot)
    avg_stats = _boot_stats(boot_avg, avg_rd, n_boot)
    min_stats = _boot_stats(boot_min, min_rd, n_boot)

    base = {
        "estimand": "population-weighted (post-stratified licit; illicit census)",
        "rule": "s1",
        "n_illicit_mean": int(obs["nmean_illicit"]),
        "n_licit_mean": int(obs["nmean_licit"]),
        "weight_sum_illicit": float(np.sum(w[arm == "illicit"])),
        "weight_sum_licit": float(np.sum(w[arm == "licit"])),
        "n_boot": int(n_boot),
    }
    return [
        {
            **base,
            "metric": "weighted_mean_log_hold_diff",
            "min_pass_source": "n/a",
            "arm_a": "illicit",
            "arm_b": "licit",
            "effect": mean_diff,
            "effect_ratio": float(np.exp(mean_diff)) if np.isfinite(mean_diff) else math_nan(),
            "mean_illicit": obs["mean_illicit"],
            "mean_licit": obs["mean_licit"],
            **mean_stats,
        },
        {
            **base,
            "metric": "weighted_s1_pass_avg_risk_diff",
            "min_pass_source": "n/a",
            "arm_a": "illicit",
            "arm_b": "licit",
            "effect": avg_rd,
            "rate_illicit": obs["avg_illicit"],
            "rate_licit": obs["avg_licit"],
            **avg_stats,
        },
        {
            **base,
            "metric": "weighted_s1_pass_min_proxy_risk_diff",
            "min_pass_source": "wallet_features.h1_pass_15m (shipped MIN proxy)",
            "arm_a": "illicit",
            "arm_b": "licit",
            "effect": min_rd,
            "rate_illicit": obs["min_illicit"],
            "rate_licit": obs["min_licit"],
            **min_stats,
        },
    ]


def _mh_pooled(
    a: np.ndarray, n1: np.ndarray, c: np.ndarray, n2: np.ndarray
) -> tuple[float, float, float, float]:
    """Mantel-Haenszel pooled RD and OR (with RBG 95% CI) over strata."""
    a = a.astype(float)
    c = c.astype(float)
    n1 = n1.astype(float)
    n2 = n2.astype(float)
    b = n1 - a
    d = n2 - c
    n = n1 + n2
    valid = (n > 0) & (n1 > 0) & (n2 > 0)
    if not valid.any():
        return (math_nan(), math_nan(), math_nan(), math_nan())
    a, b, c, d, n1, n2, n = a[valid], b[valid], c[valid], d[valid], n1[valid], n2[valid], n[valid]
    w_rd = (n1 * n2) / n
    rd_h = (a / n1) - (c / n2)
    rd = float(np.sum(w_rd * rd_h) / np.sum(w_rd))

    aa, bb, cc, dd = a + 0.5, b + 0.5, c + 0.5, d + 0.5
    r = aa * dd / n
    s = bb * cc / n
    p = (aa + dd) / n
    q = (bb + cc) / n
    r_sum, s_sum = float(np.sum(r)), float(np.sum(s))
    if r_sum <= _EPS or s_sum <= _EPS:
        return (rd, math_nan(), math_nan(), math_nan())
    or_mh = r_sum / s_sum
    var = (
        float(np.sum(p * r)) / (2.0 * r_sum**2)
        + float(np.sum(p * s + q * r)) / (2.0 * r_sum * s_sum)
        + float(np.sum(q * s)) / (2.0 * s_sum**2)
    )
    se = float(np.sqrt(max(var, 0.0)))
    return (rd, or_mh, float(np.exp(np.log(or_mh) - 1.96 * se)), float(np.exp(np.log(or_mh) + 1.96 * se)))


def stratified_contrast(frame: pd.DataFrame) -> list[dict[str, Any]]:
    """Illicit vs licit pass rates and hold diff inside each activity band + MH pooled."""
    df = _prep(frame)
    if df.empty:
        return []
    band_col = "activity_band" if "activity_band" in df.columns else "_stratum"
    df = df[df[band_col].notna()]
    rows: list[dict[str, Any]] = []
    bands = sorted(str(b) for b in df[band_col].unique())
    a_list: list[float] = []
    n1_list: list[float] = []
    c_list: list[float] = []
    n2_list: list[float] = []
    for band in bands:
        sub = df[df[band_col].astype(str) == band]
        il = sub[sub["wallet_class"] == "illicit"]
        li = sub[sub["wallet_class"] == "licit"]
        if il.empty or li.empty:
            continue
        il_avg = il["matched"].to_numpy(dtype=bool) if "matched" in il else np.isfinite(il["log_hold"])
        li_avg = li["matched"].to_numpy(dtype=bool) if "matched" in li else np.isfinite(li["log_hold"])
        n1 = int(np.sum(il_avg))
        n2 = int(np.sum(li_avg))
        a = int(np.sum(il["s1_pass_avg"].to_numpy(dtype=float)[il_avg] >= 1.0))
        c = int(np.sum(li["s1_pass_avg"].to_numpy(dtype=float)[li_avg] >= 1.0))
        rate_il = a / n1 if n1 else math_nan()
        rate_li = c / n2 if n2 else math_nan()
        log_il = pd.to_numeric(il["log_hold"], errors="coerce").to_numpy(dtype=float)
        log_li = pd.to_numeric(li["log_hold"], errors="coerce").to_numpy(dtype=float)
        mean_diff = float(np.nanmean(log_il) - np.nanmean(log_li))
        min_il = il["s1_pass_min"].to_numpy(dtype=float)
        min_li = li["s1_pass_min"].to_numpy(dtype=float)
        rows.append(
            {
                "rule": "s1",
                "metric": "stratified_avg_pass",
                "activity_band": band,
                "n_illicit": n1,
                "n_licit": n2,
                "rate_illicit": rate_il,
                "rate_licit": rate_li,
                "risk_diff_illicit_minus_licit": rate_il - rate_li,
                "mean_log_hold_diff": mean_diff,
                "min_pass_rate_illicit": float(np.nanmean(min_il)) if min_il.size else math_nan(),
                "min_pass_rate_licit": float(np.nanmean(min_li)) if min_li.size else math_nan(),
            }
        )
        a_list.append(a)
        n1_list.append(n1)
        c_list.append(c)
        n2_list.append(n2)

    if rows:
        rd_mh, or_mh, or_low, or_high = _mh_pooled(
            np.array(a_list), np.array(n1_list), np.array(c_list), np.array(n2_list)
        )
        rows.append(
            {
                "rule": "s1",
                "metric": "stratified_avg_pass_mh_pooled",
                "activity_band": "MH_pooled",
                "n_illicit": int(np.sum(n1_list)),
                "n_licit": int(np.sum(n2_list)),
                "risk_diff_illicit_minus_licit": rd_mh,
                "mh_odds_ratio": or_mh,
                "mh_or_ci_low": or_low,
                "mh_or_ci_high": or_high,
            }
        )
    return rows


def threshold_sensitivity(
    frame: pd.DataFrame,
    *,
    thresholds: Sequence[float] = H1_HOLD_TIME_SENSITIVITY_SEC,
) -> list[dict[str, Any]]:
    """Average and MIN pass rates per arm across hold thresholds (weighted + unweighted)."""
    df = _prep(frame)
    if df.empty:
        return []
    avg = pd.to_numeric(df["avg_hold"], errors="coerce").to_numpy(dtype=float)
    min_hold = pd.to_numeric(df["min_hold"], errors="coerce").to_numpy(dtype=float)
    ratio_ok = df["_ratio_ok"].to_numpy(dtype=bool)
    w = df["_w"].to_numpy(dtype=float)
    arm = df["wallet_class"].to_numpy()
    rows: list[dict[str, Any]] = []
    for t in thresholds:
        avg_pass = np.isfinite(avg) & (avg <= float(t)) & ratio_ok
        min_pass = np.isfinite(min_hold) & (min_hold <= float(t)) & ratio_ok
        for a in ARMS_2:
            m = arm == a
            mask_avg = m & np.isfinite(avg)
            mask_min = m & np.isfinite(min_hold)
            rows.append(
                {
                    "rule": "s1",
                    "metric": "threshold_sensitivity",
                    "min_pass_source": "artifact min_hold_time_prop",
                    "threshold_sec": float(t),
                    "arm": a,
                    "n_avg": int(np.sum(mask_avg)),
                    "n_min": int(np.sum(mask_min)),
                    "avg_pass_unweighted": float(np.mean(avg_pass[mask_avg])) if mask_avg.any() else math_nan(),
                    "avg_pass_weighted": _wpass(avg_pass[m], mask_avg[m], w[m]),
                    "min_pass_unweighted": float(np.mean(min_pass[mask_min])) if mask_min.any() else math_nan(),
                    "min_pass_weighted": _wpass(min_pass[m], mask_min[m], w[m]),
                }
            )
    return rows


def run_h1_robustness(
    frame: pd.DataFrame,
    out_dir: Path,
    *,
    n_boot: int = 1_000,
    seed: int = 42,
    thresholds: Sequence[float] = H1_HOLD_TIME_SENSITIVITY_SEC,
) -> dict[str, Any]:
    """Compute the three sensitivities, write CSVs, and return a compact summary."""
    weighted = weighted_contrast(frame, n_boot=n_boot, seed=seed)
    stratified = stratified_contrast(frame)
    thresholds_rows = threshold_sensitivity(frame, thresholds=thresholds)
    paths = {
        "weighted_contrast": write_ht_csv(out_dir, "weighted_contrast", pd.DataFrame(weighted)),
        "stratified_contrast": write_ht_csv(out_dir, "stratified_contrast", pd.DataFrame(stratified)),
        "threshold_sensitivity": write_ht_csv(out_dir, "threshold_sensitivity", pd.DataFrame(thresholds_rows)),
    }

    band_rows = [r for r in stratified if r.get("metric") == "stratified_avg_pass"]
    negative = sum(1 for r in band_rows if r["risk_diff_illicit_minus_licit"] < 0)
    positive = sum(1 for r in band_rows if r["risk_diff_illicit_minus_licit"] > 0)
    summary: dict[str, Any] = {
        "weighted": weighted,
        "stratified": stratified,
        "threshold_sensitivity": thresholds_rows,
        "paths": paths,
        "n_bands": len(band_rows),
        "bands_negative": negative,
        "bands_positive": positive,
    }
    if weighted:
        mean_row = weighted[0]
        summary["weighted_mean_log_diff"] = mean_row["effect"]
        summary["weighted_mean_ratio"] = mean_row.get("effect_ratio")
        summary["weighted_avg_rd"] = weighted[1]["effect"]
        summary["weighted_min_rd"] = weighted[2]["effect"]
    return summary
