"""S1 out/in USDT volume ratio: per-cohort histogram and ECDF."""
from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, MaxNLocator

from src.scripts.config import COHORT_ORDER, RULE_THRESHOLDS
from src.scripts.eda._shared.snapshot_io import TransformedSnapshot
from src.scripts.eda._shared.style import (
    COHORT_COLORS,
    INK_PRIMARY,
    STATUS_COLORS,
    apply_theme,
    format_compact,
    save_figure_and_table,
    stamp_figure,
)
from src.scripts.eda.additional.metrics import (
    S1_RATIO_DISPLAY_HI,
    S1_RATIO_DISPLAY_LO,
    compute_s1_ratio_diagnostics,
)

_RULE_COLOR = "#000000"
_BREAKEVEN_COLOR = "#0B3D91"


def plot_s1_out_in_ratio(
    snapshot: TransformedSnapshot,
    *,
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 13: per-cohort S1 out/in USDT volume ratio, histogram (top) + ECDF (bottom).

    x = ``usdt_out_volume / usdt_in_volume`` on a log axis, clipped to a stated
    window; top row y = share of eligible wallets per log bin (%), bottom row y =
    cumulative share (%). Markers at the rule gate (0.95) and break-even (1.0).
    Cohort sizes differ, so every axis is normalised to its own eligible count.
    """
    apply_theme()
    diagnostics = compute_s1_ratio_diagnostics(snapshot)
    summary = diagnostics["summary"]
    histogram = diagnostics["histogram"]
    ecdf = diagnostics["ecdf"]
    threshold = float(RULE_THRESHOLDS["h1_min_out_in_ratio"])
    lo = S1_RATIO_DISPLAY_LO
    hi = S1_RATIO_DISPLAY_HI

    fig, axes = plt.subplots(2, 4, figsize=(20.0, 9.0), sharex=True)
    axes_arr = np.atleast_2d(axes)
    summary_by = summary.set_index("wallet_class") if not summary.empty else pd.DataFrame()

    for col_idx, cohort in enumerate(COHORT_ORDER):
        hist_axis = axes_arr[0, col_idx]
        ecdf_axis = axes_arr[1, col_idx]
        color = COHORT_COLORS.get(str(cohort), STATUS_COLORS["neutral"])

        if cohort not in summary_by.index:
            hist_axis.text(0.5, 0.5, "No eligible ratio", ha="center", va="center", transform=hist_axis.transAxes)
            hist_axis.set_xscale("log")
            hist_axis.set_xlim(lo, hi)
            continue

        row = summary_by.loc[cohort]
        n_eligible = int(row["n_eligible"])
        hist_axis.set_title(
            f"{str(cohort).title()} (n={format_compact(n_eligible)})",
            loc="left",
            fontsize=10.2,
            color=color,
            fontweight="bold",
        )

        sub = histogram[histogram["wallet_class"] == cohort]
        hist_axis.bar(
            sub["bin_left"],
            sub["share"] * 100.0,
            width=sub["bin_right"] - sub["bin_left"],
            align="edge",
            color=color,
            alpha=0.45,
            edgecolor="white",
        )
        hist_axis.axvline(threshold, color=_RULE_COLOR, linewidth=1.8, linestyle="-")
        hist_axis.axvline(1.0, color=_BREAKEVEN_COLOR, linewidth=1.2, linestyle="--")
        hist_axis.set_xscale("log")
        hist_axis.set_xlim(lo, hi)
        hist_axis.text(
            0.98,
            0.96,
            f"median {float(row['p50']):.2f}\n"
            f"≥{threshold:.2f}: {float(row['share_ge_threshold']):.1%}\n"
            f"=1.0: {float(row['share_eq_1']):.1%}",
            transform=hist_axis.transAxes,
            ha="right",
            va="top",
            fontsize=7.6,
            color=INK_PRIMARY,
            bbox={"boxstyle": "round,pad=0.25", "facecolor": "#FAFBFC", "edgecolor": "#CBD2D9", "linewidth": 0.7},
        )
        if col_idx == 0:
            hist_axis.set_ylabel("Share of cohort per bin (%)", fontsize=8.6)
        hist_axis.yaxis.set_major_locator(MaxNLocator(nbins=5))
        hist_axis.yaxis.set_major_formatter(FuncFormatter(lambda value, _pos: f"{value:.0f}%"))
        hist_axis.tick_params(labelsize=8.0)
        hist_axis.grid(True, alpha=0.25)
        hist_axis.set_axisbelow(True)

        ec = ecdf[ecdf["wallet_class"] == cohort].sort_values("ratio")
        if not ec.empty:
            ecdf_axis.plot(ec["ratio"], ec["probability"] * 100.0, color=color, linewidth=1.9)
        ecdf_axis.axvline(threshold, color=_RULE_COLOR, linewidth=1.8, linestyle="-")
        ecdf_axis.axvline(1.0, color=_BREAKEVEN_COLOR, linewidth=1.2, linestyle="--")
        ecdf_axis.axhline(50.0, color=INK_PRIMARY, linewidth=1.0, linestyle=":")
        ecdf_axis.set_xscale("log")
        ecdf_axis.set_xlim(lo, hi)
        ecdf_axis.set_ylim(0.0, 100.0)
        ecdf_axis.text(
            0.02,
            0.96,
            f"≥{threshold:.2f}: {float(row['share_ge_threshold']):.1%}",
            transform=ecdf_axis.transAxes,
            ha="left",
            va="top",
            fontsize=7.6,
            color=INK_PRIMARY,
        )
        if col_idx == 0:
            ecdf_axis.set_ylabel("Cumulative share (%)", fontsize=8.6)
        ecdf_axis.yaxis.set_major_formatter(FuncFormatter(lambda value, _pos: f"{value:.0f}%"))
        ecdf_axis.tick_params(labelsize=8.0)
        ecdf_axis.grid(True, alpha=0.25)
        ecdf_axis.set_axisbelow(True)
        ecdf_axis.set_xlabel("Out / in USDT volume ratio (log scale)", fontsize=8.2)

    legend_handles = [
        plt.Line2D([0], [0], color=_RULE_COLOR, linewidth=1.8, linestyle="-", label=f"{threshold:.2f} (S1 gate)"),
        plt.Line2D([0], [0], color=_BREAKEVEN_COLOR, linewidth=1.2, linestyle="--", label="1.0 (break-even)"),
        plt.Line2D([0], [0], color=INK_PRIMARY, linewidth=1.0, linestyle=":", label="50% cumulative"),
    ]
    fig.legend(
        handles=legend_handles,
        loc="lower center",
        bbox_to_anchor=(0.5, 0.03),
        ncol=3,
        frameon=False,
        fontsize=8.4,
    )

    eligible_total = int(summary["n_eligible"].sum()) if not summary.empty else 0
    caption = (
        "Ratio = out/in USDT volume, eligible wallets only (both directions > 0). Mass at exactly 1.0 = "
        "pass-through wallets (spend what they receive). Ratio alone does not separate cohorts (licit ≥ illicit "
        "on the ≥0.95 gate); it is a conjunction term, not a discriminator.\n"
        f"Display window clipped to [{lo:g}, {hi:g}]; out-of-window tail shares are in the summary CSV."
    )
    stamp_figure(
        fig,
        title="13. S1 Out/In USDT Volume Ratio by Cohort",
        subtitle=(
            "Per cohort: histogram (top, share of eligible per log bin) and ECDF (bottom, cumulative share). "
            "Every axis is normalised to its own eligible count."
        ),
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=(
            f"eligible {format_compact(eligible_total)} | gate {threshold:.2f} | "
            f"window [{lo:g}, {hi:g}]"
        ),
        is_partial=snapshot.is_partial,
        top=0.86,
        bottom=0.18,
    )
    fig.text(0.04, 0.055, caption, ha="left", va="bottom", fontsize=7.8, color=INK_PRIMARY)
    fig.subplots_adjust(left=0.05, right=0.99, hspace=0.30, wspace=0.20)

    if verbose:
        print(f"[additional:13_s1_out_in_ratio] cohorts={len(summary)} eligible={eligible_total:,}")
    save_figure_and_table(fig, summary, out_path)
    return fig, axes_arr.ravel(), summary
