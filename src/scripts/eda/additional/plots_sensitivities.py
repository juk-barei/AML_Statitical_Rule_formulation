"""Artifact/dust sensitivities, activity-band stratification, and Phase-1 n-flow plots."""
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
    COHORT_LINESTYLES,
    COHORT_MARKERS,
    ELIGIBILITY_CMAP,
    INK_PRIMARY,
    STATUS_COLORS,
    apply_theme,
    format_compact,
    save_figure_and_table,
    stamp_figure,
)
from src.scripts.eda.additional.metrics import (
    compute_activity_band_stratification,
    compute_trx_and_h4_dust_sensitivities,
    compute_unified_phase1_nflow,
)


def plot_artifact_and_dust_sensitivities(
    snapshot: TransformedSnapshot,
    *,
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 02: TRX 4444/dust eligibility impact (left) and H4 baseline vs no-dust Jaccard (right)."""
    apply_theme()
    sens = compute_trx_and_h4_dust_sensitivities(snapshot)
    trx_df = sens[sens["section"] == "trx_sensitivity"].reset_index(drop=True)
    h4_df = sens[sens["section"] == "h4_dust_sensitivity"].reset_index(drop=True)

    fig, axes = plt.subplots(1, 2, figsize=(15.8, 5.8))
    axes_arr = np.atleast_1d(axes)

    # Panel A: TRX eligibility retention (baseline vs excl_4444 vs nodust)
    ax0 = axes_arr[0]
    x0 = np.arange(len(trx_df))
    w = 0.25
    base_pct = trx_df["n_trx_baseline"] / trx_df["n_cohort"].clip(lower=1) * 100.0
    ex44_pct = trx_df["n_trx_excl_4444"] / trx_df["n_cohort"].clip(lower=1) * 100.0
    nodust_pct = trx_df["n_trx_nodust"] / trx_df["n_cohort"].clip(lower=1) * 100.0
    ax0.bar(x0 - w, base_pct, width=w * 0.92, color=STATUS_COLORS["neutral"], label="Baseline TRX")
    ax0.bar(x0, ex44_pct, width=w * 0.92, color=STATUS_COLORS["retained"], label="Excl. 4444.444444 artifact")
    ax0.bar(x0 + w, nodust_pct, width=w * 0.92, color=STATUS_COLORS["ok"], label="Excl. 1-SUN dust")
    ax0.set_xticks(x0)
    ax0.set_xticklabels(trx_df["wallet_class"], fontsize=8.8, fontweight="bold")
    ax0.set_ylim(0, 112)
    ax0.set_ylabel("Wallets with TRX activity (% of cohort)")
    ax0.set_title("A. TRX Artifact (4444.444444) & 1-SUN Dust Sensitivity", loc="left")
    ax0.grid(axis="x", visible=False)
    ax0.legend(loc="upper right", fontsize=8.0)

    # Panel B: H4 Baseline vs No-Dust TRX Jaccard nonzero & pass rates
    ax1 = axes_arr[1]
    x1 = np.arange(len(h4_df))
    w1 = 0.20
    ax1.bar(x1 - 1.5 * w1, h4_df["pos_rate_baseline"] * 100.0, width=w1 * 0.9, color=STATUS_COLORS["retained"], alpha=0.85, label="P(J>0) baseline")
    ax1.bar(x1 - 0.5 * w1, h4_df["pos_rate_nodust"] * 100.0, width=w1 * 0.9, color=STATUS_COLORS["ok"], alpha=0.90, label="P(J>0) no-dust TRX")
    ax1.bar(x1 + 0.5 * w1, h4_df["pass_rate_baseline"] * 100.0, width=w1 * 0.9, color=STATUS_COLORS["warn"], alpha=0.85, label="P(J>=0.5) baseline")
    ax1.bar(x1 + 1.5 * w1, h4_df["pass_rate_nodust"] * 100.0, width=w1 * 0.9, color=STATUS_COLORS["error"], alpha=0.90, label="P(J>=0.5) no-dust TRX")
    ax1.set_xticks(x1)
    ax1.set_xticklabels(h4_df["wallet_class"], fontsize=8.8, fontweight="bold")
    ax1.set_ylabel("Share of eligible wallets (%)")
    ax1.set_title("B. [H4] Baseline vs. No-Dust TRX Jaccard Sensitivity", loc="left")
    ax1.grid(axis="x", visible=False)
    ax1.legend(loc="upper right", fontsize=7.8)

    stamp_figure(
        fig,
        title="02. Additional: TRX 4444/Dust Artifacts & H4 No-Dust Sensitivity",
        subtitle="Full-frame DuckDB audit testing whether 1-SUN TRX dust or licit 4444.444444 artifacts drive H4/TRX differences.",
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=f"Cohort universe: {int(trx_df['n_cohort'].sum()):,} | H4 no-dust eligible: {int(h4_df['n_elig_nodust'].sum()):,}",
        is_partial=snapshot.is_partial,
        top=0.85,
        bottom=0.13,
    )
    fig.subplots_adjust(wspace=0.24)

    if verbose:
        print(f"[additional:02_artifact_and_dust_sensitivities] rows={len(sens)}")
    save_figure_and_table(fig, sens, out_path)
    return fig, axes_arr, sens


def plot_activity_band_stratification(
    snapshot: TransformedSnapshot,
    *,
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 03: H2 lifetime and H6 CV medians stratified by total-tx activity band."""
    apply_theme()
    strat = compute_activity_band_stratification(snapshot)
    bands = [b for b in sorted(strat["activity_band"].unique()) if b != "01_tx_0_1"]
    band_labels = [b.split("_", 1)[1].replace("_", " ") for b in bands]
    x = np.arange(len(bands))

    fig, axes = plt.subplots(1, 2, figsize=(15.4, 5.6))
    axes_arr = np.atleast_1d(axes)

    for axis, metric_col, title, ylabel in (
        (axes_arr[0], "median_log1p_lifetime", "A. [H2] Median log1p(Tx Lifetime) by Activity Band", "Median log1p(days)"),
        (axes_arr[1], "median_log1p_cv_all", "B. [H6] Median log1p(Inter-Arrival CV) by Activity Band", "Median log1p(CV)"),
    ):
        for cohort in COHORT_ORDER:
            sub = strat[(strat["wallet_class"] == cohort) & (strat["activity_band"].isin(bands))].set_index("activity_band").reindex(bands)
            vals = sub[metric_col].to_numpy(dtype=float)
            axis.plot(
                x,
                vals,
                color=COHORT_COLORS[cohort],
                linestyle=COHORT_LINESTYLES[cohort],
                marker=COHORT_MARKERS[cohort],
                linewidth=2.0,
                markersize=6.2,
                label=cohort,
            )
        axis.set_xticks(x)
        axis.set_xticklabels(band_labels, fontsize=8.6)
        axis.set_xlabel("Total clean tx activity band")
        axis.set_ylabel(ylabel)
        axis.set_title(title, loc="left")
        axis.legend(loc="best", fontsize=8.2)

    stamp_figure(
        fig,
        title="03. Additional: Activity-Band Stratification (Controlling for Sampling-Frame Gap)",
        subtitle="Compares illicit vs. licit within matched tx-count strata (addressing 100 vs. 1 median tx asymmetry).",
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=f"Total wallets stratified: {int(strat['n_wallets'].sum()):,}",
        is_partial=snapshot.is_partial,
        top=0.84,
        bottom=0.14,
    )
    fig.subplots_adjust(wspace=0.24)

    if verbose:
        print(f"[additional:03_activity_band_stratification] rows={len(strat)}")
    save_figure_and_table(fig, strat, out_path)
    return fig, axes_arr, strat


def plot_phase1_nflow_reconciliation(
    snapshot: TransformedSnapshot,
    *,
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 04: Unified Phase-1 n-flow retention matrix across H2, H4, and H6 eligibility gates."""
    apply_theme()
    nflow = compute_unified_phase1_nflow(snapshot)
    gates = sorted(nflow["gate_id"].unique().tolist())
    cohorts = [c for c in COHORT_ORDER if c in set(nflow["wallet_class"])]

    share_mat = (
        nflow.pivot_table(index="gate_id", columns="wallet_class", values="retained_share", aggfunc="first")
        .reindex(index=gates, columns=cohorts)
        .fillna(0.0)
        * 100.0
    )
    cnt_mat = (
        nflow.pivot_table(index="gate_id", columns="wallet_class", values="n_eligible", aggfunc="first")
        .reindex(index=gates, columns=cohorts)
        .fillna(0)
    )

    fig, ax = plt.subplots(figsize=(11.6, 6.2))
    im = ax.imshow(share_mat.to_numpy(), cmap=ELIGIBILITY_CMAP, vmin=0.0, vmax=100.0, aspect="auto")
    for i, gate in enumerate(gates):
        for j, cohort in enumerate(cohorts):
            sh = float(share_mat.loc[gate, cohort])
            cnt = int(cnt_mat.loc[gate, cohort])
            txt_color = "white" if sh > 55.0 else INK_PRIMARY
            ax.text(j, i, f"{sh:.2f}%\n({format_compact(cnt)})", ha="center", va="center", fontsize=8.2, color=txt_color)

    ax.set_xticks(np.arange(len(cohorts)))
    ax.set_xticklabels(cohorts, fontsize=9.2, fontweight="bold")
    ax.set_yticks(np.arange(len(gates)))
    ax.set_yticklabels(gates, fontsize=8.6)
    ax.set_title("Phase-1 Eligibility Retention Share & Exact Denominators (wallet_class × Gate)", loc="left")
    ax.grid(False)
    fig.colorbar(im, ax=ax, fraction=0.042, pad=0.03, label="Retained share of cohort (%)")

    universe = int(nflow[nflow["gate_id"] == "01_universe"]["n_eligible"].sum())
    stamp_figure(
        fig,
        title="04. Additional: Unified Phase-1 n-Flow Reconciliation (H2, H4, H6)",
        subtitle="Exact wallet_class × filter denominators reconciled directly against frozen wallet_features.parquet.",
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=f"Total wallet universe: {universe:,}",
        is_partial=snapshot.is_partial,
        top=0.84,
        bottom=0.11,
    )

    if verbose:
        print(f"[additional:04_phase1_nflow_reconciliation] rows={len(nflow)} universe={universe:,}")
    save_figure_and_table(fig, nflow, out_path)
    return fig, np.array([ax]), nflow
