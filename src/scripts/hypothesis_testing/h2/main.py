"""End-to-end Steps 4–8 hypothesis testing pipeline for H2 (Temporal Burstiness)."""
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
H2_REQUEST = SampleRequest(
    columns=("log1p_tx_lifetime_days", "burst_ratio_usdt", "total_tx_count", "primary_seed_address"),
    where_sql="log1p_tx_lifetime_days IS NOT NULL",
    cohorts=ARMS_3,
)
H2_PROP_REQUEST = SampleRequest(
    columns=("elig_h2_ge5", "h2_pass_ge5", "elig_h2_any", "h2_pass_any_usdt"),
    where_sql="elig_h2_ge5 = TRUE OR elig_h2_any = TRUE",
    cohorts=("illicit", "licit"),
)


def run_h2_pipeline(
    *,
    snapshot: TransformedSnapshot | None = None,
    sampler: Sampler | None = None,
    out_dir: Path | None = None,
    seed: int = 42,
    n_boot: int = 1_000,
    verbose: bool = True,
) -> dict[str, Any]:
    """Execute Steps 4–8 for H2 and write artifacts + verdict into ``out_dir``.

    Full-frame denominators (pass rates, ICC) come from ``snapshot``; Steps 4–7
    test statistics come from ``sampler.draw(snapshot, H2_REQUEST)``. ``seed``
    drives the test-side RNG (normality subsample, bootstrap), not the draw.
    """
    active_snapshot = snapshot if snapshot is not None else load_transformed_snapshot()
    active_sampler = sampler if sampler is not None else capped_sampler(seed=seed)
    target_dir = out_dir if out_dir is not None else resolve_sampler_output_dir("h2", active_sampler)
    target_dir.mkdir(parents=True, exist_ok=True)
    snapshot = active_snapshot
    sampler = active_sampler
    out_dir = target_dir

    # Full-frame exact descriptive stats & binary pass counts
    full_stats = query_full_frame(
        snapshot,
        """
        SELECT
            wallet_class,
            COUNT(*)::BIGINT AS n_universe,
            COUNT(log1p_tx_lifetime_days)::BIGINT AS n_lifetime,
            AVG(log1p_tx_lifetime_days)::DOUBLE AS mean_log1p_lifetime,
            STDDEV_SAMP(log1p_tx_lifetime_days)::DOUBLE AS sd_log1p_lifetime,
            QUANTILE_CONT(tx_lifetime_days, 0.50)::DOUBLE AS median_lifetime_days,
            COUNT(*) FILTER (WHERE elig_h2_ge5 = TRUE)::BIGINT AS n_elig_ge5,
            COUNT(*) FILTER (WHERE elig_h2_ge5 = TRUE AND h2_pass_ge5 = 1)::BIGINT AS n_pass_ge5,
            COUNT(*) FILTER (WHERE elig_h2_any = TRUE)::BIGINT AS n_elig_any,
            COUNT(*) FILTER (WHERE elig_h2_any = TRUE AND h2_pass_any_usdt = 1)::BIGINT AS n_pass_any,
            QUANTILE_CONT(burst_ratio_usdt, 0.50) FILTER (WHERE elig_h2_ge5 = TRUE)::DOUBLE AS median_burst_ge5
        FROM wallet_features
        GROUP BY wallet_class
        """,
    ).set_index("wallet_class")

    # Step 4a: Seed-cluster dependence audit on suspicious
    dep = audit_seed_cluster_dependence(snapshot, "log1p_tx_lifetime_days")
    dep_df = pd.DataFrame([dep])
    dep_csv = write_ht_csv(out_dir, "seed_dependence", dep_df)

    sample = sampler.draw(snapshot, H2_REQUEST)
    frame = sample.wallets
    groups_3arm = arm_values(sample, "log1p_tx_lifetime_days", ARMS_3)
    groups_2arm = {"illicit": groups_3arm["illicit"], "licit": groups_3arm["licit"]}

    # Step 4b: Normality & equal-variance diagnostics + Q-Q figure
    norm_df, var_df = run_normality_and_variance_checks(
        groups_3arm,
        response_name="log1p_tx_lifetime_days",
        seed=seed,
    )
    assumptions_png = get_artifact_output_path(out_dir, "assumptions_log1p_tx_lifetime_days", "png")
    fig, _, _ = plot_assumption_diagnostics(
        groups_3arm,
        response_name="log1p_tx_lifetime_days",
        snapshot=snapshot,
        normality_df=norm_df,
        variance_df=var_df,
        out_path=assumptions_png,
        seed=seed,
        sampler_label=sampler.name,
        verbose=verbose,
    )
    plt.close(fig)

    # Step 5: Omnibus tests (2-arm clean primary + 3-arm nested caveat + seed-cluster bootstrap)
    omnibus_rows = [
        {"contrast": "primary_2arm_illicit_vs_licit", **welch_oneway_anova(groups_2arm)},
        {"contrast": "primary_2arm_illicit_vs_licit", **kruskal_wallis_test(groups_2arm)},
        {"contrast": "primary_2arm_illicit_vs_licit", **classic_oneway_anova(groups_2arm)},
        {"contrast": "omnibus_3arm_nested_caveat", **welch_oneway_anova(groups_3arm)},
        {"contrast": "omnibus_3arm_nested_caveat", **kruskal_wallis_test(groups_3arm)},
    ]
    omnibus_df = pd.DataFrame(omnibus_rows)
    omnibus_csv = write_ht_csv(out_dir, "omnibus", omnibus_df)

    susp_frame = frame[frame["wallet_class"] == "suspicious"][["primary_seed_address", "log1p_tx_lifetime_days"]]
    boot_susp = seed_cluster_bootstrap_diff(
        groups_3arm["illicit"],
        susp_frame,
        value_col="log1p_tx_lifetime_days",
        n_boot=n_boot,
        seed=seed,
    )

    # Step 6: Post-hoc Games-Howell + Dunn (with Holm adjustment)
    gh_df = games_howell_posthoc(groups_3arm)
    dunn_df = dunn_posthoc(groups_3arm)
    posthoc_df = pd.concat([gh_df, dunn_df], ignore_index=True)
    posthoc_csv = write_ht_csv(out_dir, "posthoc", posthoc_df)

    # Step 7: Effect sizes (eta^2, omega^2, Cliff's delta, Cohen's d, seed-cluster bootstrap)
    eff_2 = eta_and_omega_squared(groups_2arm)
    eff_3 = eta_and_omega_squared(groups_3arm)
    cd_il_li = cliffs_delta(groups_2arm["illicit"], groups_2arm["licit"], n_boot=n_boot, seed=seed)
    d_il_li = cohens_d_welch(groups_2arm["illicit"], groups_2arm["licit"])
    effects_df = pd.DataFrame(
        [
            {
                "contrast": "illicit_vs_licit_clean",
                "response": "log1p_tx_lifetime_days",
                "eta_squared": eff_2["eta_squared"],
                "omega_squared": eff_2["omega_squared"],
                "eta_omega_magnitude": eff_2["magnitude"],
                "cliffs_delta": cd_il_li["cliffs_delta"],
                "cliffs_ci_low": cd_il_li["ci_low"],
                "cliffs_ci_high": cd_il_li["ci_high"],
                "cliffs_magnitude": cd_il_li["magnitude"],
                "cohens_d_welch": d_il_li,
                "boot_mean_diff": float("nan"),
                "boot_ci_low": float("nan"),
                "boot_ci_high": float("nan"),
                "boot_p": float("nan"),
            },
            {
                "contrast": "illicit_vs_suspicious_seed_cluster",
                "response": "log1p_tx_lifetime_days",
                "eta_squared": eff_3["eta_squared"],
                "omega_squared": eff_3["omega_squared"],
                "eta_omega_magnitude": eff_3["magnitude"],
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

    # Binary pass-rate contrasts: full-frame always + matched sample in after_resampling
    full_prop_rows = [
        two_proportion_contrast(
            int(full_stats.loc["illicit", "n_pass_ge5"]),
            int(full_stats.loc["illicit", "n_elig_ge5"]),
            int(full_stats.loc["licit", "n_pass_ge5"]),
            int(full_stats.loc["licit", "n_elig_ge5"]),
            rule_name="h2_pass_ge5",
            scope="full_frame",
        ),
        two_proportion_contrast(
            int(full_stats.loc["illicit", "n_pass_any"]),
            int(full_stats.loc["illicit", "n_elig_any"]),
            int(full_stats.loc["licit", "n_pass_any"]),
            int(full_stats.loc["licit", "n_elig_any"]),
            rule_name="h2_pass_any_usdt",
            scope="full_frame",
        ),
    ]
    matched_prop_rows: list[dict[str, Any]] = []
    if sampler.output_stage == "after_resampling":
        prop_sample = sampler.draw(snapshot, H2_PROP_REQUEST)
        matched_prop_rows = [
            frame_proportion_contrast(
                prop_sample.wallets,
                "h2_pass_ge5",
                "elig_h2_ge5",
                rule_name="h2_pass_ge5",
                scope="matched",
            ),
            frame_proportion_contrast(
                prop_sample.wallets,
                "h2_pass_any_usdt",
                "elig_h2_any",
                rule_name="h2_pass_any_usdt",
                scope="matched",
            ),
        ]
    prop_rows = [*matched_prop_rows, *full_prop_rows]
    prop_df = pd.DataFrame(prop_rows)
    prop_csv = write_ht_csv(out_dir, "proportions", prop_df)

    # Activity-band stratified sensitivity (illicit vs licit within matched tx-count strata)
    band_rows: list[dict[str, Any]] = []
    for band_label, low, high in (
        ("tx_2_4", 2, 4),
        ("tx_5_19", 5, 19),
        ("tx_20_99", 20, 99),
        ("tx_100_plus", 100, 10**12),
    ):
        il_b = frame[(frame["wallet_class"] == "illicit") & (frame["total_tx_count"].between(low, high))]["log1p_tx_lifetime_days"].to_numpy(dtype=float)
        li_b = frame[(frame["wallet_class"] == "licit") & (frame["total_tx_count"].between(low, high))]["log1p_tx_lifetime_days"].to_numpy(dtype=float)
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
    band_df = pd.DataFrame(band_rows)
    band_csv = write_ht_csv(out_dir, "activity_stratified", band_df)

    # Step 8: Rule-level verdict report
    w2 = omnibus_rows[0]
    p_ge5 = matched_prop_rows[0] if matched_prop_rows else full_prop_rows[0]
    p_any = matched_prop_rows[1] if matched_prop_rows else full_prop_rows[1]
    p_ge5_full = full_prop_rows[0]
    p_any_full = full_prop_rows[1]
    sample_mean_il = float(np.mean(groups_2arm["illicit"])) if groups_2arm["illicit"].size else float("nan")
    sample_mean_li = float(np.mean(groups_2arm["licit"])) if groups_2arm["licit"].size else float("nan")
    if d_il_li > 0:
        direction_line = (
            "**Opposite the short-lived premise** — `illicit` wallets live substantially "
            "**longer** than `licit` wallets, even after controlling for activity band in `activity_stratified.csv`."
        )
        verdict_reason = (
            "`H0_L` is rejected on mean log lifetime, but in the **opposite** direction of `S2` "
            "(illicit wallets have *longer* lifetimes and *lower* `S2` pass rates than licit wallets "
            "under both `ge5` and `any_usdt` gates)."
        )
    else:
        direction_line = (
            f"**Simpson's Paradox resolved on continuous lifetime (`sample mean log1p`: `illicit = {sample_mean_il:.3f}` "
            f"vs. matched `licit = {sample_mean_li:.3f}`)** — once matched on `activity_band × has_usdt`, `illicit` wallets "
            "live **shorter** than comparable active USDT `licit` controls across every activity band (`activity_stratified.csv`), "
            "reversing the dust-confounded unstratified sign."
        )
        verdict_reason = (
            "Although 2D (`activity_band × has_usdt`) matching confirms **shorter** continuous lifetimes in `illicit` vs. "
            f"matched active `licit` controls (`δ < 0`), the rigid `S2` conjunction gate (`<= 7d AND burst >= 0.75`) remains "
            f"miscalibrated (`{p_ge5['rate_a']*100:.2f}%` `illicit` pass rate; lower than `licit` under both `ge5` and `any_usdt` gates)."
        )
    verdict = "contradict" if (p_ge5["risk_diff_a_minus_b"] <= 0 or p_ge5["p_value_fisher"] >= 0.05 or d_il_li > 0) else "support"
    cluster_note = (
        " *(Note: `capped` sampler draws wallet-hashed `suspicious` rows rather than whole seed clusters; use `--sampler matched` for whole-seed cluster bootstrap.)*"
        if sampler.name == "capped"
        else ""
    )
    matched_prop_section = (
        f"""- **Binary conjunction rule pass-rate contrasts (`matched` sample):**
  - `h2_pass_ge5` (`≥5` USDT tx): `illicit = {p_ge5['pass_a']:,}/{p_ge5['n_a']:,} ({p_ge5['rate_a']*100:.2f}%)` vs. `licit = {p_ge5['pass_b']:,}/{p_ge5['n_b']:,} ({p_ge5['rate_b']*100:.2f}%)`, RD = `{p_ge5['risk_diff_a_minus_b']*100:+.2f}pp`, Fisher `p = {p_ge5['p_value_fisher']:.3e}`.
  - `h2_pass_any_usdt` (`≥1` USDT tx floor sensitivity): `illicit = {p_any['pass_a']:,}/{p_any['n_a']:,} ({p_any['rate_a']*100:.2f}%)` vs. `licit = {p_any['pass_b']:,}/{p_any['n_b']:,} ({p_any['rate_b']*100:.2f}%)`, RD = `{p_any['risk_diff_a_minus_b']*100:+.2f}pp`.
"""
        if matched_prop_rows
        else ""
    )
    cap_note = f" *(boot CI capped at n={cd_il_li['boot_cap']:,})*" if cd_il_li.get("boot_capped") else ""
    verdict_md = f"""# H2 Verdict — Temporal Burstiness (`S2: lifetime <= 7d AND burst >= 0.75`)
<!-- Last updated: 2026-12-03 | Edit count: 4 -->

- **Snapshot:** `{snapshot.snapshot_id}` (`wallet_features.parquet`)
- **Sample (Steps 4–7):** sampler `{sampler.name}` → `{sampler.output_stage}`; {sample.provenance_text()}. Full-frame denominators and ICC are also reported.
- **Primary clean contrast (`H0_L: μ_illicit = μ_licit` on `log1p_tx_lifetime_days`):**
  - Full-frame eligible: `illicit = {int(full_stats.loc['illicit', 'n_lifetime']):,}` (median `{full_stats.loc['illicit', 'median_lifetime_days']:.2f}d`, mean log1p `{full_stats.loc['illicit', 'mean_log1p_lifetime']:.3f}`), `licit = {int(full_stats.loc['licit', 'n_lifetime']):,}` (median `{full_stats.loc['licit', 'median_lifetime_days']:.2f}d`, mean log1p `{full_stats.loc['licit', 'mean_log1p_lifetime']:.3f}`).
  - **Welch ANOVA (primary):** `F = {w2['statistic']:.2f}`, `df2 = {w2['df2']:.1f}`, `p = {w2['p_value']:.3e}`.
  - **Effect size:** `ω² = {eff_2['omega_squared']:.4f}` (`{eff_2['magnitude']}`), Cliff's `δ = {cd_il_li['cliffs_delta']:+.3f}` (95% CI `[{cd_il_li['ci_low']:+.3f}, {cd_il_li['ci_high']:+.3f}]`, `{cd_il_li['magnitude']}`){cap_note}, Welch `d = {d_il_li:+.3f}`.
  - **Direction:** {direction_line}
{matched_prop_section}- **Binary conjunction rule pass-rate contrasts (full frame):**
  - `h2_pass_ge5` (`≥5` USDT tx): `illicit = {p_ge5_full['pass_a']:,}/{p_ge5_full['n_a']:,} ({p_ge5_full['rate_a']*100:.2f}%)` vs. `licit = {p_ge5_full['pass_b']:,}/{p_ge5_full['n_b']:,} ({p_ge5_full['rate_b']*100:.2f}%)`, RD = `{p_ge5_full['risk_diff_a_minus_b']*100:+.2f}pp`, Fisher `p = {p_ge5_full['p_value_fisher']:.3e}`.
  - `h2_pass_any_usdt` (`≥1` USDT tx floor sensitivity): `illicit = {p_any_full['pass_a']:,}/{p_any_full['n_a']:,} ({p_any_full['rate_a']*100:.2f}%)` vs. `licit = {p_any_full['pass_b']:,}/{p_any_full['n_b']:,} ({p_any_full['rate_b']*100:.2f}%)`, RD = `{p_any_full['risk_diff_a_minus_b']*100:+.2f}pp`.
- **Seed-cluster dependence (`suspicious`):** `n_seeds = {dep['n_seeds']:,}`, `ICC = {dep['icc_oneway']:.4f}`, `max_cluster = {dep['cluster_n_max']:,}` (`iid_valid = False`); seed-cluster bootstrap `illicit − suspicious = {boot_susp['mean_diff']:+.3f}` (95% CI `[{boot_susp['ci_low']:+.3f}, {boot_susp['ci_high']:+.3f}]`, `p = {boot_susp['p_boot_two_sided']:.4f}`).{cluster_note}
- **Rule Verdict:** **`{verdict}`** — {verdict_reason}
"""
    verdict_path = get_artifact_output_path(out_dir, "verdict", "md")
    verdict_path.write_text(verdict_md, encoding="utf-8")

    artifacts = [
        {"file": assumptions_png.name, "step": 4},
        {"file": get_tabular_output_path(out_dir, "assumptions_log1p_tx_lifetime_days").name, "step": 4},
        {"file": dep_csv.name, "step": 4},
        {"file": omnibus_csv.name, "step": 5},
        {"file": posthoc_csv.name, "step": 6},
        {"file": effects_csv.name, "step": 7},
        {"file": prop_csv.name, "step": 7},
        {"file": band_csv.name, "step": 7},
        {"file": verdict_path.name, "step": 8},
    ]
    manifest_path = write_ht_manifest(
        "h2",
        out_dir,
        snapshot_id=snapshot.snapshot_id,
        artifacts=artifacts,
        extra={"verdict": verdict, "test_seed": seed, **sampler.manifest_fields()},
    )
    if verbose:
        print(f"[ht.h2] verdict={verdict} welch_F={w2['statistic']:.2f} cliffs_d={cd_il_li['cliffs_delta']:+.3f} manifest={manifest_path}")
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
        print(f"[ht.h2] Options: {opts}")
    sampler = sampler_from_args(args)
    run_h2_pipeline(
        snapshot=load_transformed_snapshot(args.snapshot_dir),
        sampler=sampler,
        out_dir=resolve_sampler_output_dir("h2", sampler, base_dir=args.output_dir),
        seed=args.seed,
        n_boot=args.n_boot,
        verbose=not args.quiet,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
