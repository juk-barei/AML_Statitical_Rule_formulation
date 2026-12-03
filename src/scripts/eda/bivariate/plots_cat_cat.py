"""Lecture 02 Step 6 plots: categorical-categorical rule pass crosstabs, Wilson CIs, and Cramér's V."""
from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from src.scripts.config import COHORT_ORDER
from src.scripts.eda._shared.snapshot_io import TransformedSnapshot
from src.scripts.eda._shared.style import (
    COHORT_COLORS,
    ELIGIBILITY_CMAP,
    INK_PRIMARY,
    STATUS_COLORS,
    apply_theme,
    format_compact,
    save_figure_and_table,
    stamp_figure,
)
from src.scripts.eda.bivariate.metrics import RULE_PASS_SPECS, compute_rule_pass_crosstabs


def plot_bivariate_cat_cat_rule_passes(
    snapshot: TransformedSnapshot,
    *,
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 04: Cohort x Phase-1 rule pass rates (Wilson 95% CIs) and contingency heatmap with Cramér's V."""
    apply_theme()
    ct = compute_rule_pass_crosstabs(snapshot)
    rule_order = [pass_col for _, pass_col, _ in RULE_PASS_SPECS]
    cohorts = [c for c in COHORT_ORDER if c in set(ct["wallet_class"])]

    fig, axes = plt.subplots(1, 2, figsize=(16.4, 6.2))
    axes_arr = np.atleast_1d(axes)

    # Panel A: Grouped rule pass-rate bars with Wilson 95% CI error bars
    ax0 = axes_arr[0]
    x = np.arange(len(rule_order))
    bar_w = 0.80 / max(len(cohorts), 1)
    for idx, cohort in enumerate(cohorts):
        sub = ct[ct["wallet_class"] == cohort].set_index("rule_flag").reindex(rule_order)
        rates = sub["pass_rate"].fillna(0.0).to_numpy() * 100.0
        err_low = (sub["pass_rate"].fillna(0.0) - sub["ci_low"].fillna(0.0)).clip(lower=0).to_numpy() * 100.0
        err_high = (sub["ci_high"].fillna(0.0) - sub["pass_rate"].fillna(0.0)).clip(lower=0).to_numpy() * 100.0
        offset = (idx - (len(cohorts) - 1) / 2.0) * bar_w
        ax0.bar(
            x + offset,
            rates,
            width=bar_w * 0.92,
            color=COHORT_COLORS[cohort],
            alpha=0.90,
            edgecolor="white",
            label=cohort,
        )
        ax0.errorbar(
            x + offset,
            rates,
            yerr=[err_low, err_high],
            fmt="none",
            ecolor=INK_PRIMARY,
            capsize=2.5,
            linewidth=1.0,
        )
    ax0.set_xticks(x)
    ax0.set_xticklabels(rule_order, rotation=20, ha="right", fontsize=8.6)
    ax0.set_ylabel("Rule pass rate (% of eligible wallets, 95% Wilson CI)")
    ax0.set_title("A. Cohort × Rule Pass Rates (H2, H4, H6)", loc="left")
    ax0.grid(axis="x", visible=False)
    ax0.legend(loc="upper right", fontsize=8.2)

    # Panel B: Annotated pass-rate & count heatmap with Cramér's V & sparse-cell flags
    ax1 = axes_arr[1]
    rate_mat = (
        ct.pivot_table(index="rule_flag", columns="wallet_class", values="pass_rate", aggfunc="first")
        .reindex(index=rule_order, columns=cohorts)
        .fillna(0.0)
        * 100.0
    )
    pass_mat = (
        ct.pivot_table(index="rule_flag", columns="wallet_class", values="n_pass", aggfunc="first")
        .reindex(index=rule_order, columns=cohorts)
        .fillna(0)
    )
    elig_mat = (
        ct.pivot_table(index="rule_flag", columns="wallet_class", values="n_eligible", aggfunc="first")
        .reindex(index=rule_order, columns=cohorts)
        .fillna(0)
    )
    im = ax1.imshow(rate_mat.to_numpy(), cmap=ELIGIBILITY_CMAP, vmin=0.0, vmax=max(float(rate_mat.to_numpy().max()), 10.0), aspect="auto")

    row_labels = []
    for i, rule_col in enumerate(rule_order):
        meta_row = ct[ct["rule_flag"] == rule_col].iloc[0]
        sparse_tag = " [SPARSE]" if bool(meta_row["has_sparse_cells"]) else ""
        row_labels.append(f"{rule_col}\n(V={float(meta_row['cramers_v']):.3f}{sparse_tag})")
        for j, cohort in enumerate(cohorts):
            rate_v = float(rate_mat.loc[rule_col, cohort])
            n_p = int(pass_mat.loc[rule_col, cohort])
            n_e = int(elig_mat.loc[rule_col, cohort])
            txt_color = "white" if rate_v > float(rate_mat.to_numpy().max()) * 0.55 else INK_PRIMARY
            ax1.text(
                j,
                i,
                f"{rate_v:.2f}%\n({format_compact(n_p)}/{format_compact(n_e)})",
                ha="center",
                va="center",
                fontsize=7.4,
                color=txt_color,
            )

    ax1.set_xticks(np.arange(len(cohorts)))
    ax1.set_xticklabels(cohorts, fontsize=8.8, fontweight="bold")
    ax1.set_yticks(np.arange(len(rule_order)))
    ax1.set_yticklabels(row_labels, fontsize=8.1)
    ax1.set_title("B. Contingency Pass Matrix & Cramér's V Association", loc="left")
    ax1.grid(False)
    fig.colorbar(im, ax=ax1, fraction=0.044, pad=0.03, label="Pass rate (%)")

    stamp_figure(
        fig,
        title="04. Bivariate Categorical–Categorical: Cohort × Phase-1 Rule Pass Crosstabs",
        subtitle="Full-frame DuckDB contingency counts, Wilson 95% CIs, Pearson chi-square, Cramér's V, and sparse-cell guards.",
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=f"Rules audited: {len(rule_order)} across {len(cohorts)} canonical cohorts",
        is_partial=snapshot.is_partial,
        top=0.85,
        bottom=0.14,
    )
    fig.subplots_adjust(wspace=0.40)

    if verbose:
        print(f"[bivariate:04_cat_cat_rule_passes] rows={len(ct)}")
    save_figure_and_table(fig, ct, out_path)
    return fig, axes_arr, ct
