"""Lecture 02 Step 5 plots: 4-arm numerical-categorical comparisons, H4 hurdle, and nested hops."""
from __future__ import annotations

import math
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.figure import Figure
from scipy.stats import gaussian_kde

from src.scripts.config import COHORT_ORDER, HOP_LEVELS, RULE_THRESHOLDS
from src.scripts.eda._shared.snapshot_io import (
    TransformedSnapshot,
    WalletSample,
    sample_wallets_for_mode,
)
from src.scripts.eda._shared.style import (
    COHORT_COLORS,
    COHORT_LINESTYLES,
    COHORT_MARKERS,
    HOP_COLORS,
    INK_PRIMARY,
    STATUS_COLORS,
    apply_theme,
    format_compact,
    save_figure_and_table,
    stamp_figure,
)
from src.scripts.eda.bivariate.metrics import (
    compute_group_numeric_summary,
    compute_h4_hurdle_summary,
    compute_hop_numeric_summary,
)


def plot_bivariate_4arm_comparison(
    snapshot: TransformedSnapshot,
    *,
    sample: WalletSample | None = None,
    mode: str = "capped",
    seed: int = 42,
    max_per_cohort: int = 12_000,
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 02: 3x3 Lecture 02 numerical-categorical grid (boxplots, overlaid KDE, mean +/- SD + strip)."""
    apply_theme()
    response_specs = (
        ("log1p_tx_lifetime_days", "[H2] log1p(Tx Lifetime days)", math.log1p(RULE_THRESHOLDS["h2_lifetime_days"])),
        ("burst_ratio_usdt", "[H2] USDT 1h Burst Ratio (N>=5)", RULE_THRESHOLDS["h2_burst_ratio_usdt"]),
        ("log1p_cv_delta_t_all", "[H6] log1p(Inter-Arrival CV, all tx)", math.log1p(RULE_THRESHOLDS["h6_cv_delta_t"])),
    )
    feature_cols = tuple(col for col, _, _ in response_specs)
    group_stats = compute_group_numeric_summary(snapshot, features=feature_cols)

    wallet_sample = (
        sample
        if sample is not None
        else sample_wallets_for_mode(
            snapshot,
            list(feature_cols),
            mode=mode,
            seed=seed,
            max_per_cohort=max_per_cohort,
            illicit_census=True,
        )
    )
    frame = wallet_sample.wallets
    rng = np.random.default_rng(seed)

    fig, axes = plt.subplots(3, 3, figsize=(17.2, 12.6))

    for row_idx, (col_name, label, threshold) in enumerate(response_specs):
        row_stats = group_stats[group_stats["feature"] == col_name].set_index("wallet_class")
        ax_box, ax_kde, ax_msd = axes[row_idx]

        # Col 1: Side-by-side boxplots
        box_data = []
        box_labels = []
        box_colors = []
        for cohort in COHORT_ORDER:
            vals = pd.to_numeric(frame.loc[frame["wallet_class"] == cohort, col_name], errors="coerce").dropna().to_numpy()
            box_data.append(vals if vals.size > 0 else np.array([np.nan]))
            n_full = int(row_stats.loc[cohort, "n_eligible"]) if cohort in row_stats.index else 0
            box_labels.append(f"{cohort}\n(n={format_compact(n_full)})")
            box_colors.append(COHORT_COLORS[cohort])

        bp = ax_box.boxplot(
            box_data,
            patch_artist=True,
            showfliers=True,
            flierprops={"marker": ".", "markersize": 2.5, "alpha": 0.25, "markeredgecolor": "#64748B"},
            medianprops={"color": INK_PRIMARY, "linewidth": 1.6},
        )
        for patch, color in zip(bp["boxes"], box_colors, strict=True):
            patch.set_facecolor(color)
            patch.set_alpha(0.75)
        ax_box.axhline(threshold, color=STATUS_COLORS["error"], linestyle=":", linewidth=1.4)
        ax_box.set_xticks(np.arange(1, len(COHORT_ORDER) + 1))
        ax_box.set_xticklabels(box_labels, fontsize=7.9)
        ax_box.set_ylabel(label, fontsize=8.8)
        if row_idx == 0:
            ax_box.set_title("A. Side-by-Side Boxplots (4 Arms)", loc="left")

        # Col 2: Overlaid KDE densities
        all_vals = pd.to_numeric(frame[col_name], errors="coerce").dropna().to_numpy()
        if all_vals.size > 1:
            x_grid = np.linspace(float(np.min(all_vals)), float(np.max(all_vals)), 220)
            for cohort in COHORT_ORDER:
                vals = pd.to_numeric(frame.loc[frame["wallet_class"] == cohort, col_name], errors="coerce").dropna().to_numpy()
                if vals.size >= 10 and np.std(vals) > 1e-9:
                    try:
                        density = gaussian_kde(vals)(x_grid)
                        ax_kde.plot(
                            x_grid,
                            density,
                            color=COHORT_COLORS[cohort],
                            linestyle=COHORT_LINESTYLES[cohort],
                            linewidth=1.8,
                            label=cohort,
                        )
                        ax_kde.fill_between(x_grid, density, color=COHORT_COLORS[cohort], alpha=0.10)
                    except np.linalg.LinAlgError:
                        pass
        ax_kde.axvline(threshold, color=STATUS_COLORS["error"], linestyle=":", linewidth=1.4, label="Rule cutoff")
        ax_kde.set_xlabel(col_name, fontsize=8.3)
        ax_kde.set_ylabel("Density", fontsize=8.3)
        if row_idx == 0:
            ax_kde.set_title("B. Overlaid Density Plots (4 Arms)", loc="left")
            ax_kde.legend(loc="upper right", fontsize=7.6)

        # Col 3: Full-frame Mean +/- SD + jittered subsample strip
        x_pos = np.arange(len(COHORT_ORDER))
        for idx, cohort in enumerate(COHORT_ORDER):
            vals = pd.to_numeric(frame.loc[frame["wallet_class"] == cohort, col_name], errors="coerce").dropna().to_numpy()
            if vals.size > 350:
                vals = rng.choice(vals, size=350, replace=False)
            jitter = rng.normal(loc=0.0, scale=0.08, size=vals.size)
            ax_msd.scatter(
                np.full(vals.size, idx) + jitter,
                vals,
                s=7,
                alpha=0.18,
                color=COHORT_COLORS[cohort],
                edgecolors="none",
            )
            if cohort in row_stats.index:
                mean_v = float(row_stats.loc[cohort, "mean"])
                sd_v = float(row_stats.loc[cohort, "stddev"])
                if not (np.isnan(mean_v) or np.isnan(sd_v)):
                    ax_msd.errorbar(
                        [idx],
                        [mean_v],
                        yerr=[sd_v],
                        fmt=COHORT_MARKERS[cohort],
                        color=INK_PRIMARY,
                        ecolor=INK_PRIMARY,
                        elinewidth=1.6,
                        capsize=4.5,
                        markersize=6.2,
                        zorder=5,
                    )
        ax_msd.axhline(threshold, color=STATUS_COLORS["error"], linestyle=":", linewidth=1.4)
        ax_msd.set_xticks(x_pos)
        ax_msd.set_xticklabels(COHORT_ORDER, fontsize=8.2)
        if row_idx == 0:
            ax_msd.set_title("C. Full-Frame Mean ± SD & Jitter Strip", loc="left")

    stamp_figure(
        fig,
        title="02. Bivariate Numerical–Categorical: 4-Arm Cohort Comparisons (H2 & H6)",
        subtitle="Primary independent contrast: illicit vs. licit; suspicious is graph-derived/seed-clustered; unlabeled stays separate.",
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=wallet_sample.provenance_text(),
        is_partial=snapshot.is_partial,
        top=0.91,
        bottom=0.06,
    )
    fig.subplots_adjust(hspace=0.36, wspace=0.24)

    if verbose:
        print(f"[bivariate:02_4arm_comparison] rows={len(group_stats)} {wallet_sample.provenance_text()}")
    save_figure_and_table(fig, group_stats, out_path)
    return fig, axes, group_stats


def plot_bivariate_h4_hurdle_and_hops(
    snapshot: TransformedSnapshot,
    *,
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 03: H4 zero-vs-nonzero hurdle + conditional positive view (left) & nested suspicious hops (right)."""
    apply_theme()
    hurdle = compute_h4_hurdle_summary(snapshot)
    hop_stats = compute_hop_numeric_summary(snapshot)

    fig, axes = plt.subplots(1, 2, figsize=(15.4, 5.8))
    axes_arr = np.atleast_1d(axes)

    # Panel A: H4 Jaccard Hurdle (P(jaccard > 0) with Wilson 95% CI + conditional positive median)
    ax0 = axes_arr[0]
    x0 = np.arange(len(hurdle))
    rates_pct = hurdle["nonzero_rate"] * 100.0
    err_low = (hurdle["nonzero_rate"] - hurdle["nonzero_ci_low"]).clip(lower=0) * 100.0
    err_high = (hurdle["nonzero_ci_high"] - hurdle["nonzero_rate"]).clip(lower=0) * 100.0
    colors0 = [COHORT_COLORS.get(str(c), STATUS_COLORS["neutral"]) for c in hurdle["wallet_class"]]
    bars0 = ax0.bar(x0, rates_pct, color=colors0, width=0.55, edgecolor="white", alpha=0.90)
    ax0.errorbar(x0, rates_pct, yerr=[err_low, err_high], fmt="none", ecolor=INK_PRIMARY, capsize=4, linewidth=1.3)
    for bar, row in zip(bars0, hurdle.itertuples(index=False), strict=True):
        pos_med = f"{row.pos_median:.3f}" if pd.notna(row.pos_median) else "NA"
        ax0.text(
            bar.get_x() + bar.get_width() / 2.0,
            row.nonzero_ci_high * 100.0 + 0.8,
            f"{row.nonzero_rate * 100:.1f}%\n(n={format_compact(row.n_eligible)})\npos p50={pos_med}",
            ha="center",
            va="bottom",
            fontsize=7.6,
            color=INK_PRIMARY,
        )
    ax0.set_xticks(x0)
    ax0.set_xticklabels(hurdle["wallet_class"], fontsize=8.8, fontweight="bold")
    ci_high_vals = pd.to_numeric(hurdle["nonzero_ci_high"], errors="coerce").dropna()
    max_ci_pct = float((ci_high_vals * 100.0).max()) if not ci_high_vals.empty else 0.0
    ax0.set_ylim(0, max(max_ci_pct, 10.0) * 1.38)
    ax0.set_ylabel("Non-zero Jaccard rate: P(jaccard > 0 | elig_h4) (%)")
    ax0.set_title("A. [H4] Zero-Inflation Hurdle Rate & Conditional Positive Median", loc="left")
    ax0.grid(axis="x", visible=False)

    # Panel B: Strictly nested suspicious hop 1..5 gradient (median + IQR)
    ax1 = axes_arr[1]
    feature_styles = (
        ("log1p_tx_lifetime_days", "log1p(Tx Lifetime days)", STATUS_COLORS["retained"], "o"),
        ("log1p_cv_delta_t_all", "log1p(Inter-Arrival CV, all)", STATUS_COLORS["error"], "s"),
    )
    for feat_col, feat_label, color, marker in feature_styles:
        sub = hop_stats[hop_stats["feature"] == feat_col].sort_values("min_hop_level")
        if sub.empty:
            continue
        ax1.plot(sub["min_hop_level"], sub["median"], color=color, marker=marker, linewidth=2.0, markersize=6.5, label=f"{feat_label} (median ± IQR)")
        ax1.fill_between(sub["min_hop_level"], sub["q1"], sub["q3"], color=color, alpha=0.16)
    for hop in HOP_LEVELS:
        ax1.scatter([hop], [0.0], color=HOP_COLORS[hop], s=1, alpha=0.0)
    ax1.set_xticks(list(HOP_LEVELS))
    ax1.set_xticklabels([f"Hop {h}" for h in HOP_LEVELS], fontsize=8.8)
    ax1.set_xlabel("min_hop_level (strictly nested inside wallet_class = 'suspicious')")
    ax1.set_ylabel("Feature value (log1p scale)")
    ax1.set_title("B. Nested Hop-Depth Gradient Inside Suspicious Arm", loc="left")
    ax1.legend(loc="upper right", fontsize=8.2)

    stamp_figure(
        fig,
        title="03. Bivariate Specialized Views: H4 Hurdle Decomposition & Nested Hop Gradient",
        subtitle="Resolves H4 75–99% exact-zero collapse and preserves strict hop nesting inside suspicious (no class × hop crossing).",
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=f"H4 eligible wallets: {int(hurdle['n_eligible'].sum()):,} | Suspicious hop wallets: {int(hop_stats[hop_stats['feature']=='log1p_tx_lifetime_days']['n_hop'].sum()):,}",
        is_partial=snapshot.is_partial,
        top=0.85,
        bottom=0.12,
    )
    fig.subplots_adjust(wspace=0.26)

    combined = pd.concat(
        [hurdle.assign(panel="h4_hurdle"), hop_stats.assign(panel="suspicious_hop_gradient")],
        ignore_index=True,
    )
    if verbose:
        print(f"[bivariate:03_h4_hurdle_and_hops] rows={len(combined)}")
    save_figure_and_table(fig, combined, out_path)
    return fig, axes_arr, combined
