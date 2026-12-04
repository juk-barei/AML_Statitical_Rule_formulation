"""Lecture 02 Step 7 exploratory multivariate preview plots (strictly non-inferential; no PCA/clustering)."""
from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.figure import Figure
from scipy.stats import gaussian_kde

from src.scripts.config import COHORT_ORDER
from src.scripts.eda._shared.snapshot_io import (
    TransformedSnapshot,
    WalletSample,
    sample_wallets_for_mode,
    weighted_spearmanr,
)
from src.scripts.eda._shared.style import (
    COHORT_COLORS,
    COHORT_LINESTYLES,
    COHORT_MARKERS,
    DELTA_CMAP,
    INK_PRIMARY,
    apply_theme,
    save_figure_and_table,
    stamp_figure,
)

MULTIVARIATE_FEATURES: tuple[str, ...] = (
    "log1p_tx_lifetime_days",
    "burst_ratio_usdt",
    "jaccard_index",
    "log1p_cv_delta_t_all",
    "log1p_usdt_volume",
)

SHORT_LABELS: dict[str, str] = {
    "log1p_tx_lifetime_days": "log(Lifetime)",
    "burst_ratio_usdt": "Burst Ratio",
    "jaccard_index": "Jaccard (H4)",
    "log1p_cv_delta_t_all": "log(CV all)",
    "log1p_usdt_volume": "log(USDT vol)",
}


def plot_multivariate_pair_grid(
    snapshot: TransformedSnapshot,
    *,
    sample: WalletSample | None = None,
    mode: str = "capped",
    seed: int = 42,
    max_per_cohort: int = 10_000,
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 01: 5x5 color-coded exploratory pair plot (KDE diagonal + cohort scatter + Spearman rho)."""
    apply_theme()
    wallet_sample = (
        sample
        if sample is not None
        else sample_wallets_for_mode(
            snapshot,
            list(MULTIVARIATE_FEATURES),
            mode=mode,
            seed=seed,
            max_per_cohort=max_per_cohort,
            illicit_census=True,
        )
    )
    frame = wallet_sample.wallets.copy(deep=False)
    frame["_weight"] = wallet_sample.row_weights(frame)
    rng = np.random.default_rng(seed)
    n_feat = len(MULTIVARIATE_FEATURES)

    fig, axes = plt.subplots(n_feat, n_feat, figsize=(15.5, 14.5))
    corr_rows: list[dict[str, object]] = []

    for i, y_col in enumerate(MULTIVARIATE_FEATURES):
        for j, x_col in enumerate(MULTIVARIATE_FEATURES):
            ax = axes[i, j]
            if i == j:
                all_vals = pd.to_numeric(frame[x_col], errors="coerce").dropna().to_numpy()
                if all_vals.size > 1:
                    x_grid = np.linspace(float(np.min(all_vals)), float(np.max(all_vals)), 160)
                    for cohort in COHORT_ORDER:
                        vals = pd.to_numeric(frame.loc[frame["wallet_class"] == cohort, x_col], errors="coerce").dropna().to_numpy()
                        if vals.size >= 10 and np.std(vals) > 1e-9:
                            try:
                                ax.plot(
                                    x_grid,
                                    gaussian_kde(vals)(x_grid),
                                    color=COHORT_COLORS[cohort],
                                    linestyle=COHORT_LINESTYLES[cohort],
                                    linewidth=1.4,
                                    label=cohort if i == 0 else None,
                                )
                            except np.linalg.LinAlgError:
                                pass
                ax.set_yticks([])
                if i == 0:
                    ax.legend(loc="upper right", fontsize=6.8)
            else:
                valid = frame[["wallet_class", "_weight", x_col, y_col]].dropna()
                for cohort in reversed(COHORT_ORDER):
                    csub = valid[valid["wallet_class"] == cohort]
                    if csub.empty:
                        continue
                    if len(csub) > 800:
                        idx = rng.choice(len(csub), size=800, replace=False)
                        csub = csub.iloc[idx]
                    ax.scatter(
                        csub[x_col],
                        csub[y_col],
                        s=6 if cohort != "illicit" else 9,
                        alpha=0.20 if cohort != "illicit" else 0.40,
                        color=COHORT_COLORS[cohort],
                        edgecolors="none",
                    )
                if len(valid) >= 3 and valid[x_col].std() > 0 and valid[y_col].std() > 0:
                    rho = weighted_spearmanr(valid[x_col], valid[y_col], valid["_weight"])
                    ax.text(
                        0.96,
                        0.94,
                        f"rho={rho:+.2f}",
                        transform=ax.transAxes,
                        ha="right",
                        va="top",
                        fontsize=7.2,
                        color=INK_PRIMARY,
                        bbox={"boxstyle": "round,pad=0.18", "facecolor": "#FFFFFF", "alpha": 0.85, "edgecolor": "#CBD2D9"},
                    )
                    if i > j:
                        corr_rows.append(
                            {"feature_x": x_col, "feature_y": y_col, "sample_n": int(len(valid)), "spearman_rho": float(rho)}
                        )

            if i == n_feat - 1:
                ax.set_xlabel(SHORT_LABELS[x_col], fontsize=8.4)
            else:
                ax.set_xticklabels([])
            if j == 0:
                ax.set_ylabel(SHORT_LABELS[y_col], fontsize=8.4)
            else:
                ax.set_yticklabels([])

    stamp_figure(
        fig,
        title="01. Multivariate Exploratory Pair Plot (H2, H4, H6 & USDT Volume)",
        subtitle="Strictly exploratory & non-inferential preview across 4 canonical arms (excludes PCA, LDA, and clustering).",
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=wallet_sample.provenance_text(),
        is_partial=snapshot.is_partial,
        top=0.92,
        bottom=0.05,
    )
    fig.subplots_adjust(hspace=0.12, wspace=0.12)

    summary = pd.DataFrame(corr_rows)
    if verbose:
        print(f"[multivariate:01_pair_grid] pairs={len(summary)} {wallet_sample.provenance_text()}")
    save_figure_and_table(fig, summary, out_path)
    return fig, axes, summary


def plot_multivariate_bubble_and_corr_diff(
    snapshot: TransformedSnapshot,
    *,
    sample: WalletSample | None = None,
    mode: str = "capped",
    seed: int = 42,
    max_per_cohort: int = 10_000,
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 02: Bubble scatter (H2 lifetime x H6 CV sized by USDT volume) + illicit-vs-licit correlation delta."""
    apply_theme()
    wallet_sample = (
        sample
        if sample is not None
        else sample_wallets_for_mode(
            snapshot,
            list(MULTIVARIATE_FEATURES),
            mode=mode,
            seed=seed,
            max_per_cohort=max_per_cohort,
            illicit_census=True,
        )
    )
    frame = wallet_sample.wallets
    rng = np.random.default_rng(seed)

    fig, axes = plt.subplots(1, 2, figsize=(16.0, 6.2))
    axes_arr = np.atleast_1d(axes)

    # Panel A: Bubble scatter (x = log1p_tx_lifetime_days, y = log1p_cv_delta_t_all, size = log1p_usdt_volume)
    ax0 = axes_arr[0]
    bub = frame[["wallet_class", "log1p_tx_lifetime_days", "log1p_cv_delta_t_all", "log1p_usdt_volume"]].dropna()
    vol_max = max(float(bub["log1p_usdt_volume"].max()), 1.0) if not bub.empty else 1.0
    for cohort in reversed(COHORT_ORDER):
        csub = bub[bub["wallet_class"] == cohort]
        if csub.empty:
            continue
        if len(csub) > 1200:
            idx = rng.choice(len(csub), size=1200, replace=False)
            csub = csub.iloc[idx]
        sizes = 10.0 + 70.0 * (csub["log1p_usdt_volume"].clip(lower=0) / vol_max)
        ax0.scatter(
            csub["log1p_tx_lifetime_days"],
            csub["log1p_cv_delta_t_all"],
            s=sizes,
            alpha=0.25 if cohort != "illicit" else 0.45,
            color=COHORT_COLORS[cohort],
            marker=COHORT_MARKERS[cohort],
            edgecolors="none",
            label=cohort,
        )
    ax0.set_xlabel("log1p(Tx Lifetime days) [H2]")
    ax0.set_ylabel("log1p(Inter-Arrival CV, all tx) [H6]")
    ax0.set_title("A. Bubble Preview: Lifetime × CV (Size = log1p USDT Vol)", loc="left")
    ax0.legend(loc="upper right", fontsize=8.0, markerscale=1.1)

    # Panel B: Correlation structure delta (illicit Pearson r minus licit Pearson r)
    ax1 = axes_arr[1]
    cols = list(MULTIVARIATE_FEATURES)
    illicit_corr = frame.loc[frame["wallet_class"] == "illicit", cols].corr(method="pearson").fillna(0.0)
    licit_corr = frame.loc[frame["wallet_class"] == "licit", cols].corr(method="pearson").fillna(0.0)
    delta_corr = illicit_corr - licit_corr

    im = ax1.imshow(delta_corr.to_numpy(), cmap=DELTA_CMAP, vmin=-1.0, vmax=1.0, aspect="auto")
    short = [SHORT_LABELS[c] for c in cols]
    diff_rows: list[dict[str, object]] = []
    for i, c_i in enumerate(cols):
        for j, c_j in enumerate(cols):
            val = float(delta_corr.iloc[i, j])
            ax1.text(j, i, f"{val:+.2f}", ha="center", va="center", fontsize=8.0, color=INK_PRIMARY)
            if i < j:
                diff_rows.append(
                    {
                        "feature_a": c_i,
                        "feature_b": c_j,
                        "illicit_r": float(illicit_corr.iloc[i, j]),
                        "licit_r": float(licit_corr.iloc[i, j]),
                        "delta_r_illicit_minus_licit": val,
                    }
                )
    ax1.set_xticks(np.arange(len(cols)))
    ax1.set_xticklabels(short, rotation=28, ha="right", fontsize=8.4)
    ax1.set_yticks(np.arange(len(cols)))
    ax1.set_yticklabels(short, fontsize=8.4)
    ax1.set_title("B. Correlation Shift: r(illicit) − r(licit)", loc="left")
    ax1.grid(False)
    fig.colorbar(im, ax=ax1, fraction=0.044, pad=0.03, label="Delta Pearson r")

    stamp_figure(
        fig,
        title="02. Multivariate Bubble Interaction & Illicit-vs-Licit Correlation Shift",
        subtitle="Exploratory joint structure across H2, H4, H6 & USDT volume; descriptive only (no PCA/clustering).",
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=wallet_sample.provenance_text(),
        is_partial=snapshot.is_partial,
        top=0.85,
        bottom=0.14,
    )
    fig.subplots_adjust(wspace=0.30)

    summary = pd.DataFrame(diff_rows)
    if verbose:
        print(f"[multivariate:02_bubble_and_corr_diff] pairs={len(summary)} {wallet_sample.provenance_text()}")
    save_figure_and_table(fig, summary, out_path)
    return fig, axes_arr, summary
