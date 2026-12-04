"""Lecture 02 Step 2 plots: univariate numerical distributions, skew/outliers, and time-series."""
from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.figure import Figure
from scipy.stats import gaussian_kde

from src.scripts.eda._shared.snapshot_io import (
    TransformedSnapshot,
    WalletSample,
    sample_wallets_for_mode,
)
from src.scripts.eda._shared.style import (
    INK_PRIMARY,
    INK_SECONDARY,
    SCHEMA_COLORS,
    STATUS_COLORS,
    TOKEN_COLORS,
    apply_theme,
    format_compact,
    save_figure_and_table,
    stamp_figure,
)
from src.scripts.eda.univariate.metrics import (
    PLOT_GRID_COLUMNS,
    UNIVARIATE_NUMERICAL_SPECS,
    compute_monthly_tx_timeseries,
    compute_numerical_summary,
    compute_sturges_bins,
)


def plot_univariate_numerical_grid(
    snapshot: TransformedSnapshot,
    *,
    sample: WalletSample | None = None,
    mode: str = "capped",
    seed: int = 42,
    max_per_cohort: int = 15_000,
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 01: Histogram + KDE + mean/median/rule-threshold overlays for core H2/H4/H6 features."""
    apply_theme()
    summary = compute_numerical_summary(snapshot)
    summary_by_feat = summary.set_index("feature")
    spec_by_col = {spec.column: spec for spec in UNIVARIATE_NUMERICAL_SPECS}

    wallet_sample = (
        sample
        if sample is not None
        else sample_wallets_for_mode(
            snapshot,
            list(PLOT_GRID_COLUMNS),
            mode=mode,
            seed=seed,
            max_per_cohort=max_per_cohort,
            illicit_census=True,
        )
    )

    fig, axes = plt.subplots(2, 3, figsize=(16.5, 9.2))
    axes_flat = axes.ravel()
    all_weights = wallet_sample.row_weights()

    for axis, col_name in zip(axes_flat, PLOT_GRID_COLUMNS, strict=True):
        spec = spec_by_col[col_name]
        raw_series = pd.to_numeric(wallet_sample.wallets[col_name], errors="coerce").to_numpy(dtype=float)
        valid_mask = np.isfinite(raw_series)
        values = raw_series[valid_mask]
        weights = all_weights[valid_mask]
        stat_row = summary_by_feat.loc[col_name]

        if values.size == 0:
            axis.text(0.5, 0.5, "No eligible values", ha="center", va="center", transform=axis.transAxes)
            axis.set_title(spec.label, loc="left")
            continue

        n_bins = compute_sturges_bins(int(values.size))
        axis.hist(
            values,
            bins=n_bins,
            density=True,
            weights=weights,
            color=SCHEMA_COLORS["licit"],
            alpha=0.38,
            edgecolor="white",
            linewidth=0.45,
            label="Histogram (HT-weighted)" if wallet_sample.mode == "capped" else "Histogram (Full-frame)",
        )
        if np.std(values) > 1e-9 and values.size >= 10:
            grid_x = np.linspace(float(np.min(values)), float(np.max(values)), 220)
            try:
                kde_vals = gaussian_kde(values, weights=weights)(grid_x)
                axis.plot(grid_x, kde_vals, color=SCHEMA_COLORS["licit"], linewidth=1.8, label="Gaussian KDE")
            except np.linalg.LinAlgError:
                pass

        full_mean = float(stat_row["mean"])
        full_median = float(stat_row["median"])
        axis.axvline(full_mean, color=INK_PRIMARY, linestyle="-", linewidth=1.4, label=f"Mean={full_mean:.2f}")
        axis.axvline(full_median, color=STATUS_COLORS["ok"], linestyle="--", linewidth=1.4, label=f"Median={full_median:.2f}")
        if spec.threshold_value is not None:
            axis.axvline(
                spec.threshold_value,
                color=STATUS_COLORS["error"],
                linestyle=":",
                linewidth=1.8,
                label=spec.threshold_label or f"Rule={spec.threshold_value:.2f}",
            )

        axis.set_title(f"[{spec.hypothesis}] {spec.label}", loc="left", fontsize=10.2)
        axis.set_xlabel(f"{col_name} ({spec.scale})")
        axis.set_ylabel("Density")
        axis.text(
            0.98,
            0.95,
            f"n={format_compact(stat_row['n_eligible'])} ({stat_row['retained_share']*100:.1f}%)\n"
            f"zero={stat_row['zero_share']*100:.1f}% | g1={stat_row['skewness']:.2f}",
            transform=axis.transAxes,
            ha="right",
            va="top",
            fontsize=7.8,
            color=INK_PRIMARY,
            bbox={"boxstyle": "round,pad=0.25", "facecolor": "#FAFBFC", "edgecolor": "#CBD2D9", "linewidth": 0.7},
        )
        axis.legend(loc="center right", fontsize=7.4, framealpha=0.92)

    stamp_figure(
        fig,
        title="01. Univariate Numerical Distributions (Histogram, KDE & Rule Thresholds)",
        subtitle="Full-frame mean/median/skew stamped from DuckDB; histogram & KDE drawn on deterministic wallet sample.",
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=wallet_sample.provenance_text(),
        is_partial=snapshot.is_partial,
        top=0.89,
        bottom=0.08,
    )
    fig.subplots_adjust(hspace=0.38, wspace=0.26)

    if verbose:
        print(f"[univariate:01_numerical_distributions] features={len(PLOT_GRID_COLUMNS)} {wallet_sample.provenance_text()}")
    save_figure_and_table(fig, summary, out_path)
    return fig, axes_flat, summary


def plot_univariate_skew_and_outliers(
    snapshot: TransformedSnapshot,
    *,
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 02: Full-frame skewness compression (raw vs log1p) and Tukey 1.5*IQR outlier share."""
    apply_theme()
    summary = compute_numerical_summary(snapshot)
    plot_frame = summary.sort_values("skewness", ascending=True).reset_index(drop=True)

    fig, axes = plt.subplots(1, 2, figsize=(14.8, 5.8))
    axes_arr = np.atleast_1d(axes)
    y_pos = np.arange(len(plot_frame))
    labels = [f"[{r.hypothesis}] {r.feature}" for r in plot_frame.itertuples(index=False)]

    # Panel A: Sample skewness g1
    ax0 = axes_arr[0]
    skew_colors = [
        STATUS_COLORS["error"] if abs(float(val)) >= 2.0 else STATUS_COLORS["ok"]
        for val in plot_frame["skewness"]
    ]
    bars0 = ax0.barh(y_pos, plot_frame["skewness"], color=skew_colors, height=0.58, edgecolor="white")
    ax0.axvline(0.0, color=INK_PRIMARY, linewidth=0.9)
    ax0.axvline(2.0, color=STATUS_COLORS["warn"], linestyle="--", linewidth=1.1, label="|g1| = 2.0 heavy-skew guide")
    for bar, val in zip(bars0, plot_frame["skewness"], strict=True):
        offset = 0.12 if val >= 0 else -0.12
        ax0.text(
            val + offset,
            bar.get_y() + bar.get_height() / 2.0,
            f"{val:+.2f}",
            va="center",
            ha="left" if val >= 0 else "right",
            fontsize=8.0,
            color=INK_PRIMARY,
        )
    ax0.set_yticks(y_pos)
    ax0.set_yticklabels(labels, fontsize=8.4)
    ax0.set_xlabel("Sample skewness (g1)")
    ax0.set_title("A. Skewness Reduction: Raw vs. log1p Scale", loc="left")
    ax0.grid(axis="y", visible=False)
    ax0.legend(loc="lower right", fontsize=8.0)

    # Panel B: Tukey upper outlier share & zero-inflation share
    ax1 = axes_arr[1]
    outlier_pct = plot_frame["tukey_outlier_share"] * 100.0
    zero_pct = plot_frame["zero_share"] * 100.0
    ax1.barh(y_pos - 0.17, outlier_pct, height=0.32, color=STATUS_COLORS["warn"], label="Tukey upper outliers (> Q3 + 1.5*IQR)")
    ax1.barh(y_pos + 0.17, zero_pct, height=0.32, color=STATUS_COLORS["neutral"], alpha=0.82, label="Exact zero share (%)")
    for yi, out_v, zero_v in zip(y_pos, outlier_pct, zero_pct, strict=True):
        ax1.text(max(out_v, zero_v) + 1.2, yi, f"out={out_v:.1f}% | zero={zero_v:.1f}%", va="center", fontsize=7.8, color=INK_PRIMARY)
    max_out = float(outlier_pct.dropna().max()) if outlier_pct.notna().any() else 0.0
    max_zero = float(zero_pct.dropna().max()) if zero_pct.notna().any() else 0.0
    ax1.set_xlim(0, max(max_out, max_zero, 15.0) * 1.48)
    ax1.set_yticks(y_pos)
    ax1.set_yticklabels([])
    ax1.set_xlabel("Share of eligible wallets (%)")
    ax1.set_title("B. Outlier & Zero-Inflation Diagnostics", loc="left")
    ax1.grid(axis="y", visible=False)
    ax1.legend(loc="lower right", fontsize=8.0)

    universe = int(summary["n_total"].max()) if not summary.empty else 0
    stamp_figure(
        fig,
        title="02. Univariate Numerical Shape: Skewness, Zero-Inflation & Tukey Outliers",
        subtitle="Full-frame DuckDB diagnostics motivating log1p transforms (H2/H6) and hurdle framing (H4 Jaccard).",
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=f"Full wallet_features universe: {universe:,}",
        is_partial=snapshot.is_partial,
        top=0.85,
        bottom=0.12,
    )
    fig.subplots_adjust(wspace=0.14)

    if verbose:
        print(f"[univariate:02_skew_and_outliers] features={len(plot_frame)} universe={universe:,}")
    save_figure_and_table(fig, summary, out_path)
    return fig, axes_arr, summary


def plot_monthly_tx_timeseries(
    snapshot: TransformedSnapshot,
    *,
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 03: Lecture 02 monthly time-series line (with 3-mo MA) and stacked area by token."""
    apply_theme()
    monthly = compute_monthly_tx_timeseries(snapshot)
    piv = (
        monthly.pivot_table(index="month_start", columns="token_symbol", values="tx_count", aggfunc="sum")
        .fillna(0.0)
        .sort_index()
    )
    for token in ("TRX", "USDT"):
        if token not in piv.columns:
            piv[token] = 0.0
    piv["total_tx"] = piv["TRX"] + piv["USDT"]
    piv["rolling_3m_ma"] = piv["total_tx"].rolling(window=3, min_periods=1).mean()

    fig, axes = plt.subplots(1, 2, figsize=(15.4, 5.4))
    axes_arr = np.atleast_1d(axes)

    # Panel A: Total monthly transactions + 3-month moving average
    ax0 = axes_arr[0]
    ax0.plot(piv.index, piv["total_tx"], color=SCHEMA_COLORS["licit"], linewidth=1.6, alpha=0.75, label="Monthly valid tx")
    ax0.plot(piv.index, piv["rolling_3m_ma"], color=STATUS_COLORS["error"], linewidth=2.1, linestyle="--", label="3-month moving avg")
    ax0.set_title("A. Monthly Valid Transaction Trend & 3-Month MA", loc="left")
    ax0.set_xlabel("Month (UTC)")
    ax0.set_ylabel("Valid transaction count")
    ax0.legend(loc="upper left", fontsize=8.3)
    ax0.tick_params(axis="x", rotation=30)

    # Panel B: Stacked area composition by token
    ax1 = axes_arr[1]
    ax1.stackplot(
        piv.index,
        piv["TRX"],
        piv["USDT"],
        labels=["TRX", "USDT"],
        colors=[TOKEN_COLORS["TRX"], TOKEN_COLORS["USDT"]],
        alpha=0.85,
    )
    ax1.set_title("B. Monthly Token Composition (Stacked Area)", loc="left")
    ax1.set_xlabel("Month (UTC)")
    ax1.set_ylabel("Valid transaction count")
    ax1.legend(loc="upper left", fontsize=8.3)
    ax1.tick_params(axis="x", rotation=30)

    total_valid_tx = int(monthly["tx_count"].sum())
    stamp_figure(
        fig,
        title="03. Univariate Time-Series: Monthly Valid Transaction Activity",
        subtitle="Full-frame DuckDB aggregation over clean_transactions (is_valid_for_features = TRUE).",
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=f"Total valid TRX+USDT transactions: {total_valid_tx:,} across {len(piv)} months",
        is_partial=snapshot.is_partial,
        top=0.84,
        bottom=0.16,
    )
    fig.subplots_adjust(wspace=0.22)

    if verbose:
        print(f"[univariate:03_monthly_tx_timeseries] months={len(piv)} total_valid_tx={total_valid_tx:,}")
    save_figure_and_table(fig, monthly, out_path)
    return fig, axes_arr, monthly
