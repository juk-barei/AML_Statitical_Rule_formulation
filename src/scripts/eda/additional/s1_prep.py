"""Descriptive S1 preparation metrics for H1 (variants, frames, conjunction, design preview).

These are descriptive counts/tables/distributions that close the H1 design gaps
before hypothesis testing. Nothing here runs a significance test except the
2×2 independence check, which is a descriptive conjunction diagnostic.

All functions take the cached wallet-level hold-time frame (from
``hold_time_compute.load_latest_hold_time_frame``) and join it to
``wallet_features`` only for the bounded eligible set (both USDT directions > 0).
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy.stats import chi2, norm

from src.scripts.config import COHORT_ORDER, RULE_THRESHOLDS
from src.scripts.eda._shared.snapshot_io import (
    TransformedSnapshot,
    open_snapshot_duckdb,
    query_full_frame,
)

HOLD_VARIANTS: tuple[tuple[str, str, str], ...] = (
    ("prop", "mean", "avg_hold_time_prop"),
    ("prop", "median", "median_hold_time_prop"),
    ("prop", "min", "min_hold_time_prop"),
    ("fifo", "mean", "avg_hold_time_fifo"),
    ("fifo", "median", "median_hold_time_fifo"),
    ("fifo", "min", "min_hold_time_fifo"),
)

N_OUT_BINS: tuple[tuple[int, float, str], ...] = (
    (1, 1.0, "1"),
    (2, 2.0, "2"),
    (3, 4.0, "3-4"),
    (5, 9.0, "5-9"),
    (10, 49.0, "10-49"),
    (50, math.inf, "50+"),
)

_WALLET_FEATURE_COLS = (
    "wallet_address",
    "wallet_class",
    "in_out_vol_ratio_usdt",
    "h1_pass_15m",
    "primary_seed_address",
    "min_hop_level",
)


def _register_hold_frame(snapshot: TransformedSnapshot, hold_time_frame: pd.DataFrame):
    conn = open_snapshot_duckdb(snapshot)
    conn.register("hold_frame", hold_time_frame)
    return conn


# --------------------------------------------------------------------------- #
# Phase 14: variants, n_out distribution, unspent share
# --------------------------------------------------------------------------- #
def compute_s1_hold_time_variants(hold_time_frame: pd.DataFrame) -> pd.DataFrame:
    """Per-cohort summary for every hold-time variant (prop/fifo × mean/median/min)."""
    threshold_3m = float(RULE_THRESHOLDS["h1_precision_passthrough_sec"])
    threshold_15m = float(RULE_THRESHOLDS["h1_max_passthrough_sec"])
    rows: list[dict[str, object]] = []
    for cohort in COHORT_ORDER:
        cohort_frame = hold_time_frame[hold_time_frame["wallet_class"] == cohort]
        if cohort_frame.empty:
            continue
        for method, stat, column in HOLD_VARIANTS:
            if column not in cohort_frame.columns:
                continue
            values = cohort_frame[column].dropna().to_numpy(dtype=float)
            if values.size == 0:
                continue
            positive = values[values > 0.0]
            median_col = cohort_frame[f"median_hold_time_{method}"].to_numpy(dtype=float)
            min_col_name = f"min_hold_time_{method}"
            if min_col_name in cohort_frame.columns:
                min_col = cohort_frame[min_col_name].to_numpy(dtype=float)
                finite = np.isfinite(median_col) & np.isfinite(min_col)
                min_zero = float(np.mean(finite & (min_col <= 0.0))) if finite.any() else math.nan
                mask = finite & (min_col > 0.0)
                ratio = np.divide(median_col[mask], min_col[mask])
                median_over_min = float(np.median(ratio)) if ratio.size else math.nan
            else:
                min_zero = math.nan
                median_over_min = math.nan
            rows.append(
                {
                    "wallet_class": cohort,
                    "variant": f"{method}_{stat}",
                    "method": method,
                    "stat": stat,
                    "n_matched": int(values.size),
                    "n_positive": int(positive.size),
                    "n_zero": int((values == 0.0).sum()),
                    "mean": float(np.mean(values)),
                    "p25": float(np.quantile(values, 0.25)),
                    "p50": float(np.quantile(values, 0.50)),
                    "p75": float(np.quantile(values, 0.75)),
                    "p95": float(np.quantile(values, 0.95)),
                    "iqr": float(np.quantile(values, 0.75) - np.quantile(values, 0.25)),
                    "share_le_3m": float(np.mean(values <= threshold_3m)),
                    "share_le_15m": float(np.mean(values <= threshold_15m)),
                    "share_min_zero": min_zero,
                    "median_over_min_median": median_over_min,
                }
            )
    frame = pd.DataFrame(rows)
    if frame.empty:
        return frame
    rank = {name: idx for idx, name in enumerate(COHORT_ORDER)}
    variant_rank = {f"{m}_{s}": idx for idx, (m, s, _) in enumerate(HOLD_VARIANTS)}
    frame["_c"] = frame["wallet_class"].map(rank)
    frame["_v"] = frame["variant"].map(variant_rank)
    return frame.sort_values(["_c", "_v"]).drop(columns=["_c", "_v"]).reset_index(drop=True)


def compute_s1_n_out_distribution(hold_time_frame: pd.DataFrame) -> pd.DataFrame:
    """Per-cohort share of wallets by number of outgoing USDT transfers."""
    rows: list[dict[str, object]] = []
    for cohort in COHORT_ORDER:
        cohort_frame = hold_time_frame[hold_time_frame["wallet_class"] == cohort]
        if cohort_frame.empty:
            continue
        n_out = cohort_frame["n_out"].to_numpy(dtype=float)
        total = int(n_out.size)
        for low, high, label in N_OUT_BINS:
            if math.isinf(high):
                mask = n_out >= low
            else:
                mask = (n_out >= low) & (n_out <= high)
            count = int(mask.sum())
            rows.append(
                {
                    "wallet_class": cohort,
                    "n_out_bin": label,
                    "n_wallets": count,
                    "share": count / total if total else 0.0,
                }
            )
    frame = pd.DataFrame(rows)
    rank = {name: idx for idx, name in enumerate(COHORT_ORDER)}
    bin_rank = {label: idx for idx, (_, _, label) in enumerate(N_OUT_BINS)}
    if not frame.empty:
        frame["_c"] = frame["wallet_class"].map(rank)
        frame["_b"] = frame["n_out_bin"].map(bin_rank)
        frame = frame.sort_values(["_c", "_b"]).drop(columns=["_c", "_b"]).reset_index(drop=True)
    return frame


def compute_s1_unspent(hold_time_frame: pd.DataFrame) -> pd.DataFrame:
    """Per-cohort unspent-inflow share (censoring proxy) for eligible wallets."""
    rows: list[dict[str, object]] = []
    for cohort in COHORT_ORDER:
        cohort_frame = hold_time_frame[hold_time_frame["wallet_class"] == cohort]
        if cohort_frame.empty:
            continue
        values = cohort_frame["pct_vol_unspent_at_cutoff"].dropna().to_numpy(dtype=float)
        if values.size == 0:
            continue
        rows.append(
            {
                "wallet_class": cohort,
                "n_wallets": int(values.size),
                "mean_unspent": float(np.mean(values)),
                "median_unspent": float(np.median(values)),
                "share_gt_50": float(np.mean(values > 0.5)),
                "share_gt_90": float(np.mean(values > 0.9)),
            }
        )
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# Phase 15: three frames + 2x2 conjunction
# --------------------------------------------------------------------------- #
def compute_s1_frames_and_conjunction(
    snapshot: TransformedSnapshot,
    hold_time_frame: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    """Three analytic frames and the {hold≤15m}×{ratio≥0.95} conjunction per cohort."""
    threshold_15m = float(RULE_THRESHOLDS["h1_max_passthrough_sec"])
    ratio_gate = float(RULE_THRESHOLDS["h1_min_out_in_ratio"])
    conn = _register_hold_frame(snapshot, hold_time_frame)
    try:
        sql = f"""
        WITH j AS (
            SELECT h.wallet_class,
                   h.avg_hold_time_prop AS avg,
                   w.in_out_vol_ratio_usdt AS ratio,
                   w.h1_pass_15m AS minp
            FROM hold_frame h
            JOIN wallet_features w ON h.wallet_address = w.wallet_address
            WHERE w.usdt_in_volume > 0 AND w.usdt_out_volume > 0
        ), f AS (
            SELECT wallet_class,
                COUNT(*) AS n_eligible,
                COUNT(*) FILTER (WHERE avg = avg) AS n_matched,
                COUNT(*) FILTER (WHERE avg = avg AND avg > 0) AS n_positive,
                COUNT(*) FILTER (WHERE avg = avg AND avg > 0 AND ratio >= {ratio_gate}) AS continuous_frame,
                COUNT(*) FILTER (WHERE avg = avg AND avg <= {threshold_15m}) AS hold_pass_avg,
                COUNT(*) FILTER (WHERE ratio >= {ratio_gate}) AS ratio_pass,
                COUNT(*) FILTER (WHERE avg = avg AND avg <= {threshold_15m} AND ratio >= {ratio_gate}) AS s1_pass_avg,
                COUNT(*) FILTER (WHERE minp = 1.0 AND ratio >= {ratio_gate}) AS s1_pass_min
            FROM j GROUP BY wallet_class
        ), c AS (
            SELECT wallet_class,
                COUNT(*) AS n_valid,
                COUNT(*) FILTER (WHERE avg = avg AND avg <= {threshold_15m} AND ratio >= {ratio_gate}) AS both,
                COUNT(*) FILTER (WHERE avg = avg AND avg <= {threshold_15m} AND NOT (ratio >= {ratio_gate})) AS hold_only,
                COUNT(*) FILTER (WHERE NOT (avg = avg AND avg <= {threshold_15m}) AND ratio >= {ratio_gate}) AS ratio_only,
                COUNT(*) FILTER (WHERE NOT (avg = avg AND avg <= {threshold_15m}) AND NOT (ratio >= {ratio_gate})) AS neither,
                COUNT(*) FILTER (WHERE avg = avg AND avg <= {threshold_15m}) / NULLIF(COUNT(*), 0) AS p_hold,
                COUNT(*) FILTER (WHERE ratio >= {ratio_gate}) / NULLIF(COUNT(*), 0) AS p_ratio
            FROM j WHERE avg = avg AND ratio IS NOT NULL
            GROUP BY wallet_class
        )
        SELECT f.*, c.n_valid, c.both, c.hold_only, c.ratio_only, c.neither, c.p_hold, c.p_ratio
        FROM f JOIN c USING (wallet_class)
        """
        raw = conn.execute(sql).fetchdf()
    finally:
        conn.close()

    if raw.empty:
        return {"frames": pd.DataFrame(), "conjunction": pd.DataFrame()}

    rank = {name: idx for idx, name in enumerate(COHORT_ORDER)}
    raw["_rank"] = raw["wallet_class"].map(rank)
    raw = raw.sort_values("_rank").drop(columns=["_rank"]).reset_index(drop=True)

    frames = raw[[
        "wallet_class", "n_eligible", "n_matched", "n_positive",
        "continuous_frame", "hold_pass_avg", "ratio_pass", "s1_pass_avg", "s1_pass_min",
    ]].copy()

    conjunction = raw[[
        "wallet_class", "n_valid", "both", "hold_only", "ratio_only", "neither", "p_hold", "p_ratio",
    ]].copy()
    n = conjunction["n_valid"].to_numpy(dtype=float)
    both = conjunction["both"].to_numpy(dtype=float)
    hold_only = conjunction["hold_only"].to_numpy(dtype=float)
    ratio_only = conjunction["ratio_only"].to_numpy(dtype=float)
    neither = conjunction["neither"].to_numpy(dtype=float)
    p_hold = conjunction["p_hold"].to_numpy(dtype=float)
    p_ratio = conjunction["p_ratio"].to_numpy(dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        observed = np.divide(both, n, out=np.full_like(both, np.nan), where=n > 0)
        expected = p_hold * p_ratio
        lift = np.divide(observed, expected, out=np.full_like(both, np.nan), where=expected > 0)
        denom = (
            (both + hold_only) * (ratio_only + neither)
            * (both + ratio_only) * (hold_only + neither)
        )
        chi2_stat = np.divide(
            n * (both * neither - hold_only * ratio_only) ** 2,
            denom,
            out=np.full_like(n, np.nan),
            where=denom > 0,
        )
    conjunction["observed_joint"] = observed
    conjunction["expected_joint"] = expected
    conjunction["lift"] = lift
    conjunction["chi2"] = chi2_stat
    conjunction["chi2_p"] = chi2.sf(chi2_stat, df=1)
    return {"frames": frames, "conjunction": conjunction}


def _oneway_icc(cluster_n: np.ndarray, cluster_mean: np.ndarray, cluster_var: np.ndarray) -> float:
    """Unbalanced one-way random-effects ICC from per-cluster summaries."""
    n = cluster_n.astype(float)
    k = int(n.size)
    total = float(n.sum())
    if k < 2 or total <= k:
        return math.nan
    grand = float(np.sum(n * cluster_mean) / total)
    ss_between = float(np.sum(n * (cluster_mean - grand) ** 2))
    ss_within = float(np.sum((n - 1.0) * np.nan_to_num(cluster_var, nan=0.0)))
    ms_between = ss_between / (k - 1)
    ms_within = ss_within / (total - k)
    n0 = (total - float(np.sum(n**2)) / total) / (k - 1)
    denom = ms_between + (n0 - 1.0) * ms_within
    if denom <= 0 or ms_within <= 0:
        return math.nan
    return (ms_between - ms_within) / denom


def compute_s1_cluster_profile(
    snapshot: TransformedSnapshot,
    hold_time_frame: pd.DataFrame,
) -> dict[str, object]:
    """Seed-cluster size profile and log-hold ICC for the suspicious arm."""
    conn = _register_hold_frame(snapshot, hold_time_frame)
    try:
        sql = """
        WITH j AS (
            SELECT h.avg_hold_time_prop AS avg, w.primary_seed_address AS seed
            FROM hold_frame h
            JOIN wallet_features w ON h.wallet_address = w.wallet_address
            WHERE h.wallet_class = 'suspicious'
              AND w.primary_seed_address IS NOT NULL
              AND h.avg_hold_time_prop = h.avg_hold_time_prop
              AND h.avg_hold_time_prop > 0
        )
        SELECT seed, COUNT(*)::BIGINT AS n,
               AVG(ln(1.0 + avg))::DOUBLE AS mean_log,
               VAR_SAMP(ln(1.0 + avg))::DOUBLE AS var_log
        FROM j
        GROUP BY seed
        """
        clusters = conn.execute(sql).fetchdf()
    finally:
        conn.close()

    if clusters.empty:
        return {"cluster_sizes": pd.DataFrame(), "icc": math.nan, "summary": pd.DataFrame()}

    sizes = clusters["n"].to_numpy(dtype=float)
    means = clusters["mean_log"].to_numpy(dtype=float)
    variances = clusters["var_log"].to_numpy(dtype=float)
    icc = _oneway_icc(sizes, means, variances)
    summary = pd.DataFrame(
        [
            {
                "n_seeds": int(len(sizes)),
                "n_wallets": int(sizes.sum()),
                "cluster_size_p50": float(np.median(sizes)),
                "cluster_size_p95": float(np.quantile(sizes, 0.95)),
                "cluster_size_max": int(sizes.max()),
                "singleton_share": float(np.mean(sizes == 1.0)),
                "icc_log_hold": icc,
            }
        ]
    )
    return {"cluster_sizes": pd.DataFrame({"cluster_size": sizes}), "icc": icc, "summary": summary}


def _mde_d(n_a: int, n_b: int, *, alpha: float = 0.05, power: float = 0.8) -> float:
    z_alpha = norm.ppf(1.0 - alpha / 2.0)
    z_beta = norm.ppf(power)
    if n_a <= 0 or n_b <= 0:
        return math.nan
    return (z_alpha + z_beta) * math.sqrt(1.0 / n_a + 1.0 / n_b)


def _mde_rd(p_a: float, p_b: float, n_a: int, n_b: int, *, alpha: float = 0.05, power: float = 0.8) -> float:
    z_alpha = norm.ppf(1.0 - alpha / 2.0)
    z_beta = norm.ppf(power)
    if n_a <= 0 or n_b <= 0 or not math.isfinite(p_a) or not math.isfinite(p_b):
        return math.nan
    var = p_a * (1.0 - p_a) / n_a + p_b * (1.0 - p_b) / n_b
    if var <= 0:
        return math.nan
    return (z_alpha + z_beta) * math.sqrt(var)


def compute_s1_mde(
    hold_time_frame: pd.DataFrame,
    conjunction: pd.DataFrame,
) -> pd.DataFrame:
    """Minimum detectable effect (Cohen's d and risk difference) at actual n, illicit vs licit."""
    threshold_15m = float(RULE_THRESHOLDS["h1_max_passthrough_sec"])

    def positive_n(cohort: str) -> int:
        values = hold_time_frame.loc[hold_time_frame["wallet_class"] == cohort, "avg_hold_time_prop"].dropna()
        return int((values > 0.0).sum())

    n_i = positive_n("illicit")
    n_l = positive_n("licit")
    conj = conjunction.set_index("wallet_class") if not conjunction.empty else pd.DataFrame()
    p_i = float(conj.loc["illicit", "observed_joint"]) if "illicit" in conj.index else math.nan
    p_l = float(conj.loc["licit", "observed_joint"]) if "licit" in conj.index else math.nan
    return pd.DataFrame(
        [
            {
                "contrast": "illicit_vs_licit",
                "n_illicit_positive": n_i,
                "n_licit_positive": n_l,
                "mde_cohens_d": _mde_d(n_i, n_l),
                "mde_risk_difference": _mde_rd(p_i, p_l, n_i, n_l),
                "base_joint_illicit": p_i,
                "base_joint_licit": p_l,
                "threshold_15m": threshold_15m,
            }
        ]
    )


def compute_s1_last_active(
    snapshot: TransformedSnapshot,
    hold_time_frame: pd.DataFrame,
) -> pd.DataFrame:
    """Days since each eligible wallet's last valid transaction, by cohort."""
    conn = _register_hold_frame(snapshot, hold_time_frame)
    try:
        sql = """
        WITH ev AS (
            SELECT from_address AS wallet, block_timestamp
            FROM clean_transactions WHERE is_valid_for_features
            UNION ALL
            SELECT to_address AS wallet, block_timestamp
            FROM clean_transactions WHERE is_valid_for_features
        ),
        last_active AS (
            SELECT wallet, MAX(block_timestamp) AS last_ts FROM ev GROUP BY wallet
        ),
        cutoff AS (SELECT MAX(last_ts) AS c FROM last_active),
        joined AS (
            SELECT h.wallet_class,
                   epoch(cutoff.c - last_active.last_ts) / 86400.0 AS days
            FROM hold_frame h
            JOIN last_active ON h.wallet_address = last_active.wallet
            CROSS JOIN cutoff
        )
        SELECT wallet_class,
               COUNT(*)::BIGINT AS n_wallets,
               QUANTILE_CONT(days, 0.50)::DOUBLE AS median_days_since_last,
               QUANTILE_CONT(days, 0.25)::DOUBLE AS p25_days_since_last,
               QUANTILE_CONT(days, 0.75)::DOUBLE AS p75_days_since_last,
               AVG(CASE WHEN days <= 7.0 THEN 1.0 ELSE 0.0 END)::DOUBLE AS share_within_7d,
               AVG(CASE WHEN days <= 30.0 THEN 1.0 ELSE 0.0 END)::DOUBLE AS share_within_30d
        FROM joined
        GROUP BY wallet_class
        """
        result = conn.execute(sql).fetchdf()
    finally:
        conn.close()
    if result.empty:
        return result
    rank = {name: idx for idx, name in enumerate(COHORT_ORDER)}
    result["_rank"] = result["wallet_class"].map(rank)
    return result.sort_values("_rank").drop(columns=["_rank"]).reset_index(drop=True)
