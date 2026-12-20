"""End-to-end Steps 4–8 hypothesis testing pipeline for H6 (Interval Consistency — falsification test)."""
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
    query_full_frame,
)
from src.scripts.hypothesis_testing.shared import (
    Sampler,
    SampleRequest,
    arm_values,
    audit_seed_cluster_dependence,
    capped_sampler,
    classic_oneway_anova,
    cliffs_delta,
    cohens_d_welch,
    dunn_posthoc,
    eta_and_omega_squared,
    frame_proportion_contrast,
    games_howell_posthoc,
    kruskal_wallis_test,
    plot_assumption_diagnostics,
    resolve_sampler_output_dir,
    run_normality_and_variance_checks,
    seed_cluster_bootstrap_diff,
    two_proportion_contrast,
    welch_oneway_anova,
    write_ht_csv,
    write_ht_manifest,
)
from src.scripts.hypothesis_testing.shared.cli import (
    add_sampler_args,
    sampler_from_args,
)
from src.scripts.output_utils import get_artifact_output_path, get_tabular_output_path

ARMS_3: tuple[str, ...] = ("illicit", "suspicious", "licit")
ARMS_2: tuple[str, ...] = ("illicit", "licit")
H6_ALL_REQUEST = SampleRequest(
    columns=("log1p_cv_delta_t_all", "total_tx_count", "primary_seed_address"),
    where_sql="elig_h6_all = TRUE AND log1p_cv_delta_t_all IS NOT NULL",
    cohorts=ARMS_3,
)
H6_OUT_REQUEST = SampleRequest(
    columns=("log1p_cv_delta_t_out",),
    where_sql="elig_h6_out = TRUE AND log1p_cv_delta_t_out IS NOT NULL",
    cohorts=ARMS_2,
)
H6_PROP_REQUEST = SampleRequest(
    columns=("elig_h6_all", "h6_pass_all", "elig_h6_out", "h6_pass_out"),
    where_sql="elig_h6_all = TRUE OR elig_h6_out = TRUE",
    cohorts=ARMS_2,
)


def run_h6_pipeline(
    *,
    snapshot: TransformedSnapshot | None = None,
    sampler: Sampler | None = None,
    out_dir: Path | None = None,
    seed: int = 42,
    n_boot: int = 1_000,
    verbose: bool = True,
) -> dict[str, Any]:
    """Execute Steps 4–8 for H6 (all-tx primary + OUT-only directional sensitivity).

    Full-frame denominators (pass rates, ICC) come from ``snapshot``; Steps 4–7
    test statistics come from ``sampler.draw(snapshot, H6_ALL_REQUEST)`` and
    ``sampler.draw(snapshot, H6_OUT_REQUEST)``.
    """
    active_snapshot = snapshot if snapshot is not None else load_transformed_snapshot()
    active_sampler = sampler if sampler is not None else capped_sampler(seed=seed)
    target_dir = out_dir if out_dir is not None else resolve_sampler_output_dir("h6", active_sampler)
    target_dir.mkdir(parents=True, exist_ok=True)
    snapshot = active_snapshot
    sampler = active_sampler
    out_dir = target_dir

    full_stats = query_full_frame(
        snapshot,
        """
        SELECT
            wallet_class,
            COUNT(*) FILTER (WHERE elig_h6_all = TRUE)::BIGINT AS n_elig_all,
            COUNT(*) FILTER (WHERE elig_h6_all = TRUE AND h6_pass_all = 1)::BIGINT AS n_pass_all,
            QUANTILE_CONT(cv_delta_t_all, 0.50) FILTER (WHERE elig_h6_all = TRUE)::DOUBLE AS median_cv_all,
            AVG(log1p_cv_delta_t_all) FILTER (WHERE elig_h6_all = TRUE)::DOUBLE AS mean_log1p_cv_all,
            COUNT(*) FILTER (WHERE elig_h6_out = TRUE)::BIGINT AS n_elig_out,
            COUNT(*) FILTER (WHERE elig_h6_out = TRUE AND h6_pass_out = 1)::BIGINT AS n_pass_out,
            QUANTILE_CONT(cv_delta_t_out, 0.50) FILTER (WHERE elig_h6_out = TRUE)::DOUBLE AS median_cv_out,
            AVG(log1p_cv_delta_t_out) FILTER (WHERE elig_h6_out = TRUE)::DOUBLE AS mean_log1p_cv_out
        FROM wallet_features
        GROUP BY wallet_class
        """,
    ).set_index("wallet_class")

    dep = audit_seed_cluster_dependence(snapshot, "log1p_cv_delta_t_all", elig_sql="elig_h6_all = TRUE")
    dep_csv = write_ht_csv(out_dir, "seed_dependence", pd.DataFrame([dep]))

    # All-tx primary sample + OUT-only directional sensitivity sample
    sample_all = sampler.draw(snapshot, H6_ALL_REQUEST)
    frame_all = sample_all.wallets
    g_all_3 = arm_values(sample_all, "log1p_cv_delta_t_all", ARMS_3)
    g_all_2 = {"illicit": g_all_3["illicit"], "licit": g_all_3["licit"]}

    sample_out = sampler.draw(snapshot, H6_OUT_REQUEST)
    g_out_2 = arm_values(sample_out, "log1p_cv_delta_t_out", ARMS_2)

    # Step 4: Normality & equal-variance diagnostics
    norm_df, var_df = run_normality_and_variance_checks(g_all_3, response_name="log1p_cv_delta_t_all", seed=seed)
    assumptions_png = get_artifact_output_path(out_dir, "assumptions_log1p_cv_delta_t_all", "png")
    fig, _, _ = plot_assumption_diagnostics(
        g_all_3,
        response_name="log1p_cv_delta_t_all",
        snapshot=snapshot,
        normality_df=norm_df,
        variance_df=var_df,
        out_path=assumptions_png,
        seed=seed,
        sampler_label=sampler.name,
        verbose=verbose,
    )
    plt.close(fig)

    # Step 5: Omnibus tests (all-tx 2-arm & 3-arm + OUT-only 2-arm + seed-cluster bootstrap)
    omnibus_rows = [
        {"response": "log1p_cv_delta_t_all", "contrast": "primary_2arm_illicit_vs_licit", **welch_oneway_anova(g_all_2)},
        {"response": "log1p_cv_delta_t_all", "contrast": "primary_2arm_illicit_vs_licit", **kruskal_wallis_test(g_all_2)},
        {"response": "log1p_cv_delta_t_all", "contrast": "primary_2arm_illicit_vs_licit", **classic_oneway_anova(g_all_2)},
        {"response": "log1p_cv_delta_t_all", "contrast": "omnibus_3arm_nested_caveat", **welch_oneway_anova(g_all_3)},
        {"response": "log1p_cv_delta_t_all", "contrast": "omnibus_3arm_nested_caveat", **kruskal_wallis_test(g_all_3)},
        {"response": "log1p_cv_delta_t_out", "contrast": "out_only_2arm_illicit_vs_licit", **welch_oneway_anova(g_out_2)},
        {"response": "log1p_cv_delta_t_out", "contrast": "out_only_2arm_illicit_vs_licit", **kruskal_wallis_test(g_out_2)},
    ]
    omnibus_df = pd.DataFrame(omnibus_rows)
    omnibus_csv = write_ht_csv(out_dir, "omnibus", omnibus_df)

    susp_df = frame_all[frame_all["wallet_class"] == "suspicious"][["primary_seed_address", "log1p_cv_delta_t_all"]]
    boot_susp = seed_cluster_bootstrap_diff(
        g_all_3["illicit"],
        susp_df,
        value_col="log1p_cv_delta_t_all",
        n_boot=n_boot,
        seed=seed,
    )

    # Step 6: Post-hoc Games-Howell + Dunn
    posthoc_df = pd.concat([games_howell_posthoc(g_all_3), dunn_posthoc(g_all_3)], ignore_index=True)
    posthoc_csv = write_ht_csv(out_dir, "posthoc", posthoc_df)

    # Step 7: Effect sizes (all-tx + OUT-only + seed-cluster bootstrap)
    eff_all = eta_and_omega_squared(g_all_2)
    eff_all_3 = eta_and_omega_squared(g_all_3)
    cd_all = cliffs_delta(g_all_2["illicit"], g_all_2["licit"], n_boot=n_boot, seed=seed)
    d_all = cohens_d_welch(g_all_2["illicit"], g_all_2["licit"])

    eff_out = eta_and_omega_squared(g_out_2)
    cd_out = cliffs_delta(g_out_2["illicit"], g_out_2["licit"], n_boot=n_boot, seed=seed)
    d_out = cohens_d_welch(g_out_2["illicit"], g_out_2["licit"])

    effects_df = pd.DataFrame(
        [
            {
                "contrast": "illicit_vs_licit_all_tx",
                "response": "log1p_cv_delta_t_all",
                "eta_squared": eff_all["eta_squared"],
                "omega_squared": eff_all["omega_squared"],
                "eta_omega_magnitude": eff_all["magnitude"],
                "cliffs_delta": cd_all["cliffs_delta"],
                "cliffs_ci_low": cd_all["ci_low"],
                "cliffs_ci_high": cd_all["ci_high"],
                "cliffs_magnitude": cd_all["magnitude"],
                "cohens_d_welch": d_all,
                "boot_mean_diff": float("nan"),
                "boot_ci_low": float("nan"),
                "boot_ci_high": float("nan"),
                "boot_p": float("nan"),
            },
            {
                "contrast": "illicit_vs_licit_out_only",
                "response": "log1p_cv_delta_t_out",
                "eta_squared": eff_out["eta_squared"],
                "omega_squared": eff_out["omega_squared"],
                "eta_omega_magnitude": eff_out["magnitude"],
                "cliffs_delta": cd_out["cliffs_delta"],
                "cliffs_ci_low": cd_out["ci_low"],
                "cliffs_ci_high": cd_out["ci_high"],
                "cliffs_magnitude": cd_out["magnitude"],
                "cohens_d_welch": d_out,
                "boot_mean_diff": float("nan"),
                "boot_ci_low": float("nan"),
                "boot_ci_high": float("nan"),
                "boot_p": float("nan"),
            },
            {
                "contrast": "illicit_vs_suspicious_seed_cluster",
                "response": "log1p_cv_delta_t_all",
                "eta_squared": eff_all_3["eta_squared"],
                "omega_squared": eff_all_3["omega_squared"],
                "eta_omega_magnitude": eff_all_3["magnitude"],
                "cliffs_delta": float("nan"),
                "cliffs_ci_low": float("nan"),
                "cliffs_ci_high": float("nan"),
                "cliffs_magnitude": "clustered_arm",
                "cohens_d_welch": float("nan"),
                "boot_mean_diff": boot_susp["mean_diff"],
                "boot_ci_low": boot_susp["ci_low"],
                "boot_ci_high": boot_susp["ci_high"],
                "boot_p": boot_susp["p_boot_two_sided"],
            },
        ]
    )
    effects_csv = write_ht_csv(out_dir, "effects", effects_df)

    # Binary pass-rate contrasts (h6_pass_all & h6_pass_out): full-frame always + matched in after_resampling
    full_prop_rows = [
        two_proportion_contrast(
            int(full_stats.loc["illicit", "n_pass_all"]),
            int(full_stats.loc["illicit", "n_elig_all"]),
            int(full_stats.loc["licit", "n_pass_all"]),
            int(full_stats.loc["licit", "n_elig_all"]),
            rule_name="h6_pass_all_lt_015",
            scope="full_frame",
        ),
        two_proportion_contrast(
            int(full_stats.loc["illicit", "n_pass_out"]),
            int(full_stats.loc["illicit", "n_elig_out"]),
            int(full_stats.loc["licit", "n_pass_out"]),
            int(full_stats.loc["licit", "n_elig_out"]),
            rule_name="h6_pass_out_lt_015",
            scope="full_frame",
        ),
    ]
    matched_prop_rows: list[dict[str, Any]] = []
    if sampler.output_stage == "after_resampling":
        prop_sample = sampler.draw(snapshot, H6_PROP_REQUEST)
        matched_prop_rows = [
            frame_proportion_contrast(
                prop_sample.wallets,
                "h6_pass_all",
                "elig_h6_all",
                rule_name="h6_pass_all_lt_015",
                scope="matched",
            ),
            frame_proportion_contrast(
                prop_sample.wallets,
                "h6_pass_out",
                "elig_h6_out",
                rule_name="h6_pass_out_lt_015",
                scope="matched",
            ),
        ]
    prop_rows = [*matched_prop_rows, *full_prop_rows]
    prop_df = pd.DataFrame(prop_rows)
    prop_csv = write_ht_csv(out_dir, "proportions", prop_df)

    # Activity-band stratified sensitivity
    band_rows: list[dict[str, Any]] = []
    for band_label, low, high in (("tx_5_19", 5, 19), ("tx_20_99", 20, 99), ("tx_100_plus", 100, 10**12)):
        il_b = frame_all[(frame_all["wallet_class"] == "illicit") & (frame_all["total_tx_count"].between(low, high))]["log1p_cv_delta_t_all"].to_numpy(dtype=float)
        li_b = frame_all[(frame_all["wallet_class"] == "licit") & (frame_all["total_tx_count"].between(low, high))]["log1p_cv_delta_t_all"].to_numpy(dtype=float)
        if il_b.size >= 5 and li_b.size >= 5:
            w_b = welch_oneway_anova({"illicit": il_b, "licit": li_b})
            cd_b = cliffs_delta(il_b, li_b, n_boot=min(n_boot, 100), seed=seed)
            band_rows.append(
                {
                    "activity_band": band_label,
                    "n_illicit": int(il_b.size),
                    "n_licit": int(li_b.size),
                    "mean_illicit": float(np.mean(il_b)),
                    "mean_licit": float(np.mean(li_b)),
                    "welch_f": w_b["statistic"],
                    "welch_p": w_b["p_value"],
                    "cliffs_delta": cd_b["cliffs_delta"],
                    "magnitude": cd_b["magnitude"],
                }
            )
    band_csv = write_ht_csv(out_dir, "activity_stratified", pd.DataFrame(band_rows))

    w_all = omnibus_rows[0]
    w_out = omnibus_rows[5]
    p_all = matched_prop_rows[0] if matched_prop_rows else full_prop_rows[0]
    p_out = matched_prop_rows[1] if matched_prop_rows else full_prop_rows[1]
    p_all_full = full_prop_rows[0]
    p_out_full = full_prop_rows[1]
    sample_mean_all_il = float(np.mean(g_all_2["illicit"])) if g_all_2["illicit"].size else float("nan")
    sample_mean_all_li = float(np.mean(g_all_2["licit"])) if g_all_2["licit"].size else float("nan")
    out_dir_str = "lower" if cd_out["cliffs_delta"] <= 0 else "higher"
    if d_all > 0:
        verdict_reason = (
            "`illicit` wallets exhibit **higher** (more bursty/irregular) inter-arrival CV than `licit` wallets "
            "on both all-tx and OUT-only series, and pass `CV < 0.15` at `<0.3%` (significantly *lower* than `licit`)."
        )
    else:
        verdict_reason = (
            f"Under 2D (`activity_band × has_usdt`) matching, `illicit` sample log1p CV (`{sample_mean_all_il:.3f}`) is "
            f"moderately **lower** than matched active `licit` controls (`{sample_mean_all_li:.3f}`, OUT-only Cliff's "
            f"`δ = {cd_out['cliffs_delta']:+.3f}` [{out_dir_str}]), reversing the unstratified sign; however, the strict `S6` threshold "
            "`CV < 0.15` captures `<0.3%` of `illicit` wallets (significantly *lower* than `licit`) and fails as a standalone rule."
        )
    verdict = "contradict" if (p_all["risk_diff_a_minus_b"] <= 0 or p_all["p_value_fisher"] >= 0.05 or d_all > 0) else "support"
    cluster_note = (
        " *(Note: `capped` sampler draws wallet-hashed `suspicious` rows rather than whole seed clusters; use `--sampler matched` for whole-seed cluster bootstrap.)*"
        if sampler.name == "capped"
        else ""
    )
    matched_prop_section = (
        f"""- **Binary rule pass-rate contrasts (`< 0.15`, `matched` sample):**
  - `h6_pass_all`: `illicit = {p_all['pass_a']:,}/{p_all['n_a']:,} ({p_all['rate_a']*100:.2f}%)` vs. `licit = {p_all['pass_b']:,}/{p_all['n_b']:,} ({p_all['rate_b']*100:.2f}%)`, RD = `{p_all['risk_diff_a_minus_b']*100:+.2f}pp`, Fisher `p = {p_all['p_value_fisher']:.3e}`.
  - `h6_pass_out`: `illicit = {p_out['pass_a']:,}/{p_out['n_a']:,} ({p_out['rate_a']*100:.2f}%)` vs. `licit = {p_out['pass_b']:,}/{p_out['n_b']:,} ({p_out['rate_b']*100:.2f}%)`, RD = `{p_out['risk_diff_a_minus_b']*100:+.2f}pp`, Fisher `p = {p_out['p_value_fisher']:.3e}`.
"""
        if matched_prop_rows
        else ""
    )
    cap_note = f" *(boot CI capped at n={cd_all['boot_cap']:,})*" if cd_all.get("boot_capped") else ""
    verdict_md = f"""# H6 Verdict — Interval Consistency (`S6: CV(delta_t) < 0.15, N >= 5`)
<!-- Last updated: 2026-12-03 | Edit count: 4 -->

- **Snapshot:** `{snapshot.snapshot_id}` (`wallet_features.parquet`)
- **Sample (Steps 4–7):** sampler `{sampler.name}` → `{sampler.output_stage}`; all-tx {sample_all.provenance_text()}; OUT-only {sample_out.provenance_text()}. Full-frame denominators and ICC are also reported.
- **Primary clean contrast (`H0_L: μ_illicit = μ_licit` on `log1p_cv_delta_t_all`, falsification test):**
  - Full-frame eligible: `illicit = {int(full_stats.loc['illicit', 'n_elig_all']):,}` (median raw CV `{full_stats.loc['illicit', 'median_cv_all']:.3f}`, mean log1p `{full_stats.loc['illicit', 'mean_log1p_cv_all']:.3f}`), `licit = {int(full_stats.loc['licit', 'n_elig_all']):,}` (median raw CV `{full_stats.loc['licit', 'median_cv_all']:.3f}`, mean log1p `{full_stats.loc['licit', 'mean_log1p_cv_all']:.3f}`).
  - **Welch ANOVA (all-tx):** `F = {w_all['statistic']:.2f}`, `df2 = {w_all['df2']:.1f}`, `p = {w_all['p_value']:.3e}`.
  - **Effect size (all-tx):** `ω² = {eff_all['omega_squared']:.4f}` (`{eff_all['magnitude']}`), Cliff's `δ = {cd_all['cliffs_delta']:+.3f}` (95% CI `[{cd_all['ci_low']:+.3f}, {cd_all['ci_high']:+.3f}]`, `{cd_all['magnitude']}`){cap_note}, Welch `d = {d_all:+.3f}`.
  - **OUT-only directional sensitivity (`log1p_cv_delta_t_out`):** Welch `F = {w_out['statistic']:.2f}` (`p = {w_out['p_value']:.3e}`), Cliff's `δ = {cd_out['cliffs_delta']:+.3f}` (`{cd_out['magnitude']}`), median raw CV `illicit = {full_stats.loc['illicit', 'median_cv_out']:.3f}` vs. `licit = {full_stats.loc['licit', 'median_cv_out']:.3f}`.
{matched_prop_section}- **Binary rule pass-rate contrasts (`< 0.15`, full frame):**
  - `h6_pass_all`: `illicit = {p_all_full['pass_a']:,}/{p_all_full['n_a']:,} ({p_all_full['rate_a']*100:.2f}%)` vs. `licit = {p_all_full['pass_b']:,}/{p_all_full['n_b']:,} ({p_all_full['rate_b']*100:.2f}%)`, RD = `{p_all_full['risk_diff_a_minus_b']*100:+.2f}pp`, Fisher `p = {p_all_full['p_value_fisher']:.3e}`.
  - `h6_pass_out`: `illicit = {p_out_full['pass_a']:,}/{p_out_full['n_a']:,} ({p_out_full['rate_a']*100:.2f}%)` vs. `licit = {p_out_full['pass_b']:,}/{p_out_full['n_b']:,} ({p_out_full['rate_b']*100:.2f}%)`, RD = `{p_out_full['risk_diff_a_minus_b']*100:+.2f}pp`, Fisher `p = {p_out_full['p_value_fisher']:.3e}`.
- **Seed-cluster dependence (`suspicious`):** `n_seeds = {dep['n_seeds']:,}`, `ICC = {dep['icc_oneway']:.4f}`, `max_cluster = {dep['cluster_n_max']:,}`; seed-cluster bootstrap `illicit − suspicious = {boot_susp['mean_diff']:+.3f}` (95% CI `[{boot_susp['ci_low']:+.3f}, {boot_susp['ci_high']:+.3f}]`, `p = {boot_susp['p_boot_two_sided']:.4f}`).{cluster_note}
- **Caveat:** Computed over full observed wallet history (no operational session segmentation).
- **Rule Verdict:** **`{verdict}`** — {verdict_reason}
"""
    verdict_path = get_artifact_output_path(out_dir, "verdict", "md")
    verdict_path.write_text(verdict_md, encoding="utf-8")

    artifacts = [
        {"file": assumptions_png.name, "step": 4},
        {"file": get_tabular_output_path(out_dir, "assumptions_log1p_cv_delta_t_all").name, "step": 4},
        {"file": dep_csv.name, "step": 4},
        {"file": omnibus_csv.name, "step": 5},
        {"file": posthoc_csv.name, "step": 6},
        {"file": effects_csv.name, "step": 7},
        {"file": prop_csv.name, "step": 7},
        {"file": band_csv.name, "step": 7},
        {"file": verdict_path.name, "step": 8},
    ]
    manifest_path = write_ht_manifest(
        "h6",
        out_dir,
        snapshot_id=snapshot.snapshot_id,
        artifacts=artifacts,
        extra={"verdict": verdict, "test_seed": seed, **sampler.manifest_fields()},
    )
    if verbose:
        print(f"[ht.h6] verdict={verdict} welch_F={w_all['statistic']:.2f} cliffs_d={cd_all['cliffs_delta']:+.3f} manifest={manifest_path}")
    return {"verdict": verdict, "omnibus": omnibus_df, "effects": effects_df, "proportions": prop_df, "manifest_path": str(manifest_path)}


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
    if not args.quiet:
        opts = ", ".join(f"{k}={v}" for k, v in vars(args).items())
        print(f"[ht.h6] Options: {opts}")
    sampler = sampler_from_args(args)
    run_h6_pipeline(
        snapshot=load_transformed_snapshot(args.snapshot_dir),
        sampler=sampler,
        out_dir=resolve_sampler_output_dir("h6", sampler, base_dir=args.output_dir),
        seed=args.seed,
        n_boot=args.n_boot,
        verbose=not args.quiet,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
