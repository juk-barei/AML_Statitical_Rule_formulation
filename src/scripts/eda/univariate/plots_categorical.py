"""Lecture 02 Step 3 plots: univariate categorical & ordinal frequency bar charts."""
from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from src.scripts.eda._shared.snapshot_io import TransformedSnapshot
from src.scripts.eda._shared.style import (
    COHORT_COLORS,
    HOP_COLORS,
    INK_PRIMARY,
    STATUS_COLORS,
    TOKEN_COLORS,
    apply_theme,
    format_compact,
    save_figure_and_table,
    stamp_figure,
)
from src.scripts.eda.univariate.metrics import compute_categorical_frequencies


def plot_univariate_categorical_overview(
    snapshot: TransformedSnapshot,
    *,
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 04: 2x2 Lecture 02 zero-baseline categorical & ordinal frequency bars."""
    apply_theme()
    freq = compute_categorical_frequencies(snapshot)

    fig, axes = plt.subplots(2, 2, figsize=(15.4, 9.2))
    axes_flat = axes.ravel()

    # Panel A: Canonical 4-arm wallet_class
    ax0 = axes_flat[0]
    cohort_df = freq[freq["variable"] == "wallet_class"]
    y0 = np.arange(len(cohort_df))
    c0 = [COHORT_COLORS.get(str(cat), STATUS_COLORS["neutral"]) for cat in cohort_df["category"]]
    bars0 = ax0.barh(y0, cohort_df["count"], color=c0, height=0.56, edgecolor="white")
    for bar, row in zip(bars0, cohort_df.itertuples(index=False), strict=True):
        ax0.text(
            row.count + max(cohort_df["count"].max() * 0.02, 1.0),
            bar.get_y() + bar.get_height() / 2.0,
            f"{format_compact(row.count)} ({row.share * 100:.2f}%)",
            va="center",
            ha="left",
            fontsize=8.3,
            color=INK_PRIMARY,
            fontweight="bold" if row.is_mode else "normal",
        )
    ax0.set_xlim(0, max(float(cohort_df["count"].max()), 1.0) * 1.38)
    ax0.set_yticks(y0)
    ax0.set_yticklabels(cohort_df["category"], fontsize=9.0, fontweight="bold")
    ax0.invert_yaxis()
    ax0.set_xlabel("Distinct wallets (zero baseline)")
    ax0.set_title("A. Canonical Cohort Membership (wallet_class)", loc="left")
    ax0.grid(axis="y", visible=False)

    # Panel B: Ordinal min_hop_level strictly nested inside suspicious + cumulative %
    ax1 = axes_flat[1]
    hop_df = freq[freq["variable"] == "min_hop_level_suspicious"]
    x1 = np.arange(len(hop_df))
    c1 = [HOP_COLORS.get(int(str(cat).split("_")[-1]), STATUS_COLORS["warn"]) for cat in hop_df["category"]]
    bars1 = ax1.bar(x1, hop_df["count"], color=c1, width=0.58, edgecolor="white")
    for bar, row in zip(bars1, hop_df.itertuples(index=False), strict=True):
        ax1.text(
            bar.get_x() + bar.get_width() / 2.0,
            row.count + max(hop_df["count"].max() * 0.02, 1.0),
            f"{format_compact(row.count)}\n({row.share * 100:.1f}%)",
            ha="center",
            va="bottom",
            fontsize=7.8,
            color=INK_PRIMARY,
        )
    ax1.set_xticks(x1)
    ax1.set_xticklabels([str(cat).replace("hop_", "Hop ") for cat in hop_df["category"]], fontsize=8.8)
    ax1.set_ylim(0, max(float(hop_df["count"].max()), 1.0) * 1.28)
    ax1.set_ylabel("Suspicious wallets (zero baseline)")
    ax1.set_title("B. Ordinal Hop Depth (Nested Strictly Inside Suspicious)", loc="left")
    ax1.grid(axis="x", visible=False)
    if not hop_df.empty:
        ax1_cum = ax1.twinx()
        ax1_cum.plot(
            x1,
            hop_df["cumulative_share"].astype(float) * 100.0,
            color=INK_PRIMARY,
            marker="o",
            linewidth=1.6,
            linestyle="--",
            label="Cumulative %",
        )
        ax1_cum.set_ylim(0, 112)
        ax1_cum.set_ylabel("Cumulative share (%)", color=INK_PRIMARY)
        ax1_cum.spines["top"].set_visible(False)

    # Panel C: H4 Funding Pattern
    ax2 = axes_flat[2]
    fund_df = freq[freq["variable"] == "funding_pattern"]
    y2 = np.arange(len(fund_df))
    bars2 = ax2.barh(y2, fund_df["count"], color=STATUS_COLORS["retained"], alpha=0.88, height=0.56, edgecolor="white")
    for bar, row in zip(bars2, fund_df.itertuples(index=False), strict=True):
        ax2.text(
            row.count + max(fund_df["count"].max() * 0.02, 1.0),
            bar.get_y() + bar.get_height() / 2.0,
            f"{format_compact(row.count)} ({row.share * 100:.2f}%)",
            va="center",
            ha="left",
            fontsize=8.2,
            color=INK_PRIMARY,
        )
    ax2.set_xlim(0, max(float(fund_df["count"].max()), 1.0) * 1.38)
    ax2.set_yticks(y2)
    ax2.set_yticklabels(fund_df["category"], fontsize=8.4)
    ax2.invert_yaxis()
    ax2.set_xlabel("Distinct wallets (zero baseline)")
    ax2.set_title("C. Funding / H4 Eligibility Pattern", loc="left")
    ax2.grid(axis="y", visible=False)

    # Panel D: Valid Transaction Token Symbol
    ax3 = axes_flat[3]
    tok_df = freq[freq["variable"] == "token_symbol_valid_tx"]
    y3 = np.arange(len(tok_df))
    c3 = [TOKEN_COLORS.get(str(cat), STATUS_COLORS["neutral"]) for cat in tok_df["category"]]
    bars3 = ax3.barh(y3, tok_df["count"], color=c3, height=0.52, edgecolor="white")
    for bar, row in zip(bars3, tok_df.itertuples(index=False), strict=True):
        ax3.text(
            row.count + max(tok_df["count"].max() * 0.02, 1.0),
            bar.get_y() + bar.get_height() / 2.0,
            f"{format_compact(row.count)} ({row.share * 100:.2f}%)",
            va="center",
            ha="left",
            fontsize=8.3,
            color=INK_PRIMARY,
        )
    ax3.set_xlim(0, max(float(tok_df["count"].max()), 1.0) * 1.38)
    ax3.set_yticks(y3)
    ax3.set_yticklabels(tok_df["category"], fontsize=9.0, fontweight="bold")
    ax3.invert_yaxis()
    ax3.set_xlabel("Valid clean transactions (zero baseline)")
    ax3.set_title("D. Valid Transaction Token Mix (TRX vs. USDT)", loc="left")
    ax3.grid(axis="y", visible=False)

    universe = int(cohort_df["count"].sum()) if not cohort_df.empty else 0
    stamp_figure(
        fig,
        title="04. Univariate Categorical & Ordinal Frequencies",
        subtitle="Zero-baseline bar charts with exact full-frame counts, shares, and cumulative ordinal curve for suspicious hops.",
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=f"Wallet universe: {universe:,} | Suspicious hop wallets: {int(hop_df['count'].sum()):,}",
        is_partial=snapshot.is_partial,
        top=0.89,
        bottom=0.08,
    )
    fig.subplots_adjust(hspace=0.38, wspace=0.38)

    if verbose:
        print(f"[univariate:04_categorical_overview] rows={len(freq)} universe={universe:,}")
    save_figure_and_table(fig, freq, out_path)
    return fig, axes_flat, freq
