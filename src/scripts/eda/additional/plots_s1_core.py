"""S1 hold-time figures: distribution histogram and ECDF by cohort and method."""
from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.figure import Figure
from matplotlib.patches import Patch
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

METHODS: tuple[str, ...] = ("prop", "fifo")
METHOD_LABELS = {"prop": "Proportional (primary)", "fifo": "FIFO (sensitivity)"}
# Raw-seconds ticks for the true log x-axis. 3m/15m/1h stay as unlabeled minors.
_TIME_TICKS: tuple[tuple[float, str], ...] = (
    (60.0, "1m"),
    (180.0, "3m"),
    (900.0, "15m"),
    (3600.0, "1h"),
    (21600.0, "6h"),
    (86400.0, "1d"),
    (604800.0, "7d"),
    (2592000.0, "30d"),
    (7776000.0, "90d"),
    (31536000.0, "1y"),
)
_LABELED_TICKS: frozenset[str] = frozenset({"1m", "6h", "1d", "7d", "30d", "90d", "1y"})
_MARKER_COLORS: dict[str, str] = {
    "rule": "#000000",
    "precision": "#6A3D9A",
    "median": "#0B3D91",
    "p95": "#C2185B",
}


def _cohort_summary(frame: pd.DataFrame, cohort: str) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for method in METHODS:
        column = f"avg_hold_time_{method}"
        values = frame.loc[frame["wallet_class"] == cohort, column].dropna()
        if values.empty:
            continue
        arr = values.to_numpy(dtype=float)
        rows.append(
            {
                "method": method,
                "wallet_class": cohort,
                "n_wallets": len(arr),
                "mean_hold_time": float(np.mean(arr)),
                "median_hold_time": float(np.median(arr)),
                "p25": float(np.quantile(arr, 0.25)),
                "p75": float(np.quantile(arr, 0.75)),
                "p95": float(np.quantile(arr, 0.95)),
                "share_le_180": float(np.mean(arr <= RULE_THRESHOLDS["h1_precision_passthrough_sec"])),
                "share_le_900": float(np.mean(arr <= RULE_THRESHOLDS["h1_max_passthrough_sec"])),
                "n_zero_hold": int(
                    frame.loc[(frame["wallet_class"] == cohort) & (frame[column] == 0.0), column].shape[0]
                ),
                "mean_unspent_share": float(
                    frame.loc[frame["wallet_class"] == cohort, "pct_vol_unspent_at_cutoff"].mean()
                ),
            }
        )
    return pd.DataFrame(rows)


def _set_hold_time_ticks(axis) -> None:
    labeled = [(sec, label) for sec, label in _TIME_TICKS if label in _LABELED_TICKS]
    unlabeled = [sec for sec, label in _TIME_TICKS if label not in _LABELED_TICKS]
    axis.set_xticks([sec for sec, _ in labeled])
    axis.set_xticklabels([label for _, label in labeled], rotation=45, ha="right", fontsize=8.0)
    axis.set_xticks(unlabeled, minor=True)
    axis.tick_params(axis="x", which="minor", length=3.0)


def _format_duration(seconds: float) -> str:
    """Format a duration in seconds as a compact human string (45s, 12m, 1.6h, 95d, 1.2y)."""
    if seconds is None or not np.isfinite(seconds) or seconds < 0:
        return "n/a"
    if seconds < 60.0:
        return f"{seconds:.0f}s"
    if seconds < 3600.0:
        return f"{seconds / 60.0:.1f}m"
    if seconds < 86400.0:
        return f"{seconds / 3600.0:.1f}h"
    if seconds < 31536000.0:
        days = seconds / 86400.0
        return f"{days:.0f}d" if days >= 100.0 else f"{days:.1f}d"
    years = seconds / 31536000.0
    return f"{years:.1f}y"


def _count_denominators(frame: pd.DataFrame, column: str = "avg_hold_time_prop") -> tuple[int, int, int]:
    """Return (eligible, matched, positive) wallet counts behind a hold-time frame."""
    eligible = len(frame)
    matched = int(frame[column].notna().sum())
    positive = int((frame[column] > 0.0).sum())
    return eligible, matched, positive


def plot_s1_hold_time_distribution(
    snapshot: TransformedSnapshot,
    *,
    method: str = "prop",
    hold_time_frame: pd.DataFrame | None = None,
    recompute: bool = False,
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 10a/10b: per-wallet average USDT hold-time distribution for one method.

    1×4 grid (four cohorts, shared y). x = hold time (raw seconds, log axis);
    y = share of the cohort per bin (%). Bins align to the labeled time ticks.
    Markers: 15 min (black), 3 min (purple), median (navy), p95 (magenta).
    Zero-second holds are excluded from the bars (noted in the footer).
    """
    if method not in METHODS:
        raise ValueError(f"method must be one of {METHODS}, got {method!r}")
    apply_theme()
    if hold_time_frame is None:
        from src.scripts.eda.additional.hold_time_compute import (
            compute_hold_time_table,
            load_latest_hold_time_frame,
        )

        hold_time_frame = None if recompute else load_latest_hold_time_frame(snapshot, verbose=verbose)
        if hold_time_frame is None:
            if verbose:
                print(f"[additional:10_{method}_s1_hold_time_distribution] recomputing hold-time table")
            hold_time_frame = compute_hold_time_table(snapshot)
    frame = hold_time_frame
    column = f"avg_hold_time_{method}"

    precision = float(RULE_THRESHOLDS["h1_precision_passthrough_sec"])
    rule = float(RULE_THRESHOLDS["h1_max_passthrough_sec"])

    summaries = [
        _cohort_summary(frame, str(cohort))
        for cohort in COHORT_ORDER
        if (frame["wallet_class"] == cohort).any()
    ]
    summary = pd.concat(summaries, ignore_index=True) if summaries else pd.DataFrame()
    if not summary.empty:
        summary = summary[summary["method"] == method].reset_index(drop=True)

    positive_all = frame[column].dropna()
    positive_all = positive_all[positive_all > 0.0].to_numpy(dtype=float)
    if positive_all.size:
        lo = max(1.0, float(np.min(positive_all)) * 0.9)
        hi = max(float(np.max(positive_all)) * 1.05, 31536000.0 * 1.2)
    else:
        lo, hi = 1.0, 31536000.0 * 1.2
    edges = sorted({lo, *[sec for sec, _ in _TIME_TICKS if lo < sec < hi], hi})

    fig, axes = plt.subplots(1, 4, figsize=(19.0, 6.9), sharex=True, sharey=True)
    axes_arr = np.atleast_1d(axes)
    legend_handles = [
        plt.Line2D([0], [0], color=_MARKER_COLORS["rule"], linewidth=1.8, linestyle="-", label="15 min (S1)"),
        plt.Line2D([0], [0], color=_MARKER_COLORS["precision"], linewidth=1.6, linestyle="--", label="3 min (bot tier)"),
        plt.Line2D([0], [0], color=_MARKER_COLORS["median"], linewidth=1.2, linestyle=":", label="median (data)"),
        plt.Line2D([0], [0], color=_MARKER_COLORS["p95"], linewidth=1.2, linestyle="-.", label="p95 (data)"),
    ]

    max_pct = 0.0
    for col_idx, cohort in enumerate(COHORT_ORDER):
        axis = axes_arr[col_idx]
        cohort_frame = frame[frame["wallet_class"] == cohort]
        values = cohort_frame[column].dropna()
        positives = values[values > 0.0].to_numpy(dtype=float)
        color = COHORT_COLORS.get(str(cohort), STATUS_COLORS["neutral"])
        axis.set_title(
            f"{str(cohort).title()} (n={format_compact(positives.size)})",
            loc="left",
            fontsize=10.2,
            color=color,
            fontweight="bold",
        )
        if positives.size == 0:
            axis.text(0.5, 0.5, "No positive holds", ha="center", va="center", transform=axis.transAxes)
            axis.set_xscale("log")
            axis.set_xlim(lo, hi)
            _set_hold_time_ticks(axis)
            continue

        counts, _ = np.histogram(positives, bins=edges)
        share_pct = counts / positives.size * 100.0
        max_pct = max(max_pct, float(share_pct.max()))
        axis.bar(
            edges[:-1],
            share_pct,
            width=np.diff(edges),
            align="edge",
            color=color,
            alpha=0.45,
            edgecolor="white",
        )

        median = float(np.median(values))
        p95 = float(np.quantile(values, 0.95))
        axis.axvline(rule, color=_MARKER_COLORS["rule"], linewidth=1.8, linestyle="-")
        axis.axvline(precision, color=_MARKER_COLORS["precision"], linewidth=1.6, linestyle="--")
        if median > 0.0:
            axis.axvline(median, color=_MARKER_COLORS["median"], linewidth=1.2, linestyle=":")
        if p95 > 0.0:
            axis.axvline(p95, color=_MARKER_COLORS["p95"], linewidth=1.2, linestyle="-.")

        share_rule = float(np.mean(values.to_numpy(dtype=float) <= rule))
        share_precision = float(np.mean(values.to_numpy(dtype=float) <= precision))
        axis.text(
            0.5,
            -0.34,
            f"median {_format_duration(median)} | p95 {_format_duration(p95)}\n"
            f"≤3m {share_precision:.1%} | ≤15m {share_rule:.1%}",
            transform=axis.transAxes,
            ha="center",
            va="top",
            fontsize=7.0,
            color=INK_PRIMARY,
        )
        axis.set_xscale("log")
        axis.set_xlim(lo, hi)
        _set_hold_time_ticks(axis)
        axis.set_xlabel("Hold time (log scale)", fontsize=8.4, labelpad=2.0)
        if col_idx == 0:
            axis.set_ylabel("Share of cohort per bin (%)", fontsize=8.6)
        axis.yaxis.set_major_locator(MaxNLocator(nbins=5))
        axis.yaxis.set_major_formatter(FuncFormatter(lambda value, _pos: f"{value:.0f}%"))
        axis.tick_params(axis="both", labelsize=8.0)
        axis.grid(True, alpha=0.25)
        axis.set_axisbelow(True)

    if max_pct > 0.0:
        axes_arr[0].set_ylim(0.0, max_pct * 1.18)

    tag = "10a" if method == "prop" else "10b"
    eligible_n, matched_n, positive_n = _count_denominators(frame, column)
    stamp_figure(
        fig,
        title=f"{tag}. S1 Holding-Time Distribution — {METHOD_LABELS[method]}",
        subtitle=(
            "x = hold time (log scale); y = share of each cohort per bin. "
            "Average hold time = amount-weighted age of funding per wallet (rule wording)."
        ),
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=(
            f"eligible {format_compact(eligible_n)} | matched {format_compact(matched_n)} | "
            f"positive {format_compact(positive_n)} (bars plotted; zero-hold excluded) | "
            f"markers: 15m={int(rule)}s, 3m={int(precision)}s | "
            "existing h1_pass_15m uses MIN attribution, not this average"
        ),
        is_partial=snapshot.is_partial,
        top=0.85,
        bottom=0.36,
    )
    fig.subplots_adjust(left=0.05, right=0.99, bottom=0.36, wspace=0.16)
    fig.legend(
        handles=legend_handles,
        loc="lower center",
        bbox_to_anchor=(0.5, 0.045),
        ncol=4,
        frameon=False,
        fontsize=8.6,
    )

    if verbose:
        print(f"[additional:{tag}_s1_hold_time_distribution] method={method} rows={len(summary)} wallets={len(frame)}")
    save_figure_and_table(fig, summary, out_path)
    return fig, axes_arr, summary

_ECDF_TICK_SECONDS: tuple[float, ...] = (60.0, 180.0, 900.0, 3600.0, 86400.0)
_ECDF_TICK_LABELS: tuple[str, ...] = ("1m", "3m", "15m", "1h", "1d")


def _ecdf_points(values: pd.Series) -> tuple[np.ndarray, np.ndarray, int, int]:
    """Return (positive x, cumulative share, zero count, n) for an ECDF."""
    arr = values.dropna().to_numpy(dtype=float)
    n = int(arr.size)
    zeros = int(np.sum(arr == 0.0))
    positives = np.sort(arr[arr > 0.0])
    if positives.size == 0:
        return positives, positives, zeros, n
    cumulative = (zeros + np.arange(1, positives.size + 1)) / n
    return positives, cumulative, zeros, n


def _ecdf_summary(frame: pd.DataFrame, cohort: str) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for method in METHODS:
        values = frame.loc[frame["wallet_class"] == cohort, f"avg_hold_time_{method}"].dropna()
        if values.empty:
            continue
        arr = values.to_numpy(dtype=float)
        rows.append(
            {
                "method": method,
                "wallet_class": cohort,
                "n_wallets": int(arr.size),
                "zero_share": float(np.mean(arr == 0.0)),
                "median_hold_time": float(np.median(arr)),
                "p90": float(np.quantile(arr, 0.90)),
                "p95": float(np.quantile(arr, 0.95)),
                "share_le_180": float(np.mean(arr <= RULE_THRESHOLDS["h1_precision_passthrough_sec"])),
                "share_le_900": float(np.mean(arr <= RULE_THRESHOLDS["h1_max_passthrough_sec"])),
            }
        )
    return pd.DataFrame(rows)


def plot_s1_hold_time_ecdf(
    snapshot: TransformedSnapshot,
    *,
    hold_time_frame: pd.DataFrame | None = None,
    recompute: bool = False,
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 11: ECDF of per-wallet average USDT hold time by cohort and method.

    x = hold time (raw seconds, log axis); y = cumulative share of wallets.
    Vertical markers at 3 min (180 s) and 15 min (900 s); the curve height at
    each marker is exactly the share of wallets clearing within that threshold.
    """
    apply_theme()
    if hold_time_frame is None:
        from src.scripts.eda.additional.hold_time_compute import (
            compute_hold_time_table,
            load_latest_hold_time_frame,
        )

        hold_time_frame = None if recompute else load_latest_hold_time_frame(snapshot, verbose=verbose)
        if hold_time_frame is None:
            if verbose:
                print("[additional:11_s1_hold_time_ecdf] recomputing hold-time table")
            hold_time_frame = compute_hold_time_table(snapshot)
    frame = hold_time_frame

    precision = float(RULE_THRESHOLDS["h1_precision_passthrough_sec"])
    rule = float(RULE_THRESHOLDS["h1_max_passthrough_sec"])

    summaries = [
        _ecdf_summary(frame, str(cohort))
        for cohort in COHORT_ORDER
        if (frame["wallet_class"] == cohort).any()
    ]
    summary = pd.concat(summaries, ignore_index=True) if summaries else pd.DataFrame()

    columns = [f"avg_hold_time_{method}" for method in METHODS]
    positive = frame[columns].to_numpy(dtype=float)
    positive = positive[np.isfinite(positive) & (positive > 0.0)]
    if positive.size:
        x_min = max(1.0, float(np.min(positive)) * 0.8)
        x_max = float(np.max(positive)) * 1.25
    else:
        x_min, x_max = 1.0, 86400.0 * 30

    fig, axes = plt.subplots(2, 4, figsize=(19.0, 9.4), sharex=True, sharey=True)
    axes_arr = np.atleast_2d(axes)
    legend_handles = [
        plt.Line2D([0], [0], color=STATUS_COLORS["error"], linewidth=1.8, label="15 min (S1)"),
        plt.Line2D([0], [0], color=STATUS_COLORS["warn"], linewidth=1.6, linestyle="--", label="3 min (bot tier)"),
        plt.Line2D([0], [0], color=INK_PRIMARY, linewidth=1.0, linestyle=":", label="50% share"),
    ]

    for row_idx, method in enumerate(METHODS):
        column = f"avg_hold_time_{method}"
        for col_idx, cohort in enumerate(COHORT_ORDER):
            axis = axes_arr[row_idx, col_idx]
            values = frame.loc[frame["wallet_class"] == cohort, column]
            color = COHORT_COLORS.get(str(cohort), STATUS_COLORS["neutral"])
            axis.set_title(
                f"{str(cohort).title()} — {METHOD_LABELS[method]}",
                loc="left",
                fontsize=9.8,
                color=color,
                fontweight="bold",
            )
            x_vals, cumulative, zeros, n = _ecdf_points(values)
            if x_vals.size == 0:
                axis.text(0.5, 0.5, "No positive holds", ha="center", va="center", transform=axis.transAxes)
                continue

            axis.step(x_vals, cumulative * 100.0, where="post", color=color, linewidth=1.9)
            axis.axvline(rule, color=STATUS_COLORS["error"], linewidth=1.8, linestyle="-")
            axis.axvline(precision, color=STATUS_COLORS["warn"], linewidth=1.6, linestyle="--")
            axis.axhline(50.0, color=INK_PRIMARY, linewidth=1.0, linestyle=":")

            arr = values.dropna().to_numpy(dtype=float)
            share_rule = float(np.mean(arr <= rule))
            share_precision = float(np.mean(arr <= precision))
            median = float(np.median(arr))
            axis.text(
                0.98,
                0.06,
                f"n={format_compact(n)}\n"
                f"≤3m={share_precision:.1%}\n"
                f"≤15m={share_rule:.1%}\n"
                f"median={format_compact(median)}\n"
                f"zero-hold={format_compact(zeros)}",
                transform=axis.transAxes,
                ha="right",
                va="bottom",
                fontsize=6.9,
                color=INK_PRIMARY,
                bbox={"boxstyle": "round,pad=0.22", "facecolor": "#FAFBFC", "edgecolor": "#CBD2D9", "linewidth": 0.6},
            )
            axis.set_xscale("log")
            axis.set_xlim(x_min, x_max)
            axis.set_xticks(_ECDF_TICK_SECONDS)
            axis.set_xticklabels(_ECDF_TICK_LABELS)
            axis.set_ylim(0.0, 100.0)
            axis.set_yticks([0, 25, 50, 75, 100])
            axis.tick_params(axis="x", labelrotation=0, labelsize=8.0)
            axis.set_xlabel("Hold time (log scale)", fontsize=8.2)
            if col_idx == 0:
                axis.set_ylabel("Cumulative share of wallets (%)", fontsize=8.4)
            axis.grid(True, alpha=0.28)
            axis.set_axisbelow(True)

    eligible_n, matched_n, positive_n = _count_denominators(frame)
    stamp_figure(
        fig,
        title="11. S1 Holding-Time ECDF — Share of Wallets Clearing by Time",
        subtitle=(
            "Empirical CDF of per-wallet average hold time (rule wording). Read the curve height at the "
            "3 min / 15 min lines to get the share clearing within that threshold. USDT only; matched wallets."
        ),
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=(
            f"eligible {format_compact(eligible_n)} | matched {format_compact(matched_n)} | "
            f"positive {format_compact(positive_n)} (ECDF uses matched, incl. zero-hold) | "
            f"markers: 3m={int(precision)}s, 15m={int(rule)}s, 50% dotted | "
            "existing h1_pass_15m uses MIN attribution, not this average"
        ),
        is_partial=snapshot.is_partial,
        top=0.88,
        bottom=0.13,
    )
    fig.subplots_adjust(left=0.05, right=0.99, hspace=0.30, wspace=0.16)
    fig.legend(
        handles=legend_handles,
        loc="lower center",
        bbox_to_anchor=(0.5, 0.055),
        ncol=3,
        frameon=False,
        fontsize=8.6,
    )

    if verbose:
        print(f"[additional:11_s1_hold_time_ecdf] rows={len(summary)} wallets={len(frame)}")
    save_figure_and_table(fig, summary, out_path)
    return fig, axes_arr, summary


_ELIGIBILITY_STAGES: tuple[tuple[str, str], ...] = (
    ("total", "Total"),
    ("eligible", "Eligible\n(USDT in & out)"),
    ("matched", "Matched\n(>=1 out)"),
    ("positive", "Positive hold"),
)


def plot_s1_hold_time_eligibility(
    snapshot: TransformedSnapshot,
    *,
    hold_time_frame: pd.DataFrame | None = None,
    recompute: bool = False,
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 12: S1 hold-time eligibility n-flow by cohort.

    Panel A (one per cohort) is a linear funnel ``total -> eligible -> matched
    -> positive`` drawn as a share of that cohort's own total (0-100%), so the
    wallets lost at each step are visible and the four cohorts remain comparable
    despite wildly different absolute sizes. Panel B is a sorted two-bar chart
    of ``% eligible`` vs ``% positive`` of total, exposing how differently each
    cohort is selected. Every percentage is of the cohort total.
    """
    apply_theme()
    if hold_time_frame is None:
        from src.scripts.eda.additional.hold_time_compute import (
            compute_hold_time_table,
            load_latest_hold_time_frame,
        )

        hold_time_frame = None if recompute else load_latest_hold_time_frame(snapshot, verbose=verbose)
        if hold_time_frame is None:
            if verbose:
                print("[additional:12_s1_hold_time_eligibility] recomputing hold-time table")
            hold_time_frame = compute_hold_time_table(snapshot)
    frame = hold_time_frame

    from src.scripts.eda.additional.hold_time_compute import (
        compute_hold_time_eligibility,
    )

    funnel = compute_hold_time_eligibility(snapshot, frame)

    fig = plt.figure(figsize=(22.0, 7.2))
    grid = fig.add_gridspec(1, 5, width_ratios=[1.0, 1.0, 1.0, 1.0, 1.45], wspace=0.55)
    axes = [fig.add_subplot(grid[0, idx]) for idx in range(4)]
    rate_axis = fig.add_subplot(grid[0, 4])

    y_positions = np.arange(len(_ELIGIBILITY_STAGES))[::-1]
    for axis, cohort in zip(axes, COHORT_ORDER, strict=True):
        row = funnel.loc[funnel["wallet_class"] == cohort]
        color = COHORT_COLORS.get(str(cohort), STATUS_COLORS["neutral"])
        axis.set_title(str(cohort).title(), loc="left", fontsize=11.0, color=color, fontweight="bold")
        if row.empty:
            axis.text(0.5, 0.5, "No data", ha="center", va="center", transform=axis.transAxes)
            continue
        row = row.iloc[0]
        total = int(row["total"])
        values = [int(row[key]) for key, _ in _ELIGIBILITY_STAGES]
        shares = [min(value / total * 100.0, 100.0) if total else 0.0 for value in values]
        axis.barh(y_positions, shares, height=0.62, color=color, alpha=0.75, edgecolor="white")
        for position, value, share in zip(y_positions, values, shares, strict=True):
            label = f"{format_compact(value)} ({share:.1f}% of total)"
            if share >= 45.0:
                axis.text(share - 1.5, position, label, va="center", ha="right", fontsize=7.2, color="white", fontweight="bold")
            else:
                axis.text(share + 1.5, position, label, va="center", ha="left", fontsize=7.2, color=INK_PRIMARY)
        stage_labels = [
            "Total",
            "Eligible\n(USDT in & out)",
            f"Matched\n(-{format_compact(int(row['unmatched']))} unmatched)",
            f"Positive\n(-{format_compact(int(row['zero_hold']))} zero-hold)",
        ]
        axis.set_yticks(y_positions)
        axis.set_yticklabels(stage_labels, fontsize=7.2)
        axis.set_xlim(0.0, 120.0)
        axis.set_xticks([0.0, 25.0, 50.0, 75.0, 100.0])
        axis.set_xlabel("% of cohort total (linear)", fontsize=8.0)
        axis.grid(axis="x", alpha=0.28)
        axis.set_axisbelow(True)

    rate = funnel.copy()
    totals = rate["total"].where(rate["total"] > 0)
    rate["pct_eligible"] = (rate["eligible"] / totals * 100.0).clip(upper=100.0)
    rate["pct_positive"] = (rate["positive"] / totals * 100.0).clip(upper=100.0)
    rate = rate.sort_values("pct_eligible", ascending=True).reset_index(drop=True)
    rate_y = np.arange(len(rate))
    bar_h = 0.38
    rate_colors = [COHORT_COLORS.get(str(cohort), STATUS_COLORS["neutral"]) for cohort in rate["wallet_class"]]
    rate_axis.barh(rate_y + bar_h / 2, rate["pct_eligible"], height=bar_h, color=rate_colors, alpha=0.88, edgecolor="white")
    rate_axis.barh(rate_y - bar_h / 2, rate["pct_positive"], height=bar_h, color=rate_colors, alpha=0.42, edgecolor="white")
    for idx, rate_row in rate.iterrows():
        rate_axis.text(
            min(rate_row["pct_eligible"] + 1.5, 125.0),
            idx + bar_h / 2,
            f"{rate_row['pct_eligible']:.1f}% ({format_compact(int(rate_row['eligible']))})",
            va="center",
            ha="left",
            fontsize=7.0,
            color=INK_PRIMARY,
        )
        rate_axis.text(
            min(rate_row["pct_positive"] + 1.5, 125.0),
            idx - bar_h / 2,
            f"{rate_row['pct_positive']:.1f}% ({format_compact(int(rate_row['positive']))})",
            va="center",
            ha="left",
            fontsize=7.0,
            color=INK_PRIMARY,
        )
    rate_axis.set_yticks(rate_y)
    rate_axis.set_yticklabels([str(cohort).title() for cohort in rate["wallet_class"]], fontsize=8.4)
    rate_axis.set_xlim(0.0, 130.0)
    rate_axis.set_xticks([0.0, 25.0, 50.0, 75.0, 100.0])
    rate_axis.set_xlabel("% of cohort total (linear)", fontsize=8.0)
    rate_axis.set_title("Selection: % eligible vs % positive", loc="left", fontsize=10.5, color=INK_PRIMARY, fontweight="bold")
    rate_axis.grid(axis="x", alpha=0.28)
    rate_axis.set_axisbelow(True)
    rate_axis.legend(
        handles=[
            Patch(facecolor=INK_PRIMARY, alpha=0.88, label="% eligible of total"),
            Patch(facecolor=INK_PRIMARY, alpha=0.42, label="% positive of total (plotted)"),
        ],
        loc="lower right",
        frameon=False,
        fontsize=7.6,
    )

    eligible_total = int(funnel["eligible"].sum())
    caption = (
        "Bars are % of each cohort's own total; each stage label states the wallets lost "
        "(-unmatched, -zero-hold). Figures 10-11 plot the positive subset, not the eligible set.\n"
        "Eligible rate differs sharply (illicit 81.5%, suspicious 5.7%, unlabeled 1.3%, licit 1.0%): "
        "the cohorts are differently selected, so their hold-time distributions are not comparable samples."
    )
    stamp_figure(
        fig,
        title="12. S1 Hold-Time Eligibility n-Flow",
        subtitle=(
            "How each cohort's hold-time n is obtained: total cohort -> both USDT directions -> at least one "
            "matched out -> positive hold. Left: linear funnel as % of cohort total. Right: sorted selection rate."
        ),
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=(
            f"eligible {format_compact(eligible_total)} | "
            f"matched {format_compact(int(funnel['matched'].sum()))} | "
            f"positive {format_compact(int(funnel['positive'].sum()))} (plotted) | "
            f"total {format_compact(int(funnel['total'].sum()))}"
        ),
        is_partial=snapshot.is_partial,
        top=0.82,
        bottom=0.22,
    )
    fig.text(0.04, 0.075, caption, ha="left", va="bottom", fontsize=8.0, color=INK_PRIMARY)
    fig.subplots_adjust(left=0.04, right=0.99)

    if verbose:
        print(f"[additional:12_s1_hold_time_eligibility] cohorts={len(funnel)} eligible={eligible_total:,}")
    save_figure_and_table(fig, funnel, out_path)
    return fig, np.asarray(axes), funnel
