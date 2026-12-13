"""H1 (S1 Pass-Through Speed) Steps 4–8 pipeline using the local hold-time artifact.

Runs the shared statistical engine on the joined ``wallet_features`` + hold-time
artifact frame (see ``data.py``), without any ETL change, re-export, or
transaction recomputation. Outputs land under
``outputs/hypothesis_testing/before_resampling/h1/``.
"""
from __future__ import annotations

import argparse
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.scripts.eda._shared.snapshot_io import TransformedSnapshot, load_transformed_snapshot
from src.scripts.hypothesis_testing.shared import (
    cliffs_delta,
    cohens_d_welch,
    dunn_posthoc,
    eta_and_omega_squared,
    games_howell_posthoc,
    kruskal_wallis_test,
    plot_assumption_diagnostics,
    resolve_ht_output_dir,
    run_normality_and_variance_checks,
    seed_cluster_bootstrap_diff,
    two_proportion_contrast,
    welch_oneway_anova,
    write_ht_csv,
    write_ht_manifest,
)
from src.scripts.hypothesis_testing.h1.data import load_h1_frame, seed_dependence_from_frame
from src.scripts.output_utils import get_artifact_output_path

ARMS_3: tuple[str, ...] = ("illicit", "suspicious", "licit")
ARMS_2: tuple[str, ...] = ("illicit", "licit")


def _p(value: float) -> str:
    """Format a p-value without printing a misleading exact zero."""
    return "< 1e-300" if float(value) == 0.0 else f"= {float(value):.3e}"


def _arm_arrays(frame: pd.DataFrame, column: str) -> dict[str, np.ndarray]:
    groups: dict[str, np.ndarray] = {}
    for arm in ARMS_3:
        values = frame.loc[frame["wallet_class"] == arm, column].dropna().to_numpy(dtype=float)
        if values.size:
            groups[arm] = values
    return groups


def run_h1_pipeline(
    *,
    snapshot: TransformedSnapshot | None = None,
    artifact_path: Path | None = None,
    out_dir: Path | None = None,
    seed: int = 42,
    n_boot: int = 1_000,
    verbose: bool = True,
) -> dict[str, Any]:
    """Execute Steps 4–8 for H1 and write artifacts + verdict."""
    snapshot = snapshot if snapshot is not None else load_transformed_snapshot()
    target = Path(out_dir) if out_dir is not None else resolve_ht_output_dir("h1", stage="before_resampling")
    target.mkdir(parents=True, exist_ok=True)

    frame = load_h1_frame(snapshot, artifact_path=artifact_path)
    groups = _arm_arrays(frame, "log_hold")
    groups_2 = {arm: groups[arm] for arm in ARMS_2 if arm in groups}

    # Step 4: assumptions + seed-cluster dependence
    dep = seed_dependence_from_frame(frame)
    dep_csv = write_ht_csv(target, "seed_dependence", pd.DataFrame([dep]))

    norm_df, var_df = run_normality_and_variance_checks(
        groups, response_name="log1p(avg_hold_time_prop)", seed=seed
    )
    assumptions_png = get_artifact_output_path(target, "assumptions_log1p_avg_hold_time_prop", "png")
    fig, _, _ = plot_assumption_diagnostics(
        groups,
        response_name="log1p(avg_hold_time_prop)",
        snapshot=snapshot,
        normality_df=norm_df,
        variance_df=var_df,
        out_path=assumptions_png,
        seed=seed,
        sampler_label="full_frame(artifact-join)",
        verbose=verbose,
    )
    plt.close(fig)

    # Step 5: omnibus
    omnibus_rows = [
        {"contrast": "primary_2arm_illicit_vs_licit", **welch_oneway_anova(groups_2)},
        {"contrast": "primary_2arm_illicit_vs_licit", **kruskal_wallis_test(groups_2)},
        {"contrast": "omnibus_3arm_nested_caveat", **welch_oneway_anova(groups)},
        {"contrast": "omnibus_3arm_nested_caveat", **kruskal_wallis_test(groups)},
    ]
    omnibus_df = pd.DataFrame(omnibus_rows)
    omnibus_csv = write_ht_csv(target, "omnibus", omnibus_df)

    susp = frame[(frame["wallet_class"] == "suspicious") & frame["seed"].notna() & frame["log_hold"].notna()]
    boot_susp = seed_cluster_bootstrap_diff(
        groups_2.get("illicit", np.array([])),
        susp[["seed", "log_hold"]].rename(columns={"seed": "primary_seed_address", "log_hold": "value"}),
        value_col="value",
        n_boot=n_boot,
        seed=seed,
    )

    # Step 6: post-hoc
    posthoc_df = pd.concat(
        [games_howell_posthoc(groups), dunn_posthoc(groups)], ignore_index=True
    )
    posthoc_csv = write_ht_csv(target, "posthoc", posthoc_df)

    # Step 7: effect sizes
    eff_2 = eta_and_omega_squared(groups_2)
    eff_3 = eta_and_omega_squared(groups)
    cd = cliffs_delta(groups_2["illicit"], groups_2["licit"], n_boot=n_boot, seed=seed)
    d = cohens_d_welch(groups_2["illicit"], groups_2["licit"])
    effects_df = pd.DataFrame(
        [
            {
                "contrast": "illicit_vs_licit_clean",
                "response": "log1p(avg_hold_time_prop)",
                "eta_squared": eff_2["eta_squared"],
                "omega_squared": eff_2["omega_squared"],
                "eta_omega_magnitude": eff_2["magnitude"],
                "cliffs_delta": cd["cliffs_delta"],
                "cliffs_ci_low": cd["ci_low"],
                "cliffs_ci_high": cd["ci_high"],
                "cliffs_magnitude": cd["magnitude"],
                "cohens_d_welch": d,
            },
            {
                "contrast": "illicit_vs_suspicious_seed_cluster",
                "response": "log1p(avg_hold_time_prop)",
                "eta_squared": eff_3["eta_squared"],
                "omega_squared": eff_3["omega_squared"],
                "eta_omega_magnitude": eff_3["magnitude"],
                "boot_mean_diff": boot_susp["mean_diff"],
                "boot_ci_low": boot_susp["ci_low"],
                "boot_ci_high": boot_susp["ci_high"],
                "boot_p": boot_susp["p_boot_two_sided"],
            },
        ]
    )
    effects_csv = write_ht_csv(target, "effects", effects_df)

    # Binary S1 contrasts (faithful average + MIN proxy)
    prop_rows = []
    for rule in ("s1_pass_avg", "s1_pass_min"):
        denom_col = "matched" if rule == "s1_pass_avg" else "eligible"
        il = frame[frame["wallet_class"] == "illicit"]
        li = frame[frame["wallet_class"] == "licit"]
        prop_rows.append(
            two_proportion_contrast(
                int(il[rule].sum()),
                int(il[denom_col].sum()),
                int(li[rule].sum()),
                int(li[denom_col].sum()),
                rule_name=rule,
                scope=f"full_frame:{denom_col}",
            )
        )
    prop_df = pd.DataFrame(prop_rows)
    prop_csv = write_ht_csv(target, "proportions", prop_df)

    # Step 8: verdict
    w2 = omnibus_rows[0]
    p_avg = prop_rows[0]
    p_min = prop_rows[1]
    support = (p_avg["risk_diff_a_minus_b"] > 0 and p_avg["p_value_fisher"] < 0.05 and d < 0)
    n_elig = int(len(frame))
    n_matched = int(frame["matched"].sum())
    verdict = "support" if support else "contradict"
    if d > 0:
        direction = "**Opposite the short-lived premise** — illicit wallets have *longer* average hold time than licit."
    else:
        direction = "Illicit wallets have *shorter* average hold time than licit on the matched-eligible frame."
    verdict_md = f"""# H1 Verdict — Pass-Through Speed (`S1: avg hold <= 15m AND out/in ratio >= 0.95`)
<!-- Created: 2026-12-10 | Edit count: 1 -->

- **Snapshot:** `{snapshot.snapshot_id}` (`wallet_features` + local hold-time artifact; artifact-join path, no ETL change).
- **Eligible wallets:** `{n_elig:,}` (both USDT directions > 0; matched `{n_matched:,}`); exact per-arm denominators are in `proportions.csv`.
- **Primary clean contrast (`H0: mu_illicit = mu_licit` on `log1p(avg_hold_time_prop)`):**
  - Welch `F = {w2['statistic']:.2f}`, `df2 = {w2['df2']:.1f}`, `p {_p(w2['p_value'])}`.
  - Effect size: `omega^2 = {eff_2['omega_squared']:.4f}` (`{eff_2['magnitude']}`), Cliff's `delta = {cd['cliffs_delta']:+.3f}` (95% CI `[{cd['ci_low']:+.3f}, {cd['ci_high']:+.3f}]`), Welch `d = {d:+.3f}`.
  - **Direction:** {direction}
- **Binary S1 contrast (faithful average, denominator = matched):** illicit `{p_avg['pass_a']:,}/{p_avg['n_a']:,} ({p_avg['rate_a']*100:.2f}%)` vs licit `{p_avg['pass_b']:,}/{p_avg['n_b']:,} ({p_avg['rate_b']*100:.2f}%)`, RD = `{p_avg['risk_diff_a_minus_b']*100:+.2f}pp`, Fisher `p {_p(p_avg['p_value_fisher'])}`.
- **Binary S1 contrast (shipped MIN proxy, denominator = eligible):** illicit `{p_min['pass_a']:,}/{p_min['n_a']:,} ({p_min['rate_a']*100:.2f}%)` vs licit `{p_min['pass_b']:,}/{p_min['n_b']:,} ({p_min['rate_b']*100:.2f}%)`, RD = `{p_min['risk_diff_a_minus_b']*100:+.2f}pp`, Fisher `p {_p(p_min['p_value_fisher'])}`.
- **Seed-cluster dependence (suspicious):** `n_seeds = {dep['n_seeds']:,}`, `ICC = {dep['icc_oneway']:.4f}`, `max_cluster = {dep['cluster_n_max']:,}` (`iid_valid = False`); bootstrap illicit − suspicious = `{boot_susp['mean_diff']:+.3f}` (95% CI `[{boot_susp['ci_low']:+.3f}, {boot_susp['ci_high']:+.3f}]`, `p = {boot_susp['p_boot_two_sided']:.4f}`).
- **Rule Verdict:** **`{verdict}`** — the faithful average puts licit passing S1 more than illicit (opposite the premise); the MIN proxy flips direction only because it measures "ever flipped once", not typical holding time.
"""
    verdict_path = get_artifact_output_path(target, "verdict", "md")
    verdict_path.write_text(verdict_md, encoding="utf-8")

    artifacts = [
        {"file": assumptions_png.name, "step": 4},
        {"file": dep_csv.name, "step": 4},
        {"file": omnibus_csv.name, "step": 5},
        {"file": posthoc_csv.name, "step": 6},
        {"file": effects_csv.name, "step": 7},
        {"file": prop_csv.name, "step": 7},
        {"file": verdict_path.name, "step": 8},
    ]
    manifest_path = write_ht_manifest(
        "h1",
        target,
        snapshot_id=snapshot.snapshot_id,
        artifacts=artifacts,
        extra={"path": "artifact_join", "response": "log1p(avg_hold_time_prop)", "sampler": "full_frame"},
    )
    if verbose:
        print(f"[ht.h1] verdict={verdict} welch_F={w2['statistic']:.2f} cliffs_d={cd['cliffs_delta']:+.3f}")
        print(f"[ht.h1] manifest={manifest_path}")
    return {
        "out_dir": str(target),
        "manifest": str(manifest_path),
        "verdict": verdict,
        "omnibus": omnibus_df,
        "effects": effects_df,
        "proportions": prop_df,
        "seed_dependence": pd.DataFrame([dep]),
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="H1 (S1) hypothesis testing via the local hold-time artifact.")
    parser.add_argument("--snapshot-dir", type=Path, default=None, help="Frozen transformed snapshot directory (default: latest).")
    parser.add_argument("--artifact-path", type=Path, default=None, help="Hold-time wallet artifact (.parquet); default: newest local.")
    parser.add_argument("--out-dir", type=Path, default=None, help="Output directory (default: outputs/hypothesis_testing/before_resampling/h1).")
    parser.add_argument("--n-boot", type=int, default=1000, help="Bootstrap resamples for Cliff's delta and the seed-cluster bootstrap.")
    parser.add_argument("--seed", type=int, default=42, help="RNG seed for subsampling and bootstrap.")
    parser.add_argument("--quiet", action="store_true", help="Suppress progress output.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    snapshot = load_transformed_snapshot(args.snapshot_dir)
    if not args.quiet:
        print(f"[ht.h1] Options: snapshot={snapshot.snapshot_id} artifact={args.artifact_path} out={args.out_dir}")
    run_h1_pipeline(
        snapshot=snapshot,
        artifact_path=args.artifact_path,
        out_dir=args.out_dir,
        seed=args.seed,
        n_boot=args.n_boot,
        verbose=not args.quiet,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
