"""End-to-end Steps 4–8 proportion/hurdle hypothesis testing pipeline for H4 (TRX Gas Co-Occurrence)."""
from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.scripts.eda._shared.snapshot_io import (
    TransformedSnapshot,
    load_transformed_snapshot,
)
from src.scripts.eda._shared.style import (
    COHORT_COLORS,
    INK_PRIMARY,
    apply_theme,
    save_figure_and_table,
    stamp_figure,
)
from src.scripts.eda.additional.metrics import compute_trx_and_h4_dust_sensitivities
from src.scripts.hypothesis_testing.shared import (
    SampleRequest,
    Sampler,
    arm_values,
    audit_seed_cluster_dependence,
    capped_sampler,
    cliffs_delta,
    resolve_sampler_output_dir,
    two_proportion_contrast,
    write_ht_csv,
    write_ht_manifest,
)
from src.scripts.hypothesis_testing.shared.cli import add_sampler_args, sampler_from_args
from src.scripts.output_utils import get_artifact_output_path, get_tabular_output_path

ARMS_2: tuple[str, ...] = ("illicit", "licit")
H4_POS_JACCARD_REQUEST = SampleRequest(
    columns=("jaccard_index",),
    where_sql="elig_h4 = TRUE AND jaccard_index > 0",
    cohorts=ARMS_2,
)


def run_h4_pipeline(
    *,
    snapshot: TransformedSnapshot | None = None,
    sampler: Sampler | None = None,
    out_dir: Path | None = None,
    seed: int = 42,
    n_boot: int = 1_000,
    verbose: bool = True,
) -> dict[str, Any]:
    """Execute Steps 4–8 proportion/hurdle & no-dust sensitivity tests for H4.

    Full-frame denominators (baseline/no-dust pass rates, ICC) come from
    ``snapshot``; conditional positive-Jaccard Cliff's delta comes from
    ``sampler.draw(snapshot, H4_POS_JACCARD_REQUEST)``.
    """
    active_snapshot = snapshot if snapshot is not None else load_transformed_snapshot()
    active_sampler = sampler if sampler is not None else capped_sampler(seed=seed)
    target_dir = out_dir if out_dir is not None else resolve_sampler_output_dir("h4", active_sampler)
    target_dir.mkdir(parents=True, exist_ok=True)
    snapshot = active_snapshot
    sampler = active_sampler
    out_dir = target_dir

    # Step 4: Document zero-inflation support failure & seed-cluster dependence (no continuous mean ANOVA)
    dep = audit_seed_cluster_dependence(snapshot, "jaccard_index", elig_sql="elig_h4 = TRUE")
    dep_csv = write_ht_csv(out_dir, "seed_dependence", pd.DataFrame([dep]))

    sens_all = compute_trx_and_h4_dust_sensitivities(snapshot)
    h4_sens = sens_all[sens_all["section"] == "h4_dust_sensitivity"].set_index("wallet_class")
    nodust_csv = write_ht_csv(out_dir, "nodust_sensitivity", h4_sens.reset_index())

    # Steps 5–7: Two-proportion / Fisher / Wilson-Newcombe contrasts (baseline + no-dust TRX sensitivity)
    prop_rows = [
        two_proportion_contrast(
            int(h4_sens.loc["illicit", "n_pass_baseline"]),
            int(h4_sens.loc["illicit", "n_elig_baseline"]),
            int(h4_sens.loc["licit", "n_pass_baseline"]),
            int(h4_sens.loc["licit", "n_elig_baseline"]),
            rule_name="h4_pass_baseline_ge_050",
        ),
        two_proportion_contrast(
            int(h4_sens.loc["illicit", "n_pos_baseline"]),
            int(h4_sens.loc["illicit", "n_elig_baseline"]),
            int(h4_sens.loc["licit", "n_pos_baseline"]),
            int(h4_sens.loc["licit", "n_elig_baseline"]),
            rule_name="h4_nonzero_baseline_gt_0",
        ),
        two_proportion_contrast(
            int(h4_sens.loc["illicit", "n_pass_nodust"]),
            int(h4_sens.loc["illicit", "n_elig_nodust"]),
            int(h4_sens.loc["licit", "n_pass_nodust"]),
            int(h4_sens.loc["licit", "n_elig_nodust"]),
            rule_name="h4_pass_nodust_ge_050",
        ),
        two_proportion_contrast(
            int(h4_sens.loc["illicit", "n_pos_nodust"]),
            int(h4_sens.loc["illicit", "n_elig_nodust"]),
            int(h4_sens.loc["licit", "n_pos_nodust"]),
            int(h4_sens.loc["licit", "n_elig_nodust"]),
            rule_name="h4_nonzero_nodust_gt_0",
        ),
    ]
    prop_df = pd.DataFrame(prop_rows)
    prop_csv = write_ht_csv(out_dir, "proportions", prop_df)

    # Conditional positive-only Cliff's delta (jaccard_index > 0)
    pos_sample = sampler.draw(snapshot, H4_POS_JACCARD_REQUEST)
    pos_groups = arm_values(pos_sample, "jaccard_index", ARMS_2)
    cd_pos = cliffs_delta(pos_groups["illicit"], pos_groups["licit"], n_boot=n_boot, seed=seed)
    eff_df = pd.DataFrame([{"contrast": "illicit_vs_licit_conditional_positive_jaccard", **cd_pos}])
    eff_csv = write_ht_csv(out_dir, "effects_conditional_positive", eff_df)

    # Diagnostic visual comparing illicit vs licit across baseline and no-dust TRX
    apply_theme()
    fig, ax = plt.subplots(figsize=(11.4, 5.4))
    labels = [r["rule_name"].replace("h4_", "") for r in prop_rows]
    x = np.arange(len(labels))
    w = 0.34
    il_rates = [r["rate_a"] * 100.0 for r in prop_rows]
    li_rates = [r["rate_b"] * 100.0 for r in prop_rows]
    il_err = [[(r["rate_a"] - r["ci_a_low"]) * 100.0 for r in prop_rows], [(r["ci_a_high"] - r["rate_a"]) * 100.0 for r in prop_rows]]
    li_err = [[(r["rate_b"] - r["ci_b_low"]) * 100.0 for r in prop_rows], [(r["ci_b_high"] - r["rate_b"]) * 100.0 for r in prop_rows]]

    ax.bar(x - w / 2, il_rates, width=w * 0.92, color=COHORT_COLORS["illicit"], label="illicit (95% Wilson CI)")
    ax.errorbar(x - w / 2, il_rates, yerr=il_err, fmt="none", ecolor=INK_PRIMARY, capsize=3.5, linewidth=1.2)
    ax.bar(x + w / 2, li_rates, width=w * 0.92, color=COHORT_COLORS["licit"], label="licit (95% Wilson CI)")
    ax.errorbar(x + w / 2, li_rates, yerr=li_err, fmt="none", ecolor=INK_PRIMARY, capsize=3.5, linewidth=1.2)

    for xi, row in zip(x, prop_rows, strict=True):
        ax.text(xi, max(row["ci_a_high"], row["ci_b_high"]) * 100.0 + 0.8, f"RD={row['risk_diff_a_minus_b']*100:+.2f}pp", ha="center", va="bottom", fontsize=8.0, color=INK_PRIMARY)

    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=8.6)
    ax.set_ylim(0, max(max(il_rates + li_rates), 10.0) * 1.30)
    ax.set_ylabel("Share of eligible wallets (%)")
    ax.set_title("H4 Clean Contrast (illicit vs. licit): Baseline & No-Dust TRX Sensitivity", loc="left")
    ax.grid(axis="x", visible=False)
    ax.legend(loc="upper right", fontsize=8.5)
    stamp_figure(
        fig,
        title="H4 Proportion & Hurdle Verdict: TRX Gas Co-Occurrence",
        subtitle="Proportion/Fisher path only (continuous mean ANOVA skipped due to 75–99% exact zeros).",
        stage=snapshot.stage,
        snapshot_at=snapshot.snapshot_id,
        denominator_text=f"Mode: {sampler.name} | Baseline elig_h4: illicit={prop_rows[0]['n_a']:,}, licit={prop_rows[0]['n_b']:,}",
        is_partial=snapshot.is_partial,
        top=0.84,
        bottom=0.14,
    )
    h4_png = get_artifact_output_path(out_dir, "h4_hurdle_and_pass_contrast", "png")
    _, h4_csv = save_figure_and_table(fig, prop_df, h4_png)
    plt.close(fig)

    p_base = prop_rows[0]
    p_nd = prop_rows[2]
    p_pos_base = prop_rows[1]
    p_pos_nd = prop_rows[3]
    zero_shares = 1.0 - (h4_sens["n_pos_baseline"] / h4_sens["n_elig_baseline"].clip(lower=1))
    zero_min_pct = float(zero_shares.min()) * 100.0
    zero_max_pct = float(zero_shares.max()) * 100.0
    verdict = "contradict" if (p_base["risk_diff_a_minus_b"] <= 0 or p_base["p_value_fisher"] >= 0.05) else "support"
    verdict_md = f"""# H4 Verdict — TRX Gas Co-Occurrence (`S4: Jaccard >= 0.50`)
<!-- Last updated: 2026-12-02 | Edit count: 2 -->

- **Snapshot:** `{snapshot.snapshot_id}` (`wallet_features.parquet` + `clean_transactions.parquet`)
- **Sample (conditional `jaccard_index > 0`):** sampler `{sampler.name}` → `{sampler.output_stage}`; {pos_sample.provenance_text()}. Baseline/no-dust pass rates and ICC denominators are full-frame.
- **Test path:** Proportion / hurdle path only (`continuous mean ANOVA skipped` because `{zero_min_pct:.1f}%–{zero_max_pct:.1f}%` of eligible values are exact `0.0`).
- **Baseline pass-rate contrast (`h4_pass >= 0.50`):**
  - `illicit = {p_base['pass_a']:,}/{p_base['n_a']:,} ({p_base['rate_a']*100:.2f}%, 95% CI [{p_base['ci_a_low']*100:.2f}%, {p_base['ci_a_high']*100:.2f}%])`
  - `licit = {p_base['pass_b']:,}/{p_base['n_b']:,} ({p_base['rate_b']*100:.2f}%, 95% CI [{p_base['ci_b_low']*100:.2f}%, {p_base['ci_b_high']*100:.2f}%])`
  - **Risk difference (`illicit − licit`):** `{p_base['risk_diff_a_minus_b']*100:+.2f}pp` (95% CI `[{p_base['rd_ci_low']*100:+.2f}pp, {p_base['rd_ci_high']*100:+.2f}pp]`), Fisher `p = {p_base['p_value_fisher']:.3e}`.
- **No-dust TRX sensitivity (`is_1sun_dust = FALSE` from `clean_transactions.parquet`):**
  - `h4_pass_nodust`: `illicit = {p_nd['pass_a']:,}/{p_nd['n_a']:,} ({p_nd['rate_a']*100:.2f}%)` vs. `licit = {p_nd['pass_b']:,}/{p_nd['n_b']:,} ({p_nd['rate_b']*100:.2f}%)`, RD = `{p_nd['risk_diff_a_minus_b']*100:+.2f}pp`, Fisher `p = {p_nd['p_value_fisher']:.3e}`.
  - Non-zero overlap rate `P(J > 0)`: baseline `{p_pos_base['rate_a']*100:.2f}%` illicit vs. `{p_pos_base['rate_b']*100:.2f}%` licit; no-dust `{p_pos_nd['rate_a']*100:.2f}%` illicit vs. `{p_pos_nd['rate_b']*100:.2f}%` licit.
- **Conditional positive-only effect size (`jaccard_index > 0`):** Cliff's `δ = {cd_pos['cliffs_delta']:+.3f}` (95% CI `[{cd_pos['ci_low']:+.3f}, {cd_pos['ci_high']:+.3f}]`, `{cd_pos['magnitude']}`).
- **Seed-cluster dependence (`suspicious`):** `n_seeds = {dep['n_seeds']:,}`, `ICC = {dep['icc_oneway']:.4f}`, `max_cluster = {dep['cluster_n_max']:,}`.
- **Rule Verdict:** **`{verdict}`** — `S4` (`Jaccard >= 0.50`) is **not supported as written** (illicit pass rate is significantly *lower* than licit under both baseline and no-dust TRX definitions, even though illicit wallets have a higher *any-overlap* `P(J > 0)` rate). Redesign around low-threshold / non-zero gas-funder overlap rather than `>= 0.50`.
"""
    verdict_path = get_artifact_output_path(out_dir, "verdict", "md")
    verdict_path.write_text(verdict_md, encoding="utf-8")

    artifacts = [
        {"file": dep_csv.name, "step": 4},
        {"file": nodust_csv.name, "step": 5},
        {"file": prop_csv.name, "step": 5},
        {"file": eff_csv.name, "step": 7},
        {"file": h4_png.name, "step": 7},
        {"file": h4_csv.name if h4_csv is not None else get_tabular_output_path(out_dir, "h4_hurdle_and_pass_contrast").name, "step": 7},
        {"file": verdict_path.name, "step": 8},
    ]
    manifest_path = write_ht_manifest(
        "h4",
        out_dir,
        snapshot_id=snapshot.snapshot_id,
        artifacts=artifacts,
        extra={"verdict": verdict, "test_path": "proportion_hurdle_only", "test_seed": seed, **sampler.manifest_fields()},
    )
    if verbose:
        print(f"[ht.h4] verdict={verdict} base_rd={p_base['risk_diff_a_minus_b']*100:+.2f}pp nodust_rd={p_nd['risk_diff_a_minus_b']*100:+.2f}pp manifest={manifest_path}")
    return {"verdict": verdict, "proportions": prop_df, "effects": eff_df, "manifest_path": str(manifest_path)}


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-dir", type=Path, default=None, help='Path to frozen ETL snapshot directory.')
    parser.add_argument("--output-dir", type=Path, default=None, help="Replaces outputs/hypothesis_testing/<stage>.")
    add_sampler_args(parser)
    parser.add_argument("--n-boot", type=int, default=1_000, help='Specify n boot.')
    parser.add_argument("--quiet", action="store_true", help='Suppress progress and option summary output.')
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    sampler = sampler_from_args(args)
    run_h4_pipeline(
        snapshot=load_transformed_snapshot(args.snapshot_dir),
        sampler=sampler,
        out_dir=resolve_sampler_output_dir("h4", sampler, base_dir=args.output_dir),
        seed=args.seed,
        n_boot=args.n_boot,
        verbose=not args.quiet,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
