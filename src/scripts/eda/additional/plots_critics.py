"""Plots for the 3 Critic Updates: H2 Simpson's Paradox, H6 Sessionization, and H3 Rolling Windowing.

Implements the exact EDA recommendations from outputs/reflection/problem_with_initial_hypothesis_and_real_data.txt.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle

from src.scripts.config import COHORT_ORDER
from src.scripts.eda._shared.snapshot_io import TransformedSnapshot
from src.scripts.eda._shared.style import (
    COHORT_COLORS,
    COHORT_LINESTYLES,
    COHORT_MARKERS,
    INK_PRIMARY,
    INK_SECONDARY,
    STATUS_COLORS,
    apply_theme,
    save_figure_and_table,
    stamp_figure,
)
from src.scripts.eda.additional.metrics import (
    compute_h2_simpson_paradox_metrics,
    compute_h3_rolling_window_metrics,
    compute_h6_sessionization_metrics,
)


def plot_h2_simpson_paradox(
    snapshot: TransformedSnapshot,
    *,
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 05: H2 Simpson's Paradox - Activity-stratified interaction lines and volume vs lifetime scatter."""
    apply_theme()
    strat_df, scatter_df = compute_h2_simpson_paradox_metrics(snapshot)

    fig, axes = plt.subplots(1, 2, figsize=(15.8, 5.8))
    axes_arr = np.atleast_1d(axes)

    # Panel A: Faceted interaction lines across activity bands
    ax0 = axes_arr[0]
    active_bands = [b for b in sorted(strat_df["activity_band"].unique()) if b != "01_tx_0_1"]
    band_labels = [b.split("_", 1)[1].replace("_", " ") for b in active_bands]
    x_idx = np.arange(len(active_bands))

    for cohort in ("licit", "suspicious", "illicit"):
        sub = strat_df[(strat_df["wallet_class"] == cohort) & (strat_df["activity_band"].isin(active_bands))].set_index("activity_band").reindex(active_bands)
        y_vals = sub["median_log1p_lifetime"].to_numpy(dtype=float)
        y_q25 = sub["q25_log1p_lifetime"].to_numpy(dtype=float)
        y_q75 = sub["q75_log1p_lifetime"].to_numpy(dtype=float)

        ax0.plot(
            x_idx,
            y_vals,
            color=COHORT_COLORS[cohort],
            linestyle=COHORT_LINESTYLES[cohort],
            marker=COHORT_MARKERS[cohort],
            linewidth=2.2,
            markersize=7.0,
            label=f"{cohort} (median)",
        )
        ax0.fill_between(x_idx, y_q25, y_q75, color=COHORT_COLORS[cohort], alpha=0.12)

    ax0.set_xticks(x_idx)
    ax0.set_xticklabels(band_labels, fontsize=9.0, fontweight="bold")
    ax0.set_xlabel("Total clean transaction activity band", fontweight="bold")
    ax0.set_ylabel("log1p(Tx Lifetime in Days)", fontweight="bold")
    ax0.set_title("A. [H2] Median Lifetime Across Activity Bands (IQR Shaded)", loc="left")
    ax0.legend(loc="lower right", fontsize=8.6)
    ax0.grid(True, linestyle="--", alpha=0.4)

    # Annotate Simpson's reversal
    ax0.annotate(
        "Simpson's Reversal (tx_2_4):\nIllicit median: 0.09d (2.1h)\nLicit median: 12.6d (140× longer!)",
        xy=(0, 0.089),
        xytext=(0.25, 1.8),
        arrowprops=dict(facecolor=COHORT_COLORS["illicit"], shrink=0.08, width=1.2, headwidth=6),
        fontsize=8.2,
        fontweight="bold",
        color=COHORT_COLORS["illicit"],
        bbox=dict(boxstyle="round,pad=0.3", facecolor="#FFF", edgecolor=COHORT_COLORS["illicit"], alpha=0.9),
    )

    # Panel B: Volume vs. Lifetime scatter / boundary clustering
    ax1 = axes_arr[1]
    for cohort in ("licit", "suspicious", "illicit"):
        sub_scatter = scatter_df[scatter_df["wallet_class"] == cohort]
        ax1.scatter(
            sub_scatter["log1p_total_tx_count"],
            sub_scatter["log1p_tx_lifetime_days"],
            color=COHORT_COLORS[cohort],
            alpha=0.25 if cohort != "illicit" else 0.55,
            s=12 if cohort != "illicit" else 20,
            label=cohort,
            rasterized=True,
        )

    ax1.set_xlabel("log1p(Total Tx Count)", fontweight="bold")
    ax1.set_ylabel("log1p(Tx Lifetime in Days)", fontweight="bold")
    ax1.set_title("B. [H2] Volume vs. Lifetime: Lower Boundary Ephemerality", loc="left")
    ax1.legend(loc="upper left", fontsize=8.6)
    ax1.grid(True, linestyle="--", alpha=0.4)

    # Annotation for lower boundary
    ax1.text(
        0.96,
        0.06,
        "Illicit wallets cluster tightly along lower boundary\n(High transaction volume executed in short lifespans)",
        transform=ax1.transAxes,
        ha="right",
        va="bottom",
        fontsize=8.2,
        fontweight="bold",
        color=COHORT_COLORS["illicit"],
        bbox=dict(boxstyle="round,pad=0.3", facecolor="#FFF", edgecolor=COHORT_COLORS["illicit"], alpha=0.9),
    )

    total_n = int(strat_df["n_wallets"].sum())
    stamp_figure(
        fig,
        title="05. Additional: Simpson's Paradox & Activity Stratification [H2]",
        subtitle="Unstratified licit median (15.91d) is distorted by 83% 0/1-tx wallets; within matched activity strata, illicit wallets are highly ephemeral.",
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=f"Total wallets analyzed: {total_n:,} | Active strata: tx_2_4 to tx_100_plus",
        is_partial=snapshot.is_partial,
        top=0.85,
        bottom=0.13,
    )
    fig.subplots_adjust(wspace=0.24)

    if verbose:
        print(f"[additional:05_h2_simpson_paradox] rows={len(strat_df)}")
    save_figure_and_table(fig, strat_df, out_path)
    return fig, axes_arr, strat_df


def plot_h6_sessionization(
    snapshot: TransformedSnapshot,
    *,
    mode: str = "capped",
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 06: H6 Sessionization - Bimodal delta_t distribution, tau sensitivity curve, and session CV scatter."""
    apply_theme()
    gap_df, sens_df, scatter_df = compute_h6_sessionization_metrics(snapshot, mode=mode)

    fig, axes = plt.subplots(1, 3, figsize=(16.8, 5.5))
    axes_arr = np.atleast_1d(axes)

    # Panel A: Bimodal inter-arrival gap distribution (log10 seconds)
    ax0 = axes_arr[0]
    for cohort in ("licit", "illicit"):
        sub = gap_df[gap_df["wallet_class"] == cohort].sort_values("log10_bin")
        ax0.plot(
            sub["log10_bin"],
            sub["pct_gaps"],
            color=COHORT_COLORS[cohort],
            linestyle=COHORT_LINESTYLES[cohort],
            linewidth=2.2,
            label=f"{cohort} gaps",
        )
        ax0.fill_between(sub["log10_bin"], 0, sub["pct_gaps"], color=COHORT_COLORS[cohort], alpha=0.15)

    ax0.set_xlabel("log10(Inter-Arrival Gap in Seconds)", fontweight="bold")
    ax0.set_ylabel("Share of All Gaps (%)", fontweight="bold")
    ax0.set_title("A. Bimodal Inter-Arrival Cadence", loc="left")
    ax0.legend(loc="upper right", fontsize=8.4)
    ax0.grid(True, linestyle="--", alpha=0.4)

    # Peak markers
    ax0.axvspan(1.0, 2.5, color=STATUS_COLORS["warn"], alpha=0.18, label="Peak 1: Bot Micro-gaps (10s-300s)")
    ax0.text(1.75, ax0.get_ylim()[1] * 0.88, "Peak 1\nBot Bursts\n(10s-300s)", ha="center", fontsize=7.8, fontweight="bold", color="#8B4500")
    ax0.text(5.2, ax0.get_ylim()[1] * 0.88, "Peak 2\nMacro Dormancy\n(Days/Weeks)", ha="center", fontsize=7.8, fontweight="bold", color="#1F6F8B")

    # Panel B: Session break threshold tau sensitivity curve
    ax1 = axes_arr[1]
    tau_order = ["30m", "1h", "2h", "4h", "8h", "24h"]
    for cohort in ("licit", "illicit"):
        sub = sens_df[sens_df["wallet_class"] == cohort].set_index("tau_label").reindex(tau_order).reset_index()
        x_idx = np.arange(len(tau_order))
        ax1.plot(
            x_idx,
            sub["median_session_cv"],
            color=COHORT_COLORS[cohort],
            linestyle=COHORT_LINESTYLES[cohort],
            marker=COHORT_MARKERS[cohort],
            linewidth=2.2,
            markersize=6.5,
            label=f"{cohort} median session CV",
        )

    ax1.set_xticks(np.arange(len(tau_order)))
    ax1.set_xticklabels(tau_order, fontsize=8.8, fontweight="bold")
    ax1.set_xlabel("Session Break Threshold (tau)", fontweight="bold")
    ax1.set_ylabel("Median Intra-Session CV", fontweight="bold")
    ax1.set_title("B. Cadence Sensitivity Across Session Breaks", loc="left")
    ax1.legend(loc="best", fontsize=8.4)
    ax1.grid(True, linestyle="--", alpha=0.4)

    # Panel C: Session CV vs. Lifetime CV Scatter
    ax2 = axes_arr[2]
    for cohort in ("licit", "illicit"):
        sub = scatter_df[scatter_df["wallet_class"] == cohort]
        ax2.scatter(
            sub["mean_session_cv"],
            sub["lifetime_cv"],
            color=COHORT_COLORS[cohort],
            alpha=0.35,
            s=16,
            label=cohort,
            rasterized=True,
        )

    ax2.axvline(0.15, color=STATUS_COLORS["error"], linestyle=":", linewidth=1.8, label="Robotic threshold (CV=0.15)")
    ax2.set_xlabel("Mean Intra-Session CV (tau = 1h)", fontweight="bold")
    ax2.set_ylabel("Lifetime CV (Full History)", fontweight="bold")
    ax2.set_title("C. Intra-Session vs. Lifetime CV Migration", loc="left")
    ax2.legend(loc="upper right", fontsize=8.0)
    ax2.grid(True, linestyle="--", alpha=0.4)
    ax2.set_xlim(0, 4.0)
    ax2.set_ylim(0, 10.0)

    # Build companion summary table
    summary_df = sens_df.copy()

    stamp_figure(
        fig,
        title="06. Additional: Multi-Scale Sessionization & Cadence Regularity [H6]",
        subtitle="Lifetime CV is inflated to 3.55 by multi-week operational pauses; sessionizing at tau=1h isolates true intra-campaign automation.",
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=f"Mode: {mode} | Total gaps evaluated: {int(gap_df['count'].sum()):,} | Multi-scale session runs: tau in [30m, 24h]",
        is_partial=snapshot.is_partial,
        top=0.85,
        bottom=0.13,
    )
    fig.subplots_adjust(wspace=0.28)

    if verbose:
        print(f"[additional:06_h6_sessionization] rows={len(summary_df)}")
    save_figure_and_table(fig, summary_df, out_path)
    return fig, axes_arr, summary_df


def plot_h3_rolling_windowing(
    snapshot: TransformedSnapshot,
    *,
    mode: str = "capped",
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 07: H3 Windowing - Degree velocity, smurfing motif scatter, and peeling hub event timeline."""
    apply_theme()
    deg_df, motif_df, timeline_df = compute_h3_rolling_window_metrics(snapshot, mode=mode)

    fig, axes = plt.subplots(1, 3, figsize=(16.8, 5.5))
    axes_arr = np.atleast_1d(axes)

    # Panel A: Lifetime degree vs. Max 90-min rolling degree (Degree Velocity)
    ax0 = axes_arr[0]
    for cohort in ("licit", "illicit"):
        sub = deg_df[deg_df["wallet_class"] == cohort]
        ax0.scatter(
            np.log1p(sub["lifetime_degree"]),
            np.log1p(sub["max_window_degree"]),
            color=COHORT_COLORS[cohort],
            alpha=0.40,
            s=16,
            label=cohort,
            rasterized=True,
        )

    # 1:1 diagonal line
    max_val = max(float(np.log1p(deg_df["lifetime_degree"].max() if len(deg_df) else 1)), 1.0)
    ax0.plot([0, max_val], [0, max_val], color=INK_SECONDARY, linestyle="--", linewidth=1.5, label="1:1 (Burst = 100% lifetime)")
    ax0.set_xlabel("log1p(Lifetime USDT Out-Degree)", fontweight="bold")
    ax0.set_ylabel("log1p(Max 90-min Rolling Degree)", fontweight="bold")
    ax0.set_title("A. Degree Velocity: Rolling 90-Min vs. Lifetime", loc="left")
    ax0.legend(loc="upper left", fontsize=8.0)
    ax0.grid(True, linestyle="--", alpha=0.4)

    # Panel B: Rolling Degree vs. Window Amount CV (Smurfing Motif)
    ax1 = axes_arr[1]
    for cohort in ("licit", "illicit"):
        sub = deg_df[deg_df["wallet_class"] == cohort].dropna(subset=["min_window_amount_cv"])
        ax1.scatter(
            sub["max_window_degree"],
            sub["min_window_amount_cv"],
            color=COHORT_COLORS[cohort],
            alpha=0.45,
            s=18,
            label=cohort,
            rasterized=True,
        )

    # Highlight smurfing zone (degree >= 7, CV < 0.05)
    smurf_box = Rectangle((7, 0.0), 30, 0.05, linewidth=1.5, edgecolor=COHORT_COLORS["illicit"], facecolor=COHORT_COLORS["illicit"], alpha=0.20)
    ax1.add_patch(smurf_box)
    ax1.text(7.5, 0.06, "Smurfing Target Zone\n(Degree >= 7 & CV < 0.05)", fontsize=7.8, fontweight="bold", color=COHORT_COLORS["illicit"])

    ax1.set_xlabel("Max 90-min Rolling Out-Degree", fontweight="bold")
    ax1.set_ylabel("Min Window Amount CV", fontweight="bold")
    ax1.set_title("B. Smurfing Motif: Window Degree vs. Amount CV", loc="left")
    ax1.set_xlim(1, 35)
    ax1.set_ylim(-0.02, 1.5)
    ax1.legend(loc="upper right", fontsize=8.0)
    ax1.grid(True, linestyle="--", alpha=0.4)

    # Panel C: Real timeline event sequence (illicit peeling hub vs licit merchant)
    ax2 = axes_arr[2]
    hub_tx = timeline_df[timeline_df["wallet_label"].str.contains("Illicit", na=False)].sort_values("elapsed_minutes").head(15)
    merch_tx = timeline_df[timeline_df["wallet_label"].str.contains("Licit", na=False)].sort_values("elapsed_minutes").head(15)

    if not hub_tx.empty:
        ax2.step(
            hub_tx["elapsed_minutes"],
            hub_tx["amount"],
            where="post",
            color=COHORT_COLORS["illicit"],
            linewidth=2.0,
            marker="o",
            markersize=6,
            label="Illicit Peeling Hub (15× 20.0 USDT)",
        )
    if not merch_tx.empty:
        ax2.step(
            merch_tx["elapsed_minutes"],
            merch_tx["amount"],
            where="post",
            color=COHORT_COLORS["licit"],
            linewidth=1.8,
            marker="D",
            markersize=5,
            linestyle="-.",
            label="Licit Merchant (Variable amounts)",
        )

    ax2.set_xlabel("Elapsed Minutes from First Observed Tx", fontweight="bold")
    ax2.set_ylabel("Transfer Amount (USDT)", fontweight="bold")
    ax2.set_title("C. 90-Min Event Timeline: Peeling Hub vs. Merchant", loc="left")
    ax2.legend(loc="upper right", fontsize=8.0)
    ax2.grid(True, linestyle="--", alpha=0.4)

    stamp_figure(
        fig,
        title="07. Additional: 90-Minute Rolling Window Smurfing & Fan-Out Topology [H3]",
        subtitle="Lifetime degree confuses long-lived merchants with smurfing bursts; rolling 90-min evaluation isolates coordinated equal-amount fan-outs.",
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=f"Mode: {mode} | USDT wallets audited: {len(deg_df):,} | Smurfing rule: max_window_deg >= 7 & amt_cv < 0.05",
        is_partial=snapshot.is_partial,
        top=0.85,
        bottom=0.13,
    )
    fig.subplots_adjust(wspace=0.28)

    if verbose:
        print(f"[additional:07_h3_rolling_windowing] rows={len(motif_df)}")
    save_figure_and_table(fig, motif_df, out_path)
    return fig, axes_arr, motif_df
