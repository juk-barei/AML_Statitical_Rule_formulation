"""Step 4 assumption diagnostics: seed-cluster dependence, normality (Q-Q/Shapiro/AD), and Levene."""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.figure import Figure
from scipy import stats

from src.scripts.config import COHORT_ORDER
from src.scripts.eda._shared.snapshot_io import TransformedSnapshot, query_full_frame
from src.scripts.eda._shared.style import (
    COHORT_COLORS,
    INK_PRIMARY,
    STATUS_COLORS,
    apply_theme,
    format_compact,
    save_figure_and_table,
    stamp_figure,
)


def audit_seed_cluster_dependence(
    snapshot: TransformedSnapshot,
    response_col: str,
    *,
    elig_sql: str | None = None,
) -> dict[str, Any]:
    """Compute exact full-frame seed-cluster fan-out and one-way random-effects ICC on suspicious."""
    snapshot.validate_columns(
        "wallet_features",
        ["wallet_class", "primary_seed_address", "seed_count", response_col],
    )
    where_extra = f"AND ({elig_sql})" if elig_sql else ""
    sql = f"""
        WITH elig AS (
            SELECT
                primary_seed_address,
                seed_count,
                {response_col}::DOUBLE AS y
            FROM wallet_features
            WHERE wallet_class = 'suspicious'
              AND primary_seed_address IS NOT NULL
              AND {response_col} IS NOT NULL
              {where_extra}
        ),
        cluster_stats AS (
            SELECT
                primary_seed_address,
                COUNT(*)::BIGINT AS cluster_n,
                AVG(y)::DOUBLE AS cluster_mean,
                SUM(y)::DOUBLE AS cluster_sum,
                SUM(y * y)::DOUBLE AS cluster_sum_sq
            FROM elig
            GROUP BY primary_seed_address
        ),
        overall AS (
            SELECT
                COUNT(*)::BIGINT AS n_total,
                COUNT(DISTINCT primary_seed_address)::BIGINT AS n_clusters,
                AVG(y)::DOUBLE AS grand_mean,
                COUNT(*) FILTER (WHERE seed_count > 1)::BIGINT AS n_multi_seed
            FROM elig
        )
        SELECT
            o.n_total,
            o.n_clusters,
            o.n_multi_seed,
            o.grand_mean,
            QUANTILE_CONT(c.cluster_n, 0.50)::DOUBLE AS cluster_n_p50,
            QUANTILE_CONT(c.cluster_n, 0.90)::DOUBLE AS cluster_n_p90,
            MAX(c.cluster_n)::BIGINT AS cluster_n_max,
            SUM(c.cluster_n * POWER(c.cluster_mean - o.grand_mean, 2))::DOUBLE AS ss_between,
            SUM(GREATEST(c.cluster_sum_sq - c.cluster_n * POWER(c.cluster_mean, 2), 0.0))::DOUBLE AS ss_within,
            SUM(POWER(c.cluster_n, 2))::DOUBLE AS sum_n_sq
        FROM cluster_stats c
        CROSS JOIN overall o
        GROUP BY o.n_total, o.n_clusters, o.n_multi_seed, o.grand_mean
    """
    frame = query_full_frame(snapshot, sql)
    if frame.empty:
        return {
            "response": response_col,
            "n_suspicious_eligible": 0,
            "n_seeds": 0,
            "multi_seed_share": 0.0,
            "cluster_n_p50": 0.0,
            "cluster_n_p90": 0.0,
            "cluster_n_max": 0,
            "icc_oneway": float("nan"),
            "design_effect_approx": float("nan"),
            "iid_valid": False,
        }
    row = frame.iloc[0]
    n_total = int(row["n_total"])
    k = int(row["n_clusters"])
    ss_b = float(row["ss_between"] or 0.0)
    ss_w = float(row["ss_within"] or 0.0)
    sum_n_sq = float(row["sum_n_sq"] or 0.0)

    if k > 1 and n_total > k:
        ms_b = ss_b / (k - 1)
        ms_w = ss_w / (n_total - k)
        n0 = (n_total - (sum_n_sq / n_total)) / (k - 1)
        denom = ms_b + (max(n0, 1.0) - 1.0) * ms_w
        icc = max(0.0, (ms_b - ms_w) / denom) if denom > 0 else 0.0
        mean_cluster = n_total / k
        deff = 1.0 + max(mean_cluster - 1.0, 0.0) * icc
    else:
        icc = 0.0
        deff = 1.0

    return {
        "response": response_col,
        "n_suspicious_eligible": n_total,
        "n_seeds": k,
        "multi_seed_share": int(row["n_multi_seed"]) / max(n_total, 1),
        "cluster_n_p50": float(row["cluster_n_p50"] or 0.0),
        "cluster_n_p90": float(row["cluster_n_p90"] or 0.0),
        "cluster_n_max": int(row["cluster_n_max"] or 0),
        "icc_oneway": float(icc),
        "design_effect_approx": float(deff),
        "iid_valid": False,
    }


def run_normality_and_variance_checks(
    groups_by_arm: Mapping[str, np.ndarray],
    *,
    response_name: str,
    seed: int = 42,
    shapiro_cap: int = 5_000,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Run per-arm normality (Shapiro-Wilk, Anderson-Darling) and Levene/Brown-Forsythe tests."""
    rng = np.random.default_rng(seed)
    norm_rows: list[dict[str, Any]] = []
    ordered_arms = [arm for arm in COHORT_ORDER if arm in groups_by_arm] + [
        arm for arm in groups_by_arm if arm not in COHORT_ORDER
    ]

    clean_arrays: dict[str, np.ndarray] = {}
    for arm in ordered_arms:
        arr = np.asarray(groups_by_arm[arm], dtype=float)
        arr = arr[np.isfinite(arr)]
        clean_arrays[arm] = arr
        n_obs = int(arr.size)
        if n_obs < 3 or np.std(arr) <= 1e-12:
            norm_rows.append(
                {
                    "response": response_name,
                    "wallet_class": arm,
                    "n_sample": n_obs,
                    "mean": float(np.mean(arr)) if n_obs else float("nan"),
                    "stddev": float(np.std(arr, ddof=1)) if n_obs > 1 else float("nan"),
                    "variance": float(np.var(arr, ddof=1)) if n_obs > 1 else float("nan"),
                    "skewness": float("nan"),
                    "excess_kurtosis": float("nan"),
                    "shapiro_n": n_obs,
                    "shapiro_w": float("nan"),
                    "shapiro_p": float("nan"),
                    "anderson_stat": float("nan"),
                    "normal_at_005": False,
                }
            )
            continue

        shapiro_sample = arr if n_obs <= shapiro_cap else rng.choice(arr, size=shapiro_cap, replace=False)
        sh_w, sh_p = stats.shapiro(shapiro_sample)
        ad_res = stats.anderson(shapiro_sample, dist="norm", method="interpolate")
        norm_rows.append(
            {
                "response": response_name,
                "wallet_class": arm,
                "n_sample": n_obs,
                "mean": float(np.mean(arr)),
                "stddev": float(np.std(arr, ddof=1)),
                "variance": float(np.var(arr, ddof=1)),
                "skewness": float(stats.skew(arr, bias=False)),
                "excess_kurtosis": float(stats.kurtosis(arr, fisher=True, bias=False)),
                "shapiro_n": int(shapiro_sample.size),
                "shapiro_w": float(sh_w),
                "shapiro_p": float(sh_p),
                "anderson_stat": float(ad_res.statistic),
                "normal_at_005": bool(sh_p >= 0.05),
            }
        )

    var_rows: list[dict[str, Any]] = []
    contrast_sets = (
        ("primary_2arm_illicit_vs_licit", ("illicit", "licit")),
        ("omnibus_3arm_illicit_suspicious_licit", ("illicit", "suspicious", "licit")),
    )
    for label, arms in contrast_sets:
        present = [clean_arrays[a] for a in arms if a in clean_arrays and clean_arrays[a].size >= 2]
        if len(present) < 2:
            continue
        bf_stat, bf_p = stats.levene(*present, center="median")
        lev_stat, lev_p = stats.levene(*present, center="mean")
        variances = [float(np.var(a, ddof=1)) for a in present]
        min_var = max(min(variances), 1e-12)
        var_rows.append(
            {
                "response": response_name,
                "contrast": label,
                "arms": ",".join(a for a in arms if a in clean_arrays and clean_arrays[a].size >= 2),
                "brown_forsythe_stat": float(bf_stat),
                "brown_forsythe_p": float(bf_p),
                "levene_mean_stat": float(lev_stat),
                "levene_mean_p": float(lev_p),
                "variance_ratio_max_min": float(max(variances) / min_var),
                "equal_var_at_005": bool(bf_p >= 0.05),
            }
        )

    return pd.DataFrame(norm_rows), pd.DataFrame(var_rows)


def plot_assumption_diagnostics(
    groups_by_arm: Mapping[str, np.ndarray],
    *,
    response_name: str,
    snapshot: TransformedSnapshot,
    normality_df: pd.DataFrame,
    variance_df: pd.DataFrame,
    out_path: Path | None = None,
    seed: int = 42,
    sampler_label: str = "capped",
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot Step 4 Q-Q residual check (illicit vs licit) and per-arm SD / Levene panel."""
    apply_theme()
    rng = np.random.default_rng(seed)
    fig, axes = plt.subplots(1, 2, figsize=(14.4, 5.4))
    axes_arr = np.atleast_1d(axes)

    # Panel A: Standardized Q-Q plot for primary independent arms (illicit & licit)
    ax0 = axes_arr[0]
    ax0.plot([-3.8, 3.8], [-3.8, 3.8], color=INK_PRIMARY, linestyle="--", linewidth=1.2, label="Normal reference")
    for arm in ("illicit", "licit"):
        arr = np.asarray(groups_by_arm.get(arm, []), dtype=float)
        arr = arr[np.isfinite(arr)]
        if arr.size < 5 or np.std(arr) <= 1e-12:
            continue
        sub = arr if arr.size <= 2_000 else rng.choice(arr, size=2_000, replace=False)
        z_vals = np.sort((sub - np.mean(sub)) / np.std(sub, ddof=1))
        theo_q = stats.norm.ppf((np.arange(1, z_vals.size + 1) - 0.5) / z_vals.size)
        ax0.scatter(theo_q, z_vals, s=10, alpha=0.45, color=COHORT_COLORS[arm], label=f"{arm} (n={format_compact(arr.size)})")
    ax0.set_xlim(-3.8, 3.8)
    ax0.set_xlabel("Theoretical Normal Quantiles")
    ax0.set_ylabel("Standardized Sample Quantiles")
    ax0.set_title(f"A. Normal Q–Q Check ({response_name})", loc="left")
    ax0.legend(loc="upper left", fontsize=8.3)

    # Panel B: Per-arm SD bars + Brown-Forsythe Levene annotation
    ax1 = axes_arr[1]
    x = np.arange(len(normality_df))
    colors = [COHORT_COLORS.get(str(c), STATUS_COLORS["neutral"]) for c in normality_df["wallet_class"]]
    bars = ax1.bar(x, normality_df["stddev"].fillna(0.0), color=colors, width=0.55, edgecolor="white", alpha=0.90)
    for bar, row in zip(bars, normality_df.itertuples(index=False), strict=True):
        if pd.notna(row.stddev):
            w_str = f"W={row.shapiro_w:.3f}" if pd.notna(row.shapiro_w) else "W=N/A"
            ax1.text(
                bar.get_x() + bar.get_width() / 2.0,
                row.stddev + max(float(normality_df["stddev"].max()) * 0.02, 0.02),
                f"SD={row.stddev:.3f}\n{w_str}",
                ha="center",
                va="bottom",
                fontsize=7.8,
                color=INK_PRIMARY,
            )
    ax1.set_xticks(x)
    ax1.set_xticklabels(normality_df["wallet_class"], fontsize=8.8, fontweight="bold")
    sd_series = pd.to_numeric(normality_df["stddev"], errors="coerce").dropna()
    max_sd = float(sd_series.max()) if not sd_series.empty else 0.0
    ax1.set_ylim(0, max(max_sd, 0.5) * 1.32)
    ax1.set_ylabel("Sample Standard Deviation")
    ax1.set_title("B. Spread & Equal-Variance Check (Brown–Forsythe)", loc="left")
    ax1.grid(axis="x", visible=False)
    if not variance_df.empty:
        v0 = variance_df.iloc[0]
        rec_note = (
            "Welch ANOVA required"
            if not bool(v0["equal_var_at_005"])
            else "Equal variance holds (Welch safe)"
        )
        ax1.text(
            0.98,
            0.95,
            f"Primary 2-arm BF F={v0['brown_forsythe_stat']:.2f}, p={v0['brown_forsythe_p']:.2e}\n"
            f"Var ratio (max/min)={v0['variance_ratio_max_min']:.2f} -> {rec_note}",
            transform=ax1.transAxes,
            ha="right",
            va="top",
            fontsize=8.0,
            color=INK_PRIMARY,
            bbox={"boxstyle": "round,pad=0.3", "facecolor": "#FAF6F2", "edgecolor": STATUS_COLORS["warn"]},
        )

    stamp_figure(
        fig,
        title=f"Step 4 Assumption Diagnostics: {response_name}",
        subtitle="Evaluates normality (Q–Q, Shapiro–Wilk) and homoscedasticity (Brown–Forsythe) prior to omnibus testing.",
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=f"Mode: {sampler_label} | Arms checked: {', '.join(normality_df['wallet_class'].astype(str))}",
        is_partial=snapshot.is_partial,
        top=0.84,
        bottom=0.14,
    )
    fig.subplots_adjust(wspace=0.25)

    combined = pd.concat(
        [normality_df.assign(panel="normality"), variance_df.assign(panel="variance")],
        ignore_index=True,
    )
    if verbose:
        print(f"[ht.assumptions:{response_name}] normality_rows={len(normality_df)} variance_rows={len(variance_df)}")
    save_figure_and_table(fig, combined, out_path)
    return fig, axes_arr, combined
