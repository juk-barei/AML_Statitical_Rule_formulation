"""Rule threshold sensitivity sweep plots for S2, S4, and S6."""
from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from src.scripts.config import COHORT_ORDER, RULE_THRESHOLDS
from src.scripts.eda._shared.snapshot_io import TransformedSnapshot
from src.scripts.eda._shared.style import (
    COHORT_COLORS,
    COHORT_LINESTYLES,
    COHORT_MARKERS,
    STATUS_COLORS,
    apply_theme,
    save_figure_and_table,
    stamp_figure,
)
from src.scripts.eda.additional.metrics import compute_threshold_sweeps


def plot_rule_threshold_sweeps(
    snapshot: TransformedSnapshot,
    *,
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 01: 2x2 threshold sensitivity sweeps across 4 arms for S2, S4, and S6."""
    apply_theme()
    sweeps = compute_threshold_sweeps(snapshot)
    panels = (
        ("h2_lifetime_days", "A. [S2] Lifetime Cutoff (days, with burst >= 0.75)", RULE_THRESHOLDS["h2_lifetime_days"], "Max lifetime (days)"),
        ("h2_burst_ratio_usdt", "B. [S2] USDT 1h Burst Cutoff (with lifetime <= 7d)", RULE_THRESHOLDS["h2_burst_ratio_usdt"], "Min burst ratio"),
        ("h4_jaccard_index", "C. [S4] Jaccard Overlap Cutoff (elig_h4)", RULE_THRESHOLDS["h4_jaccard_index"], "Min Jaccard index"),
        ("h6_cv_delta_t_all", "D. [S6] Inter-Arrival CV Cutoff (all tx)", RULE_THRESHOLDS["h6_cv_delta_t"], "Max CV(delta t)"),
    )

    fig, axes = plt.subplots(2, 2, figsize=(15.4, 9.6))
    axes_flat = axes.ravel()

    for axis, (sweep_name, title, canonical_cutoff, xlabel) in zip(axes_flat, panels, strict=True):
        sub = sweeps[sweeps["sweep_name"] == sweep_name]
        for cohort in COHORT_ORDER:
            csub = sub[sub["wallet_class"] == cohort].sort_values("threshold")
            if csub.empty:
                continue
            axis.plot(
                csub["threshold"],
                csub["pass_rate"] * 100.0,
                color=COHORT_COLORS[cohort],
                linestyle=COHORT_LINESTYLES[cohort],
                marker=COHORT_MARKERS[cohort],
                linewidth=1.8,
                markersize=5.5,
                label=cohort,
            )
        axis.axvline(canonical_cutoff, color=STATUS_COLORS["error"], linestyle=":", linewidth=1.6, label=f"Rule={canonical_cutoff}")
        axis.set_title(title, loc="left", fontsize=10.3)
        axis.set_xlabel(xlabel)
        axis.set_ylabel("Pass rate (% of eligible wallets)")
        axis.legend(loc="best", fontsize=7.8)

    stamp_figure(
        fig,
        title="01. Additional: Phase-1 Rule Threshold Sensitivity Sweeps (S2, S4, S6)",
        subtitle="Full-frame DuckDB pass-rate curves showing how cohort separation behaves around canonical rule cutoffs.",
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=f"Total sweep grid rows: {len(sweeps)} across 4 canonical arms",
        is_partial=snapshot.is_partial,
        top=0.90,
        bottom=0.07,
    )
    fig.subplots_adjust(hspace=0.35, wspace=0.24)

    if verbose:
        print(f"[additional:01_rule_threshold_sweeps] rows={len(sweeps)}")
    save_figure_and_table(fig, sweeps, out_path)
    return fig, axes_flat, sweeps
