"""S1 preparation figures for H1: variants, frames/conjunction, and design preview."""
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
from src.scripts.eda.additional.s1_prep import (
    N_OUT_BINS,
    compute_s1_cluster_profile,
    compute_s1_frames_and_conjunction,
    compute_s1_hold_time_variants,
    compute_s1_last_active,
    compute_s1_mde,
    compute_s1_n_out_distribution,
    compute_s1_unspent,
)


def _load_frame(snapshot: TransformedSnapshot, frame: pd.DataFrame | None, recompute: bool, verbose: bool) -> pd.DataFrame:
    if frame is not None:
        return frame
    from src.scripts.eda.additional.hold_time_compute import (
        compute_hold_time_table,
        load_latest_hold_time_frame,
    )

    loaded = None if recompute else load_latest_hold_time_frame(snapshot, verbose=verbose)
    return loaded if loaded is not None else compute_hold_time_table(snapshot)


def _longify(section: str, frame: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    if frame.empty:
        return pd.DataFrame(columns=["section", "wallet_class", "key", "value"])
    for record in frame.to_dict("records"):
        cohort = str(record.get("wallet_class") or record.get("contrast") or "all")
        for key, value in record.items():
            if key in ("wallet_class", "contrast"):
                continue
            rows.append({"section": section, "wallet_class": cohort, "key": key, "value": value})
    return pd.DataFrame(rows)


def plot_s1_hold_time_variants(
    snapshot: TransformedSnapshot,
    *,
    hold_time_frame: pd.DataFrame | None = None,
    recompute: bool = False,
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 14: hold-time variants, n_out distribution, and unspent-inflow share per cohort."""
    apply_theme()
    frame = _load_frame(snapshot, hold_time_frame, recompute, verbose)
    variants = compute_s1_hold_time_variants(frame)
    n_out = compute_s1_n_out_distribution(frame)
    unspent = compute_s1_unspent(frame)

    fig, axes = plt.subplots(2, 2, figsize=(16.5, 9.0))
    axes_arr = np.atleast_2d(axes)

    # A: distribution of log avg hold time (prop) per cohort
    axis = axes_arr[0, 0]
    box_data = []
    box_labels = []
    box_cohorts = []
    for cohort in COHORT_ORDER:
        values = frame.loc[frame["wallet_class"] == cohort, "avg_hold_time_prop"].dropna().to_numpy(dtype=float)
        values = values[values > 0.0]
        if values.size:
            box_data.append(np.log10(values))
            box_labels.append(f"{cohort}\n(n={format_compact(values.size)})")
            box_cohorts.append(cohort)
    if box_data:
        bp = axis.boxplot(box_data, tick_labels=box_labels, showfliers=False, patch_artist=True)
        for patch, cohort in zip(bp["boxes"], box_cohorts, strict=True):
            patch.set_facecolor(COHORT_COLORS.get(str(cohort), STATUS_COLORS["neutral"]))
            patch.set_alpha(0.5)
        for median in bp["medians"]:
            median.set_color(INK_PRIMARY)
    axis.set_ylabel("log10(avg hold seconds)", fontsize=8.8)
    axis.set_title("A. Hold-time distribution by cohort (prop mean)", loc="left", fontsize=10.0)
    axis.grid(axis="y", alpha=0.25)
    axis.set_axisbelow(True)

    # B: %≤3m and %≤15m (prop mean)
    axis = axes_arr[0, 1]
    prop_mean = (
        variants[variants["variant"] == "prop_mean"].set_index("wallet_class")
        if (not variants.empty and "variant" in variants.columns)
        else pd.DataFrame()
    )
    x = np.arange(len(COHORT_ORDER))
    le3 = [float(prop_mean.loc[c, "share_le_3m"]) * 100.0 if c in prop_mean.index else 0.0 for c in COHORT_ORDER]
    le15 = [float(prop_mean.loc[c, "share_le_15m"]) * 100.0 if c in prop_mean.index else 0.0 for c in COHORT_ORDER]
    axis.bar(x - 0.19, le3, width=0.36, color=STATUS_COLORS["warn"], label="% ≤ 3 min")
    axis.bar(x + 0.19, le15, width=0.36, color=STATUS_COLORS["error"], label="% ≤ 15 min")
    axis.set_xticks(x)
    axis.set_xticklabels([c.title() for c in COHORT_ORDER], fontsize=8.2)
    axis.set_ylabel("Share of cohort (%)", fontsize=8.8)
    axis.set_title("B. Short-hold shares (prop mean)", loc="left", fontsize=10.0)
    axis.legend(frameon=False, fontsize=8.0)
    axis.grid(axis="y", alpha=0.25)
    axis.set_axisbelow(True)

    # C: n_out distribution (stacked share)
    axis = axes_arr[1, 0]
    bin_labels = [label for _, _, label in N_OUT_BINS]
    bottom = np.zeros(len(COHORT_ORDER))
    cmap = plt.get_cmap("Blues")
    for bin_idx, label in enumerate(bin_labels):
        sub = n_out[n_out["n_out_bin"] == label].set_index("wallet_class")
        shares = np.array([float(sub.loc[c, "share"]) * 100.0 if c in sub.index else 0.0 for c in COHORT_ORDER])
        color = cmap(0.25 + 0.65 * bin_idx / max(len(bin_labels) - 1, 1))
        axis.bar(np.arange(len(COHORT_ORDER)), shares, bottom=bottom, width=0.6, color=color, edgecolor="white", label=label)
        bottom += shares
    axis.set_xticks(np.arange(len(COHORT_ORDER)))
    axis.set_xticklabels([c.title() for c in COHORT_ORDER], fontsize=8.2)
    axis.set_ylabel("Share of cohort (%)", fontsize=8.8)
    axis.set_title("C. Number of outgoing USDT transfers", loc="left", fontsize=10.0)
    axis.legend(title="n_out", fontsize=7.0, title_fontsize=7.4, frameon=False, ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.12))
    axis.set_ylim(0, 100)
    axis.set_axisbelow(True)

    # D: unspent share
    axis = axes_arr[1, 1]
    unspent_idx = unspent.set_index("wallet_class") if not unspent.empty else pd.DataFrame()
    mean_unspent = [float(unspent_idx.loc[c, "mean_unspent"]) * 100.0 if c in unspent_idx.index else 0.0 for c in COHORT_ORDER]
    gt50 = [float(unspent_idx.loc[c, "share_gt_50"]) * 100.0 if c in unspent_idx.index else 0.0 for c in COHORT_ORDER]
    axis.bar(x - 0.19, mean_unspent, width=0.36, color=STATUS_COLORS["neutral"], label="Mean unspent %")
    axis.bar(x + 0.19, gt50, width=0.36, color=STATUS_COLORS["warn"], label="% with >50% unspent")
    axis.set_xticks(x)
    axis.set_xticklabels([c.title() for c in COHORT_ORDER], fontsize=8.2)
    axis.set_ylabel("Percent", fontsize=8.8)
    axis.set_title("D. Unspent inflow at cutoff (censoring proxy)", loc="left", fontsize=10.0)
    axis.legend(frameon=False, fontsize=8.0)
    axis.grid(axis="y", alpha=0.25)
    axis.set_axisbelow(True)

    summary = pd.concat(
        [
            _longify("hold_variant", variants),
            _longify("n_out", n_out),
            _longify("unspent", unspent),
        ],
        ignore_index=True,
    )
    stamp_figure(
        fig,
        title="14. S1 Hold-Time Variants, n_out & Censoring by Cohort",
        subtitle=(
            "Per-cohort descriptive prep for H1: all FIFO/prop mean/median/min variants, outgoing-count "
            "distribution, and unspent-inflow share (zero-hold included in shares)."
        ),
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=f"eligible wallets: {format_compact(len(frame))} | zero-hold excluded from log boxplots only",
        is_partial=snapshot.is_partial,
        top=0.87,
        bottom=0.13,
    )
    fig.subplots_adjust(left=0.06, right=0.99, hspace=0.42, wspace=0.22)
    if verbose:
        print(f"[additional:14_s1_hold_time_variants] cohorts={variants['wallet_class'].nunique() if not variants.empty else 0}")
    save_figure_and_table(fig, summary, out_path)
    return fig, axes_arr.ravel(), summary


def plot_s1_frames_and_conjunction(
    snapshot: TransformedSnapshot,
    *,
    hold_time_frame: pd.DataFrame | None = None,
    recompute: bool = False,
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 15: three analytic frames and the {hold≤15m}×{ratio≥0.95} conjunction."""
    apply_theme()
    frame = _load_frame(snapshot, hold_time_frame, recompute, verbose)
    result = compute_s1_frames_and_conjunction(snapshot, frame)
    frames = result["frames"]
    conjunction = result["conjunction"]

    fig, axes = plt.subplots(1, 2, figsize=(16.0, 6.4))
    axes_arr = np.atleast_1d(axes)

    axis = axes_arr[0]
    idx = frames.set_index("wallet_class") if not frames.empty else pd.DataFrame()
    x = np.arange(len(COHORT_ORDER))
    def share(col: str) -> list[float]:
        return [
            (float(idx.loc[c, col]) / float(idx.loc[c, "n_eligible"]) * 100.0)
            if c in idx.index and float(idx.loc[c, "n_eligible"]) else 0.0
            for c in COHORT_ORDER
        ]
    axis.bar(x - 0.27, share("continuous_frame"), width=0.26, color=STATUS_COLORS["neutral"], label="continuous (positive & ratio)")
    axis.bar(x, share("s1_pass_avg"), width=0.26, color=STATUS_COLORS["error"], label="S1 pass (avg hold)")
    axis.bar(x + 0.27, share("s1_pass_min"), width=0.26, color=STATUS_COLORS["warn"], label="S1 pass (MIN proxy)")
    axis.set_xticks(x)
    axis.set_xticklabels([c.title() for c in COHORT_ORDER], fontsize=8.4)
    axis.set_ylabel("Share of eligible cohort (%)", fontsize=8.8)
    axis.set_title("A. Analytic frames as % of eligible", loc="left", fontsize=10.2)
    axis.legend(frameon=False, fontsize=8.0)
    axis.grid(axis="y", alpha=0.25)
    axis.set_axisbelow(True)

    axis = axes_arr[1]
    conj_idx = conjunction.set_index("wallet_class") if not conjunction.empty else pd.DataFrame()
    observed = [float(conj_idx.loc[c, "observed_joint"]) * 100.0 if c in conj_idx.index else 0.0 for c in COHORT_ORDER]
    expected = [float(conj_idx.loc[c, "expected_joint"]) * 100.0 if c in conj_idx.index else 0.0 for c in COHORT_ORDER]
    axis.bar(x - 0.19, observed, width=0.36, color=STATUS_COLORS["error"], label="Observed joint")
    axis.bar(x + 0.19, expected, width=0.36, color=STATUS_COLORS["neutral"], label="Expected if independent")
    for pos, cohort in zip(x, COHORT_ORDER, strict=True):
        if cohort in conj_idx.index:
            lift = float(conj_idx.loc[cohort, "lift"])
            axis.text(pos, max(observed[list(COHORT_ORDER).index(cohort)], expected[list(COHORT_ORDER).index(cohort)]) + 0.4,
                      f"lift {lift:.2f}", ha="center", va="bottom", fontsize=7.2, color=INK_PRIMARY)
    axis.set_xticks(x)
    axis.set_xticklabels([c.title() for c in COHORT_ORDER], fontsize=8.4)
    axis.set_ylabel("Joint pass rate (%)", fontsize=8.8)
    axis.set_title("B. Conjunction: hold≤15m AND ratio≥0.95", loc="left", fontsize=10.2)
    axis.legend(frameon=False, fontsize=8.0)
    axis.grid(axis="y", alpha=0.25)
    axis.set_axisbelow(True)

    summary = pd.concat(
        [
            _longify("frame", frames),
            _longify("conjunction", conjunction),
        ],
        ignore_index=True,
    )
    stamp_figure(
        fig,
        title="15. S1 Analytic Frames & Conjunction Independence",
        subtitle=(
            "Continuous, S1-pass(avg) and S1-pass(MIN) frames, plus the 2×2 {hold≤15m}×{ratio≥0.95} "
            "observed-vs-independent joint rate. Lift > 1 means components co-occur more than chance."
        ),
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=f"gate ratio≥{float(RULE_THRESHOLDS['h1_min_out_in_ratio']):.2f}, hold≤{int(RULE_THRESHOLDS['h1_max_passthrough_sec'])}s",
        is_partial=snapshot.is_partial,
        top=0.86,
        bottom=0.14,
    )
    fig.subplots_adjust(left=0.06, right=0.99, wspace=0.22)
    if verbose:
        print(f"[additional:15_s1_frames_conjunction] cohorts={len(frames)}")
    save_figure_and_table(fig, summary, out_path)
    return fig, axes_arr.ravel(), summary


def plot_s1_design_preview(
    snapshot: TransformedSnapshot,
    *,
    hold_time_frame: pd.DataFrame | None = None,
    recompute: bool = False,
    out_path: Path | None = None,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Plot 16: cluster profile, MDE preview, and last-active recency."""
    apply_theme()
    frame = _load_frame(snapshot, hold_time_frame, recompute, verbose)
    cluster = compute_s1_cluster_profile(snapshot, frame)
    frames_conj = compute_s1_frames_and_conjunction(snapshot, frame)
    mde = compute_s1_mde(frame, frames_conj["conjunction"])
    recency = compute_s1_last_active(snapshot, frame)

    fig, axes = plt.subplots(1, 3, figsize=(19.5, 6.2))
    axes_arr = np.atleast_1d(axes)

    # A: suspicious cluster-size distribution
    axis = axes_arr[0]
    sizes = cluster["cluster_sizes"]
    if not sizes.empty:
        axis.hist(np.log10(sizes["cluster_size"].to_numpy(dtype=float)), bins=30, color=STATUS_COLORS["neutral"], edgecolor="white")
        summary_row = cluster["summary"].iloc[0]
        axis.set_title("A. Suspicious seed-cluster sizes", loc="left", fontsize=10.0)
        axis.text(
            0.98, 0.96,
            f"seeds {format_compact(int(summary_row['n_seeds']))}\n"
            f"singleton {summary_row['singleton_share']*100:.1f}%\n"
            f"ICC(log hold) {summary_row['icc_log_hold']:.3f}",
            transform=axis.transAxes, ha="right", va="top", fontsize=7.8, color=INK_PRIMARY,
            bbox={"boxstyle": "round,pad=0.25", "facecolor": "#FAFBFC", "edgecolor": "#CBD2D9", "linewidth": 0.7},
        )
    else:
        axis.text(0.5, 0.5, "No cluster data", ha="center", va="center", transform=axis.transAxes)
    axis.set_xlabel("log10(cluster size)", fontsize=8.4)
    axis.set_ylabel("Clusters", fontsize=8.6)
    axis.grid(axis="y", alpha=0.25)
    axis.set_axisbelow(True)

    # B: MDE text panel
    axis = axes_arr[1]
    axis.axis("off")
    if not mde.empty:
        row = mde.iloc[0]
        axis.set_title("B. Minimum detectable effect", loc="left", fontsize=10.0)
        axis.text(
            0.04, 0.86,
            f"n (positive hold): illicit {format_compact(int(row['n_illicit_positive']))}, "
            f"licit {format_compact(int(row['n_licit_positive']))}\n"
            f"α = 0.05, power = 0.80, two-sided\n\n"
            f"Cohen's d MDE: {row['mde_cohens_d']:.3f}\n"
            f"Risk-difference MDE: {row['mde_risk_difference']*100:.2f} pp\n\n"
            f"Base joint rate: illicit {row['base_joint_illicit']*100:.2f}%, "
            f"licit {row['base_joint_licit']*100:.2f}%",
            transform=axis.transAxes, ha="left", va="top", fontsize=9.0, color=INK_PRIMARY,
        )

    # C: last-active recency (median days since last tx)
    axis = axes_arr[2]
    if not recency.empty:
        rec_idx = recency.set_index("wallet_class")
        labels = []
        medians = []
        colors = []
        for cohort in COHORT_ORDER:
            if cohort in rec_idx.index:
                labels.append(cohort.title())
                medians.append(float(rec_idx.loc[cohort, "median_days_since_last"]))
                colors.append(COHORT_COLORS.get(str(cohort), STATUS_COLORS["neutral"]))
        if medians:
            axis.bar(np.arange(len(labels)), medians, color=colors, alpha=0.75)
            axis.set_xticks(np.arange(len(labels)))
            axis.set_xticklabels(labels, fontsize=8.2)
        axis.set_title("C. Median days since last active", loc="left", fontsize=10.0)
        axis.set_ylabel("Days before cutoff", fontsize=8.6)
        axis.grid(axis="y", alpha=0.25)
        axis.set_axisbelow(True)
    else:
        axis.text(0.5, 0.5, "No recency data", ha="center", va="center", transform=axis.transAxes)

    summary = pd.concat(
        [
            _longify("cluster", cluster["summary"] if cluster["summary"] is not None else pd.DataFrame()),
            _longify("mde", mde),
            _longify("recency", recency),
        ],
        ignore_index=True,
    )
    stamp_figure(
        fig,
        title="16. S1 Design Preview: Clustering, MDE & Activity Recency",
        subtitle=(
            "Pre-hypothesis design checks: suspicious seed-cluster profile and log-hold ICC, the minimum "
            "detectable effect at actual n, and how recently each cohort was last active (censoring risk)."
        ),
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=f"eligible wallets: {format_compact(len(frame))}",
        is_partial=snapshot.is_partial,
        top=0.85,
        bottom=0.14,
    )
    fig.subplots_adjust(left=0.05, right=0.99, wspace=0.28)
    if verbose:
        print("[additional:16_s1_design_preview] written")
    save_figure_and_table(fig, summary, out_path)
    return fig, axes_arr.ravel(), summary
