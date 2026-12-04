"""Lecture 02 Step 4 plots: numerical-numerical relationships and correlation heatmap."""
from __future__ import annotations

import math
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from src.scripts.config import COHORT_ORDER, RULE_THRESHOLDS
from src.scripts.eda._shared.snapshot_io import (
    TransformedSnapshot,
    WalletSample,
    sample_wallets_for_mode,
    weighted_corr_matrix,
    weighted_ols,
    weighted_pearsonr,
    weighted_spearmanr,
)
from src.scripts.eda._shared.style import (
    COHORT_COLORS,
    COHORT_MARKERS,
    DELTA_CMAP,
    INK_PRIMARY,
    STATUS_COLORS,
    apply_theme,
    save_figure_and_table,
    stamp_figure,
)
from src.scripts.eda.bivariate.metrics import BIVARIATE_CORE_FEATURES


def plot_bivariate_num_num_relationships(
    snapshot: TransformedSnapshot,
    *,
    sample: WalletSample | None = None,
    mode: str = "capped",
    seed: int = 42,
    max_per_cohort: int = 12_000,
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 01: Scatter relationships for H2/H4/H6 pairs plus diverging Pearson correlation heatmap."""
    apply_theme()
    cols_needed = [*BIVARIATE_CORE_FEATURES, "trx_tx_count", "out_degree_usdt"]
    wallet_sample = (
        sample
        if sample is not None
        else sample_wallets_for_mode(
            snapshot,
            cols_needed,
            mode=mode,
            seed=seed,
            max_per_cohort=max_per_cohort,
            illicit_census=True,
        )
    )
    frame = wallet_sample.wallets.copy(deep=False)
    frame["_weight"] = wallet_sample.row_weights(frame)
    frame["log1p_trx_tx_count"] = np.log1p(pd.to_numeric(frame["trx_tx_count"], errors="coerce").clip(lower=0))
    frame["log1p_out_degree_usdt"] = np.log1p(pd.to_numeric(frame["out_degree_usdt"], errors="coerce").clip(lower=0))

    fig, axes = plt.subplots(2, 2, figsize=(15.4, 10.2))
    axes_flat = axes.ravel()

    scatter_specs = (
        (
            axes_flat[0],
            "log1p_tx_lifetime_days",
            "burst_ratio_usdt",
            "A. [H2] log1p(Tx Lifetime) vs. USDT 1h Burst Ratio",
            (math.log1p(RULE_THRESHOLDS["h2_lifetime_days"]), RULE_THRESHOLDS["h2_burst_ratio_usdt"]),
        ),
        (
            axes_flat[1],
            "log1p_trx_tx_count",
            "log1p_out_degree_usdt",
            "B. [H4] log1p(TRX Tx Count) vs. log1p(USDT Out-Degree)",
            None,
        ),
        (
            axes_flat[2],
            "log1p_total_tx_count",
            "log1p_cv_delta_t_all",
            "C. [H6] log1p(Total Tx Count) vs. log1p(Inter-Arrival CV)",
            (None, math.log1p(RULE_THRESHOLDS["h6_cv_delta_t"])),
        ),
    )

    pair_rows: list[dict[str, object]] = []
    rng = np.random.default_rng(seed)

    for axis, x_col, y_col, title, guides in scatter_specs:
        valid = frame[["wallet_class", "_weight", x_col, y_col]].dropna()
        for cohort in reversed(COHORT_ORDER):
            csub = valid[valid["wallet_class"] == cohort]
            if csub.empty:
                continue
            if len(csub) > 2500:
                idx = rng.choice(len(csub), size=2500, replace=False)
                csub = csub.iloc[idx]
            axis.scatter(
                csub[x_col],
                csub[y_col],
                s=10 if cohort != "illicit" else 14,
                alpha=0.22 if cohort != "illicit" else 0.45,
                color=COHORT_COLORS[cohort],
                marker=COHORT_MARKERS[cohort],
                edgecolors="none",
                label=cohort,
            )

        if len(valid) >= 3 and valid[x_col].std() > 0 and valid[y_col].std() > 0:
            w_arr = valid["_weight"].to_numpy(dtype=float)
            r_val = weighted_pearsonr(valid[x_col], valid[y_col], w_arr)
            rho_val = weighted_spearmanr(valid[x_col], valid[y_col], w_arr)
            slope, intercept = weighted_ols(valid[x_col], valid[y_col], w_arr)
            x_line = np.linspace(float(valid[x_col].min()), float(valid[x_col].max()), 100)
            axis.plot(x_line, slope * x_line + intercept, color=INK_PRIMARY, linewidth=1.4, linestyle="--", label=f"WLS (r={r_val:+.2f})")
        else:
            r_val, rho_val = float("nan"), float("nan")

        if guides is not None:
            gx, gy = guides
            if gx is not None:
                axis.axvline(gx, color=STATUS_COLORS["error"], linestyle=":", linewidth=1.4)
            if gy is not None:
                axis.axhline(gy, color=STATUS_COLORS["error"], linestyle=":", linewidth=1.4)

        axis.set_title(title, loc="left", fontsize=10.3)
        axis.set_xlabel(x_col)
        axis.set_ylabel(y_col)
        axis.text(
            0.98,
            0.95,
            f"n={len(valid):,} | r={r_val:+.2f} | rho={rho_val:+.2f}\n(correlation != causation)",
            transform=axis.transAxes,
            ha="right",
            va="top",
            fontsize=7.8,
            color=INK_PRIMARY,
            bbox={"boxstyle": "round,pad=0.25", "facecolor": "#FAFBFC", "edgecolor": "#CBD2D9", "linewidth": 0.7},
        )
        axis.legend(loc="lower right", fontsize=7.6, markerscale=1.4)
        pair_rows.append(
            {
                "x_feature": x_col,
                "y_feature": y_col,
                "sample_n": int(len(valid)),
                "pearson_r": float(r_val),
                "spearman_rho": float(rho_val),
            }
        )

    # Panel D: Diverging Pearson correlation heatmap across core H2/H4/H6 features
    ax3 = axes_flat[3]
    corr_cols = list(BIVARIATE_CORE_FEATURES)
    corr_mat = weighted_corr_matrix(frame, corr_cols, frame["_weight"])
    im = ax3.imshow(corr_mat.to_numpy(), cmap=DELTA_CMAP, vmin=-1.0, vmax=1.0, aspect="auto")
    short_names = [col.replace("log1p_", "log:") for col in corr_cols]
    for i in range(len(corr_cols)):
        for j in range(len(corr_cols)):
            val = float(corr_mat.iloc[i, j])
            ax3.text(j, i, f"{val:+.2f}", ha="center", va="center", fontsize=7.4, color=INK_PRIMARY)
    ax3.set_xticks(np.arange(len(corr_cols)))
    ax3.set_xticklabels(short_names, rotation=32, ha="right", fontsize=8.0)
    ax3.set_yticks(np.arange(len(corr_cols)))
    ax3.set_yticklabels(short_names, fontsize=8.0)
    ax3.set_title("D. Pearson Correlation Matrix (Core H2/H4/H6 & Activity)", loc="left", fontsize=10.3)
    ax3.grid(False)
    fig.colorbar(im, ax=ax3, fraction=0.044, pad=0.03, label="Pearson r")

    stamp_figure(
        fig,
        title="01. Bivariate Numerical–Numerical Relationships & Correlation Matrix",
        subtitle="Scatter plots with OLS reference lines, Pearson r & Spearman rho; descriptive only (correlation != causation).",
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=wallet_sample.provenance_text(),
        is_partial=snapshot.is_partial,
        top=0.90,
        bottom=0.07,
    )
    fig.subplots_adjust(hspace=0.36, wspace=0.28)

    summary = pd.DataFrame(pair_rows)
    if verbose:
        print(f"[bivariate:01_num_num_relationships] pairs={len(summary)} {wallet_sample.provenance_text()}")
    save_figure_and_table(fig, summary, out_path)
    return fig, axes_flat, summary
