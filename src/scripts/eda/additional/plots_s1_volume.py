"""Per-cohort S1 volume diagnostics: zero/positive composition and wallet-percentile volume curve."""
from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.figure import Figure
from matplotlib.patches import Patch

from src.scripts.config import COHORT_ORDER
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
    compute_s1_volume_diagnostics,
    compute_s1_volume_rank_curve,
)

S1_VOLUME_PANELS: tuple[tuple[str, str], ...] = (
    ("in_vol", "A. USDT Inflow Volume"),
    ("out_vol", "B. USDT Outflow Volume"),
)


def _segment_text(ax, x: float, y: float, text: str, *, inside: bool, color: str) -> None:
    if inside:
        ax.text(
            x,
            y,
            text,
            ha="center",
            va="center",
            fontsize=7.4,
            color=color,
            fontweight="bold",
        )
    else:
        ax.text(
            x,
            y,
            text,
            ha="left",
            va="center",
            fontsize=7.0,
            color=INK_PRIMARY,
        )


def plot_s1_volume_composition(
    snapshot: TransformedSnapshot,
    *,
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 08: vertical 100% stacked zero/positive bars for in/out volume by cohort."""
    apply_theme()
    diagnostics = compute_s1_volume_diagnostics(snapshot)
    composition = diagnostics["composition"]

    fig, axes = plt.subplots(1, 2, figsize=(15.2, 6.4))
    axes_arr = np.atleast_1d(axes)

    for axis, (feature, title) in zip(axes_arr, S1_VOLUME_PANELS, strict=True):
        sub = (
            composition[composition["feature"] == feature]
            .set_index("wallet_class")
            .reindex(list(COHORT_ORDER))
        )
        x = np.arange(len(sub))
        zero = (sub["zero_share"].fillna(0.0) * 100.0).to_numpy(dtype=float)
        positive = (sub["positive_share"].fillna(0.0) * 100.0).to_numpy(dtype=float)
        colors = [COHORT_COLORS.get(str(cohort), STATUS_COLORS["neutral"]) for cohort in sub.index]

        axis.bar(
            x,
            zero,
            width=0.62,
            color=STATUS_COLORS["neutral"],
            edgecolor="white",
            linewidth=1.0,
        )
        axis.bar(
            x,
            positive,
            bottom=zero,
            width=0.62,
            color=colors,
            edgecolor="white",
            linewidth=1.0,
        )

        for idx, cohort in enumerate(sub.index):
            row = sub.loc[cohort]
            axis.text(
                x[idx],
                102.0,
                f"n={format_compact(int(row['n_wallets']))}",
                ha="center",
                va="bottom",
                fontsize=7.6,
                color=INK_PRIMARY,
                fontweight="bold",
            )
            zero_pct = float(zero[idx])
            positive_pct = float(positive[idx])
            zero_label = f"{zero_pct:.1f}%\n({format_compact(int(row['n_null'] + row['n_zero']))})"
            positive_label = f"{positive_pct:.1f}%\n({format_compact(int(row['n_positive']))})"
            if zero_pct >= 4.0:
                _segment_text(
                    axis,
                    float(x[idx]),
                    zero_pct / 2.0,
                    zero_label,
                    inside=True,
                    color="white",
                )
            else:
                _segment_text(
                    axis,
                    float(x[idx]) + 0.34,
                    zero_pct / 2.0,
                    zero_label.replace("\n", " "),
                    inside=False,
                    color=INK_PRIMARY,
                )
            if positive_pct >= 4.0:
                _segment_text(
                    axis,
                    float(x[idx]),
                    zero_pct + positive_pct / 2.0,
                    positive_label,
                    inside=True,
                    color="white",
                )
            else:
                _segment_text(
                    axis,
                    float(x[idx]) + 0.34,
                    zero_pct + positive_pct / 2.0,
                    positive_label.replace("\n", " "),
                    inside=False,
                    color=INK_PRIMARY,
                )

        axis.set_ylim(0.0, 110.0)
        axis.set_yticks([0, 25, 50, 75, 100])
        axis.set_ylabel("Share of cohort (%)", fontsize=9.0)
        axis.set_xticks(x)
        axis.set_xticklabels(list(sub.index), fontsize=9.2, fontweight="bold")
        axis.set_title(title, loc="left", fontsize=10.5)
        axis.grid(axis="y", alpha=0.30)
        axis.set_axisbelow(True)

    handles = [Patch(facecolor=STATUS_COLORS["neutral"], label="0 / no valid USDT flow")]
    handles.extend(
        Patch(facecolor=COHORT_COLORS.get(cohort, STATUS_COLORS["neutral"]), label=cohort)
        for cohort in COHORT_ORDER
    )
    fig.legend(
        handles=handles,
        loc="lower center",
        bbox_to_anchor=(0.5, 0.065),
        ncol=5,
        frameon=False,
        fontsize=7.6,
    )

    total_wallets = (
        int(composition.loc[composition["feature"] == "in_vol", "n_wallets"].sum())
        if not composition.empty
        else 0
    )
    null_in = int(
        composition.loc[composition["feature"] == "in_vol", "n_null"].sum()
    ) if not composition.empty else 0
    null_out = int(
        composition.loc[composition["feature"] == "out_vol", "n_null"].sum()
    ) if not composition.empty else 0
    denominator_text = (
        f"Full-frame wallets: {total_wallets:,} | n_null in_vol={null_in:,}, out_vol={null_out:,} "
        f"| lie_factor_bar=1.00 (zero baseline)"
    )
    stamp_figure(
        fig,
        title="08. S1 Volume Composition — Zero vs Positive by Cohort",
        subtitle="Full-frame wallet_features; NULL means no valid USDT flow in that direction. 100% stacked vertical bars.",
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=denominator_text,
        is_partial=snapshot.is_partial,
        top=0.88,
        bottom=0.19,
    )
    fig.subplots_adjust(wspace=0.18)

    if verbose:
        print(f"[additional:08_s1_volume_composition] rows={len(composition)}")
    save_figure_and_table(fig, composition, out_path)
    return fig, axes_arr, composition


def plot_s1_volume_wallet_rank_curve(
    snapshot: TransformedSnapshot,
    *,
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 09: per-wallet USDT volume by wallet percentile within each cohort."""
    apply_theme()
    curve = compute_s1_volume_rank_curve(snapshot)

    fig, axes = plt.subplots(2, 4, figsize=(18.0, 9.0), sharey=True)
    axes_arr = np.atleast_2d(axes)
    feature_labels = {"in_vol": "USDT inflow", "out_vol": "USDT outflow"}

    for row_idx, feature in enumerate(("in_vol", "out_vol")):
        feature_curve = curve[curve["feature"] == feature] if not curve.empty else curve
        for col_idx, cohort in enumerate(COHORT_ORDER):
            axis = axes_arr[row_idx, col_idx]
            title_color = COHORT_COLORS.get(cohort, STATUS_COLORS["neutral"])
            axis.set_title(
                f"{feature_labels[feature]} — {cohort}",
                loc="left",
                fontsize=9.7,
                color=title_color,
                fontweight="bold",
            )

            sub = (
                feature_curve[feature_curve["wallet_class"] == cohort].sort_values("percentile")
                if not feature_curve.empty
                else feature_curve
            )
            if sub.empty:
                axis.text(0.5, 0.5, "No positive values", ha="center", va="center", transform=axis.transAxes)
                axis.set_xticks([])
                axis.set_yticks([])
                continue

            x_values = sub["percentile"].to_numpy(dtype=float) * 100.0
            y_values = sub["volume"].to_numpy(dtype=float)
            axis.plot(
                x_values,
                y_values,
                color=title_color,
                linewidth=1.7,
                marker="o",
                markersize=2.0,
                markevery=max(1, len(sub) // 25),
            )
            axis.set_yscale("log")
            axis.set_xlim(0.0, 100.0)
            axis.set_xticks([0, 25, 50, 75, 100])
            axis.grid(True, alpha=0.28)
            axis.set_axisbelow(True)

            first = sub.iloc[0]
            axis.text(
                0.98,
                0.94,
                f"n_pos={format_compact(int(first['n_positive']))}\n"
                f"median={format_compact(float(first['positive_median']))}\n"
                f"p90={format_compact(float(first['positive_p90']))}\n"
                f"max={format_compact(float(first['positive_max']))}",
                transform=axis.transAxes,
                ha="right",
                va="top",
                fontsize=6.9,
                color=INK_PRIMARY,
                bbox={"boxstyle": "round,pad=0.22", "facecolor": "#FAFBFC", "edgecolor": "#CBD2D9", "linewidth": 0.6},
            )

            if col_idx == 0:
                axis.set_ylabel("USDT volume per wallet (log scale)", fontsize=8.8)
            if row_idx == 1:
                axis.set_xlabel("Wallet percentile within cohort (%)", fontsize=8.4)

    stamp_figure(
        fig,
        title="09. S1 Wallet-Percentile USDT Volume Curve by Cohort",
        subtitle=(
            "Positive-volume wallets only, sorted from smallest to largest volume; "
            "y-axis is USDT volume on a log scale. Zero/no-flow wallets are shown in figure 08."
        ),
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=(
            "x=wallet percentile within cohort | y=USDT volume per wallet (log scale) "
            "| zero/no-flow excluded"
        ),
        is_partial=snapshot.is_partial,
        top=0.88,
        bottom=0.10,
    )
    fig.subplots_adjust(left=0.055, right=0.99, hspace=0.34, wspace=0.18)

    if verbose:
        print(f"[additional:09_s1_volume_wallet_rank_curve] rows={len(curve)}")
    save_figure_and_table(fig, curve, out_path)
    return fig, axes_arr, curve
