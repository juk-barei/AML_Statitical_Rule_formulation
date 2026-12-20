"""Generate unified-template ('engineering' and 'internal') DPA figures from verified CSV outputs."""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.scripts.config import (
    EDA_OUTPUT_DIR,
    HYPOTHESIS_TESTING_OUTPUT_DIR,
    VIZ_OUTPUT_DIR,
)
from src.scripts.output_utils import get_tabular_output_path, set_overwrite_outputs
from src.scripts.viz.viz_modes import (
    DISPLAY_LABELS,
    PALETTE,
    TYPOGRAPHY_SCALE,
    UNCERTAINTY_STYLE,
    VisualMode,
    apply_title_hierarchy,
    configure_transform_axis,
    format_axis_label,
    format_p_value,
    format_sample_n,
    get_rc_theme,
    place_legend,
    save_figure,
)


def resolve_tabular_csv(directory: Path, stem: str) -> Path:
    """Resolve user-scoped CSV `<username>_<stem>.csv`, falling back to latest `*_<stem>.csv`."""
    preferred = get_tabular_output_path(directory, stem)
    if preferred.exists():
        return preferred
    candidates = sorted(directory.glob(f"*_{stem}.csv"), key=lambda p: p.stat().st_mtime, reverse=True)
    if candidates:
        return candidates[0]
    raise FileNotFoundError(f"No '*_{stem}.csv' found in {directory}")


def read_active_csv(path: Path) -> pd.DataFrame:
    """Read a tabular CSV and exclude rows marked overwritten=True when present."""
    df = pd.read_csv(path)
    if "overwritten" in df.columns:
        active = df[df["overwritten"].astype(str).str.lower() != "true"]
        if not active.empty:
            return active.copy()
    return df


def plot_eda_skew_and_zero(mode: VisualMode, out_dir: Path) -> list[Path]:
    """Zero-inflation and skewness diagnostics across H2, H4, and H6 metrics."""
    csv_path = resolve_tabular_csv(EDA_OUTPUT_DIR / "profile" / "transformed", "09_feature_skew_zero_tail")
    df = read_active_csv(csv_path)
    sub = df[df["wallet_class"].isin(["illicit", "licit"])].copy()

    feats = ["burst_ratio_usdt", "jaccard_index", "cv_delta_t_all"]
    disp = [
        "H2: 1h Burst Ratio",
        "H4: Gas Jaccard Index",
        "H6: Inter-Arrival CV",
    ]
    z_ill, z_lic, s_ill, s_lic = [], [], [], []
    for f in feats:
        r_i = sub[(sub["feature"] == f) & (sub["wallet_class"] == "illicit")]
        r_l = sub[(sub["feature"] == f) & (sub["wallet_class"] == "licit")]
        z_ill.append(float(r_i["zero_share"].iloc[0]) * 100 if len(r_i) else 0.0)
        z_lic.append(float(r_l["zero_share"].iloc[0]) * 100 if len(r_l) else 0.0)
        s_ill.append(abs(float(r_i["skewness"].iloc[0])) if len(r_i) else 0.0)
        s_lic.append(abs(float(r_l["skewness"].iloc[0])) if len(r_l) else 0.0)

    with plt.rc_context(get_rc_theme(mode, archetype="dual_panel")):
        fig, (ax1, ax2) = plt.subplots(1, 2)
        x = np.arange(len(feats))
        w = 0.34

        ax1.bar(x - w / 2, z_ill, width=w, color=PALETTE["illicit"], label="Illicit")
        ax1.bar(x + w / 2, z_lic, width=w, color=PALETTE["licit"], label="Licit")
        ax1.axhline(70, color=PALETTE["meta"], linestyle=":", linewidth=1.2, label="Hurdle Threshold (70%)")
        ax1.set_xticks(x)
        ax1.set_xticklabels(disp)
        ax1.set_ylabel(format_axis_label("zero_share", mode=mode))
        ax1.set_ylim(0, 112)
        ax1.set_title("A. Zero-Inflation by Feature", **TYPOGRAPHY_SCALE["panel_title"])
        ax1.grid(axis="y")
        place_legend(ax1, loc="upper left")
        for idx, (vi, vl) in enumerate(zip(z_ill, z_lic)):
            ax1.text(idx - w / 2, vi + 2, f"{vi:.1f}%", ha="center", va="bottom", **TYPOGRAPHY_SCALE["annotation"])
            ax1.text(idx + w / 2, vl + 2, f"{vl:.1f}%", ha="center", va="bottom", **TYPOGRAPHY_SCALE["annotation"])

        ax2.bar(x - w / 2, s_ill, width=w, color=PALETTE["illicit"], label="Illicit")
        ax2.bar(x + w / 2, s_lic, width=w, color=PALETTE["licit"], label="Licit")
        ax2.set_xticks(x)
        ax2.set_xticklabels(disp)
        ax2.set_ylabel(format_axis_label("Absolute Skewness", transform="log scale", mode=mode))
        configure_transform_axis(ax2, axis="y", scale="log")
        ax2.set_ylim(0.7, 28)
        ax2.set_title("B. Distributional Skewness", **TYPOGRAPHY_SCALE["panel_title"])
        ax2.grid(axis="y")
        for idx, (vi, vl) in enumerate(zip(s_ill, s_lic)):
            ax2.text(idx - w / 2, vi * 1.15, f"{vi:.1f}", ha="center", va="bottom", **TYPOGRAPHY_SCALE["annotation"])
            ax2.text(idx + w / 2, vl * 1.15, f"{vl:.1f}", ha="center", va="bottom", **TYPOGRAPHY_SCALE["annotation"])

        apply_title_hierarchy(
            fig,
            "Zero-Inflation and Skewness Diagnostics Across Feature Arms",
            subtitle="Transformed snapshot profile — illicit vs. licit wallets",
            mode=mode,
        )
        return save_figure(
            fig,
            out_dir,
            "eda_skew_zero",
            mode,
            plot_type="bar",
            audit_footer=f"Source: {csv_path.name}",
        )


def plot_assumption_diagnostics(mode: VisualMode, out_dir: Path) -> list[Path]:
    """Three-arm normality (Shapiro-Wilk W) and heteroscedasticity (stddev & Brown-Forsythe) diagnostics."""
    ht_after = HYPOTHESIS_TESTING_OUTPUT_DIR / "after_resampling"
    h2_path = resolve_tabular_csv(ht_after / "h2", "assumptions_log1p_tx_lifetime_days")
    h6_path = resolve_tabular_csv(ht_after / "h6", "assumptions_log1p_cv_delta_t_all")
    h2 = read_active_csv(h2_path)
    h6 = read_active_csv(h6_path)

    arms = ["illicit", "suspicious", "licit"]
    arm_labels = ["Illicit", "Suspicious", "Licit"]
    arm_colors = [PALETTE["illicit"], PALETTE["suspicious"], PALETTE["licit"]]

    h2_norm = h2[h2["panel"] == "normality"].set_index("wallet_class").loc[arms]
    h6_norm = h6[h6["panel"] == "normality"].set_index("wallet_class").loc[arms]
    h2_var = h2[(h2["panel"] == "variance") & (h2["contrast"] == "omnibus_3arm_illicit_suspicious_licit")].iloc[0]
    h6_var = h6[(h6["panel"] == "variance") & (h6["contrast"] == "omnibus_3arm_illicit_suspicious_licit")].iloc[0]

    with plt.rc_context(get_rc_theme(mode, archetype="dual_panel")):
        fig, (ax1, ax2) = plt.subplots(1, 2)
        x = np.arange(2)
        w = 0.25

        for idx, (arm, lbl, col) in enumerate(zip(arms, arm_labels, arm_colors)):
            vals = [float(h2_norm.loc[arm, "shapiro_w"]), float(h6_norm.loc[arm, "shapiro_w"])]
            bars = ax1.bar(x + (idx - 1) * w, vals, width=w, color=col, label=lbl)
            for b, v in zip(bars, vals):
                ax1.text(
                    b.get_x() + b.get_width() / 2,
                    v + 0.008,
                    f"{v:.3f}",
                    ha="center",
                    va="bottom",
                    fontsize=7.5,
                    color=PALETTE["ink"],
                )

        ax1.set_xticks(x)
        ax1.set_xticklabels(["H2: Wallet Lifetime\n(log1p, days)", "H6: Inter-Arrival CV\n(log1p, ratio)"])
        ax1.set_ylabel(format_axis_label("shapiro_w", mode=mode))
        ax1.set_ylim(0.78, 1.05)
        ax1.axhline(1.0, color=PALETTE["meta"], linestyle=":", linewidth=1.0)
        ax1.set_title("A. Normality Check (All Arms Non-Normal)", **TYPOGRAPHY_SCALE["panel_title"])
        ax1.grid(axis="y")
        handles, labels = ax1.get_legend_handles_labels()
        place_legend(fig, handles=handles, labels=labels, outside=True, ncol=3, bbox_to_anchor=(0.5, 0.91))

        for idx, (arm, lbl, col) in enumerate(zip(arms, arm_labels, arm_colors)):
            vals = [float(h2_norm.loc[arm, "stddev"]), float(h6_norm.loc[arm, "stddev"])]
            bars = ax2.bar(x + (idx - 1) * w, vals, width=w, color=col, label=lbl)
            for b, v in zip(bars, vals):
                ax2.text(
                    b.get_x() + b.get_width() / 2,
                    v + 0.04,
                    f"{v:.2f}",
                    ha="center",
                    va="bottom",
                    fontsize=7.5,
                    color=PALETTE["ink"],
                )

        if mode == "engineering":
            p_h2 = format_p_value(float(h2_var["brown_forsythe_p"]), mode)
            p_h6 = format_p_value(float(h6_var["brown_forsythe_p"]), mode)
            ax2.text(
                0,
                2.28,
                f"BF F = {float(h2_var['brown_forsythe_stat']):.1f} ({p_h2})\nVar Ratio = {float(h2_var['variance_ratio_max_min']):.2f}x",
                ha="center",
                fontsize=7.5,
                color=PALETTE["ink"],
            )
            ax2.text(
                1,
                0.92,
                f"BF F = {float(h6_var['brown_forsythe_stat']):.1f} ({p_h6})\nVar Ratio = {float(h6_var['variance_ratio_max_min']):.2f}x",
                ha="center",
                fontsize=7.5,
                color=PALETTE["ink"],
            )
        else:
            p_h2 = format_p_value(float(h2_var["brown_forsythe_p"]), mode)
            p_h6 = format_p_value(float(h6_var["brown_forsythe_p"]), mode)
            ax2.text(
                0,
                2.28,
                f"Unequal variance ({p_h2})",
                ha="center",
                fontsize=7.5,
                color=PALETTE["meta"],
            )
            ax2.text(
                1,
                0.92,
                f"Unequal variance ({p_h6})",
                ha="center",
                fontsize=7.5,
                color=PALETTE["meta"],
            )

        ax2.set_xticks(x)
        ax2.set_xticklabels(["H2: Wallet Lifetime\n(log1p, days)", "H6: Inter-Arrival CV\n(log1p, ratio)"])
        ax2.set_ylabel(format_axis_label("stddev", mode=mode))
        ax2.set_ylim(0, 2.65)
        ax2.set_title("B. Variance Homogeneity (Brown–Forsythe)", **TYPOGRAPHY_SCALE["panel_title"])
        ax2.grid(axis="y")

        apply_title_hierarchy(
            fig,
            "Three-Arm Normality and Variance Assumption Diagnostics",
            subtitle=f"2D-CEM matched cohort ({format_sample_n(5_000)} per arm)",
            mode=mode,
        )
        return save_figure(
            fig,
            out_dir,
            "assumption_diagnostics",
            mode,
            plot_type="bar",
            audit_footer=f"Source: {h2_path.name} & {h6_path.name} | Welch ANOVA required for unequal variances",
        )


def plot_h2_simpsons_paradox(mode: VisualMode, out_dir: Path) -> list[Path]:
    """H2 wallet lifetime: unstratified vs. 2D-CEM matched Cliff's delta and activity-band stratification."""
    ht_after = HYPOTHESIS_TESTING_OUTPUT_DIR / "after_resampling"
    strat_path = resolve_tabular_csv(ht_after / "h2", "activity_stratified")
    contrast_path = resolve_tabular_csv(ht_after / "shared", "before_after_contrast")
    strat = read_active_csv(strat_path)
    contrast = read_active_csv(contrast_path)
    h2_row = contrast[
        (contrast["hypothesis"] == "H2")
        & (contrast["before_mode"] == "full")
        & (contrast["metric"].str.contains("licit_clean"))
    ].iloc[0]

    with plt.rc_context(get_rc_theme(mode, archetype="dual_panel")):
        fig, (ax1, ax2) = plt.subplots(1, 2)

        cats = ["Unstratified\n(Full Frame)", "2D-CEM Matched\n(Active Controls)"]
        vals = [float(h2_row["cliffs_delta_before"]), float(h2_row["cliffs_delta_after"])]
        colors = [PALETTE["before"], PALETTE["after"]]
        bars = ax1.bar(cats, vals, width=0.48, color=colors, edgecolor=PALETTE["ink"], linewidth=0.8)
        ax1.axhline(0, color=PALETTE["ink"], linewidth=1.0)
        ax1.set_ylim(-0.40, 0.62)
        ax1.set_ylabel(format_axis_label("cliffs_delta", mode=mode))
        ax1.set_title("A. Unstratified vs. Matched Effect", **TYPOGRAPHY_SCALE["panel_title"])
        ax1.grid(axis="y")
        for b, v in zip(bars, vals):
            offset = 0.04 if v >= 0 else -0.055
            ax1.text(
                b.get_x() + b.get_width() / 2,
                v + offset,
                f"δ = {v:+.3f}",
                ha="center",
                va="center",
                fontweight="bold",
                fontsize=TYPOGRAPHY_SCALE["annotation"]["fontsize"],
            )

        bands = [DISPLAY_LABELS.get(b, b) for b in strat["activity_band"]]
        deltas = strat["cliffs_delta"].astype(float).values
        y_pos = np.arange(len(bands))
        ax2.barh(y_pos, deltas, height=0.55, color=PALETTE["illicit"], edgecolor=PALETTE["ink"], linewidth=0.8)
        ax2.axvline(0, color=PALETTE["ink"], linewidth=1.0)
        ax2.set_yticks(y_pos)
        ax2.set_yticklabels(bands)
        ax2.invert_yaxis()
        ax2.set_xlim(-0.62, 0.08)
        ax2.set_xlabel(format_axis_label("cliffs_delta", mode=mode))
        ax2.set_title("B. Activity-Band Stratified Effects", **TYPOGRAPHY_SCALE["panel_title"])
        ax2.grid(axis="x")
        for i, v in enumerate(deltas):
            if v < -0.18:
                ax2.text(v + 0.02, i, f"{v:+.3f}", ha="left", va="center", color="white", fontweight="bold", fontsize=8.5)
            else:
                ax2.text(v - 0.015, i, f"{v:+.3f}", ha="right", va="center", color=PALETTE["ink"], fontweight="bold", fontsize=8.5)

        n_strat = int(strat["n_illicit"].sum() + strat["n_licit"].sum())
        apply_title_hierarchy(
            fig,
            "H2 Wallet Lifetime (log1p, days): Simpson's Paradox and Stratification",
            subtitle=f"Illicit vs. licit wallets — δ < 0 indicates shorter illicit lifetime ({format_sample_n(n_strat)} stratified)",
            mode=mode,
        )
        return save_figure(
            fig,
            out_dir,
            "h2_simpsons_paradox",
            mode,
            plot_type="bar",
            audit_footer=f"Source: {strat_path.name} & {contrast_path.name} | {format_sample_n(n_strat)} stratified",
        )


def plot_h4_hurdle_contrast(mode: VisualMode, out_dir: Path) -> list[Path]:
    """H4 TRX-USDT gas co-occurrence: P(J > 0) hurdle vs. rigid S4 threshold (J >= 0.50)."""
    csv_path = resolve_tabular_csv(
        HYPOTHESIS_TESTING_OUTPUT_DIR / "after_resampling" / "h4",
        "h4_hurdle_and_pass_contrast",
    )
    df = read_active_csv(csv_path)
    m = df[df["scope"] == "matched"]
    r_nz = m[m["rule_name"] == "h4_nonzero_baseline_gt_0"].iloc[0]
    r_pass = m[m["rule_name"] == "h4_pass_baseline_ge_050"].iloc[0]

    n_ill = int(r_nz["n_a"])
    n_lic = int(r_nz["n_b"])
    rd_nz = float(r_nz["risk_diff_a_minus_b"]) * 100
    rd_pass = float(r_pass["risk_diff_a_minus_b"]) * 100

    with plt.rc_context(get_rc_theme(mode, archetype="single")):
        fig, ax = plt.subplots()

        groups = ["Non-Zero Overlap\nP(J > 0)", "Rigid Literature Rule\nS4: J ≥ 0.50"]
        ill_rates = [float(r_nz["rate_a"]) * 100, float(r_pass["rate_a"]) * 100]
        lic_rates = [float(r_nz["rate_b"]) * 100, float(r_pass["rate_b"]) * 100]

        ill_err = [
            [ill_rates[0] - float(r_nz["ci_a_low"]) * 100, ill_rates[1] - float(r_pass["ci_a_low"]) * 100],
            [float(r_nz["ci_a_high"]) * 100 - ill_rates[0], float(r_pass["ci_a_high"]) * 100 - ill_rates[1]],
        ]
        lic_err = [
            [lic_rates[0] - float(r_nz["ci_b_low"]) * 100, lic_rates[1] - float(r_pass["ci_b_low"]) * 100],
            [float(r_nz["ci_b_high"]) * 100 - lic_rates[0], float(r_pass["ci_b_high"]) * 100 - lic_rates[1]],
        ]

        x = np.arange(len(groups))
        w = 0.34
        b1 = ax.bar(
            x - w / 2,
            ill_rates,
            yerr=ill_err,
            capsize=UNCERTAINTY_STYLE["capsize"],
            error_kw=UNCERTAINTY_STYLE["error_kw"],
            width=w,
            color=PALETTE["illicit"],
            label=f"Illicit ({format_sample_n(n_ill)})",
        )
        b2 = ax.bar(
            x + w / 2,
            lic_rates,
            yerr=lic_err,
            capsize=UNCERTAINTY_STYLE["capsize"],
            error_kw=UNCERTAINTY_STYLE["error_kw"],
            width=w,
            color=PALETTE["licit"],
            label=f"Matched Licit ({format_sample_n(n_lic)})",
        )

        ax.set_xticks(x)
        ax.set_xticklabels(groups)
        ax.set_ylabel(format_axis_label("Wallet Proportion", unit="%", mode=mode))
        ax.set_ylim(0, 31)
        ax.grid(axis="y")
        place_legend(ax, loc="upper right")

        for bar, val in zip(b1, ill_rates):
            ax.text(bar.get_x() + bar.get_width() / 2, val + 1.1, f"{val:.2f}%", ha="center", va="bottom", fontweight="bold", fontsize=8.5)
        for bar, val in zip(b2, lic_rates):
            ax.text(bar.get_x() + bar.get_width() / 2, val + 1.1, f"{val:.2f}%", ha="center", va="bottom", fontweight="bold", fontsize=8.5)

        p1 = format_p_value(float(r_nz["p_value_fisher"]), mode)
        p2 = format_p_value(float(r_pass["p_value_fisher"]), mode)
        ax.text(0, max(ill_rates[0], lic_rates[0]) + 3.0, f"RD = {rd_nz:+.2f} pp ({p1})", ha="center", fontsize=8.5, color=PALETTE["ink"])
        ax.text(1, max(ill_rates[1], lic_rates[1]) + 3.8, f"RD = {rd_pass:+.2f} pp ({p2})", ha="center", fontsize=8.5, color=PALETTE["ink"])

        apply_title_hierarchy(
            fig,
            "H4 TRX–USDT Gas Co-Occurrence: Hurdle vs. Rigid Rule",
            subtitle=f"2D-CEM matched comparison with {UNCERTAINTY_STYLE['ci_label']} error bars",
            mode=mode,
        )
        return save_figure(
            fig,
            out_dir,
            "h4_hurdle_contrast",
            mode,
            plot_type="bar",
            audit_footer=f"Source: {csv_path.name} | scope=matched",
        )


def plot_effect_size_summary(mode: VisualMode, out_dir: Path) -> list[Path]:
    """Before-vs.-after resampling Cliff's delta shifts for H2, H4, and H6."""
    csv_path = resolve_tabular_csv(
        HYPOTHESIS_TESTING_OUTPUT_DIR / "after_resampling" / "shared",
        "before_after_contrast",
    )
    df = read_active_csv(csv_path)
    rows = [
        ("H2: Wallet Lifetime\n(log1p, days)", df[(df["hypothesis"] == "H2") & (df["before_mode"] == "full") & (df["metric"].str.contains("licit_clean"))].iloc[0]),
        ("H4: Gas Jaccard\n(J > 0 conditional)", df[(df["hypothesis"] == "H4") & (df["before_mode"] == "full")].iloc[0]),
        ("H6: Inter-Arrival CV\n(All Tx)", df[(df["hypothesis"] == "H6") & (df["before_mode"] == "full") & (df["metric"].str.contains("all_tx"))].iloc[0]),
        ("H6: Inter-Arrival CV\n(OUT-Only)", df[(df["hypothesis"] == "H6") & (df["before_mode"] == "full") & (df["metric"].str.contains("out_only"))].iloc[0]),
    ]

    with plt.rc_context(get_rc_theme(mode, archetype="wide")):
        fig, ax = plt.subplots()
        y = np.arange(len(rows))
        before = [float(r[1]["cliffs_delta_before"]) for r in rows]
        after = [float(r[1]["cliffs_delta_after"]) for r in rows]
        labels = [r[0] for r in rows]

        for i, (b, a) in enumerate(zip(before, after)):
            ax.plot([b, a], [i, i], color=PALETTE["missing"], linewidth=2.0, zorder=1)
        ax.scatter(before, y, color=PALETTE["before"], marker="o", s=75, label="Before Resampling (Unstratified)", zorder=3)
        ax.scatter(after, y, color=PALETTE["after"], marker="s", s=70, label="After 2D-CEM Matching (Active Controls)", zorder=4)

        ax.axvline(0, color=PALETTE["ink"], linestyle="--", linewidth=1.0)
        ax.set_yticks(y)
        ax.set_yticklabels(labels)
        ax.invert_yaxis()
        ax.set_xlim(-0.98, 0.78)
        ax.set_xlabel(format_axis_label("cliffs_delta", mode=mode))
        ax.grid(axis="x")
        place_legend(ax, outside=True, ncol=2, loc="lower center", bbox_to_anchor=(0.5, 1.01))

        for i, (b, a) in enumerate(zip(before, after)):
            ax.text(b, i - 0.18, f"{b:+.2f}", ha="center", va="bottom", fontsize=8, color=PALETTE["before"], fontweight="bold")
            ax.text(a, i + 0.22, f"{a:+.2f}", ha="center", va="top", fontsize=8, color=PALETTE["ink"], fontweight="bold")

        apply_title_hierarchy(
            fig,
            "Before-vs.-After Resampling Effect-Size Shifts (H2, H4, H6)",
            subtitle="Illicit vs. licit wallets — full unstratified frame vs. 2D-CEM matched controls",
            mode=mode,
        )
        return save_figure(
            fig,
            out_dir,
            "effect_size_summary",
            mode,
            plot_type="dumbbell",
            audit_footer=f"Source: {csv_path.name} | before_mode=full",
        )


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser for unified-template DPA figure generation."""
    parser = argparse.ArgumentParser(description="Generate unified-template DPA visualizations.")
    parser.add_argument(
        "--mode",
        choices=["engineering", "internal", "all"],
        default="internal",
        help="Visualization mode: 'engineering' (300 DPI PNG + diagnostics/footer), 'internal' (300 DPI PNG + vector PDF), or 'all'.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=VIZ_OUTPUT_DIR,
        help=f"Base output directory for generated figures (default: {VIZ_OUTPUT_DIR}).",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Delete prior timestamped figure artifacts for the current user before writing new ones.",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress printing resolved CLI options and generated file paths.",
    )
    return parser


def run_viz(
    *,
    mode: str = "all",
    out_dir: Path | None = None,
    overwrite: bool = False,
    verbose: bool = True,
) -> dict[str, list[Path]]:
    """Generate engineering and/or internal figures and return paths keyed by mode."""
    set_overwrite_outputs(overwrite)
    target_dir = out_dir if out_dir is not None else VIZ_OUTPUT_DIR
    modes: list[VisualMode] = ["engineering", "internal"] if mode == "all" else [mode]  # type: ignore[list-item]
    generated: dict[str, list[Path]] = {}
    for m in modes:
        mode_paths: list[Path] = []
        for fn in (
            plot_eda_skew_and_zero,
            plot_assumption_diagnostics,
            plot_h2_simpsons_paradox,
            plot_h4_hurdle_contrast,
            plot_effect_size_summary,
        ):
            paths = fn(m, target_dir / m)
            mode_paths.extend(paths)
            if verbose:
                for p in paths:
                    print(f"[{m}] generated {p}")
        generated[m] = mode_paths
    return generated


def main() -> None:
    """CLI entry point for generating engineering and internal DPA figures."""
    args = build_parser().parse_args()
    if not args.quiet:
        print(
            f"[viz] options: mode={args.mode}, out_dir={args.out_dir}, "
            f"overwrite={args.overwrite}, quiet={args.quiet}"
        )
    run_viz(
        mode=args.mode,
        out_dir=args.out_dir,
        overwrite=args.overwrite,
        verbose=not args.quiet,
    )


if __name__ == "__main__":
    main()
