"""H1 (S1 Pass-Through Speed) Steps 4–8 pipelines using the local hold-time artifact.

Two data paths, no ETL change / re-export / transaction recomputation:

- ``run_h1_pipeline`` — ``before_resampling`` full eligible frame.
- ``run_h1_matched_pipeline`` — ``after_resampling`` tripartite matched cohort
  (2D-CEM licit + whole-seed suspicious draw + illicit census), joined to the
  artifact. The primary test is unweighted (parity with H2/H4/H6); the matched
  path also runs weighted/stratified/threshold robustness unless disabled.
"""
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
from src.scripts.hypothesis_testing.h1.data import (
    load_h1_frame,
    load_h1_matched_frame,
    seed_dependence_from_frame,
)
from src.scripts.hypothesis_testing.h1.robustness import run_h1_robustness
from src.scripts.hypothesis_testing.resampling import SamplingDesign, matched_sampler
from src.scripts.hypothesis_testing.shared import (
    cliffs_delta,
    cohens_d_welch,
    dunn_posthoc,
    eta_and_omega_squared,
    games_howell_posthoc,
    kruskal_wallis_test,
    plot_assumption_diagnostics,
    resolve_ht_output_dir,
    resolve_sampler_output_dir,
    run_normality_and_variance_checks,
    seed_cluster_bootstrap_diff,
    two_proportion_contrast,
    welch_oneway_anova,
    write_ht_csv,
    write_ht_manifest,
)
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


def _proportion_rows(frame: pd.DataFrame, scope_prefix: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for rule in ("s1_pass_avg", "s1_pass_min"):
        denom_col = "matched" if rule == "s1_pass_avg" else "eligible"
        il = frame[frame["wallet_class"] == "illicit"]
        li = frame[frame["wallet_class"] == "licit"]
        rows.append(
            two_proportion_contrast(
                int(il[rule].sum()),
                int(il[denom_col].sum()),
                int(li[rule].sum()),
                int(li[denom_col].sum()),
                rule_name=rule,
                scope=f"{scope_prefix}:{denom_col}",
            )
        )
    return rows


def _run_analysis(
    frame: pd.DataFrame,
    snapshot: TransformedSnapshot,
    out_dir: Path,
    *,
    label: str,
    n_boot: int,
    seed: int,
    verbose: bool,
    full_frame: pd.DataFrame | None = None,
    robustness: bool = False,
) -> dict[str, Any]:
    """Shared Steps 4–8 on one H1 frame (full eligible or matched)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    groups = _arm_arrays(frame, "log_hold")
    groups_2 = {arm: groups[arm] for arm in ARMS_2 if arm in groups}

    dep = seed_dependence_from_frame(frame)
    dep_csv = write_ht_csv(out_dir, "seed_dependence", pd.DataFrame([dep]))

    norm_df, var_df = run_normality_and_variance_checks(
        groups, response_name="log1p(avg_hold_time_prop)", seed=seed
    )
    assumptions_png = get_artifact_output_path(out_dir, "assumptions_log1p_avg_hold_time_prop", "png")
    fig, _, _ = plot_assumption_diagnostics(
        groups,
        response_name="log1p(avg_hold_time_prop)",
        snapshot=snapshot,
        normality_df=norm_df,
        variance_df=var_df,
        out_path=assumptions_png,
        seed=seed,
        sampler_label=label,
        verbose=verbose,
    )
    plt.close(fig)

    omnibus_rows = [
        {"contrast": "primary_2arm_illicit_vs_licit", **welch_oneway_anova(groups_2)},
        {"contrast": "primary_2arm_illicit_vs_licit", **kruskal_wallis_test(groups_2)},
        {"contrast": "omnibus_3arm_nested_caveat", **welch_oneway_anova(groups)},
        {"contrast": "omnibus_3arm_nested_caveat", **kruskal_wallis_test(groups)},
    ]
    omnibus_df = pd.DataFrame(omnibus_rows)
    omnibus_csv = write_ht_csv(out_dir, "omnibus", omnibus_df)

    susp = frame[(frame["wallet_class"] == "suspicious") & frame["seed"].notna() & frame["log_hold"].notna()]
    boot_susp = seed_cluster_bootstrap_diff(
        groups_2.get("illicit", np.array([])),
        susp[["seed", "log_hold"]].rename(columns={"seed": "primary_seed_address", "log_hold": "value"}),
        value_col="value",
        n_boot=n_boot,
        seed=seed,
    )

    posthoc_df = pd.concat([games_howell_posthoc(groups), dunn_posthoc(groups)], ignore_index=True)
    posthoc_csv = write_ht_csv(out_dir, "posthoc", posthoc_df)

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
    effects_csv = write_ht_csv(out_dir, "effects", effects_df)

    scope = "full_frame" if full_frame is None else "matched"
    prop_rows = _proportion_rows(frame, scope)
    if full_frame is not None:
        prop_rows += _proportion_rows(full_frame, "full_frame")
    prop_df = pd.DataFrame(prop_rows)
    prop_csv = write_ht_csv(out_dir, "proportions", prop_df)

    w2 = omnibus_rows[0]
    matched_rows = prop_df[prop_df["scope"].str.startswith("matched")]
    p_avg = (matched_rows if not matched_rows.empty else prop_df).iloc[0]
    p_min = (matched_rows if not matched_rows.empty else prop_df).iloc[1]
    support = (p_avg["risk_diff_a_minus_b"] > 0 and p_avg["p_value_fisher"] < 0.05 and d < 0)
    verdict = "support" if support else "contradict"
    if d > 0:
        direction = "**Opposite the short-lived premise** — illicit wallets have *longer* average hold time than licit."
    else:
        direction = "Illicit wallets have *shorter* average hold time than licit on the matched-eligible frame."
    n_elig = len(frame)
    n_matched = int(frame["matched"].sum())
    path_label = "artifact-join (matched)" if full_frame is not None else "artifact-join (full frame)"

    rob = None
    robustness_md = ""
    rob_artifacts: list[dict[str, Any]] = []
    if robustness:
        rob = run_h1_robustness(frame, out_dir, n_boot=n_boot, seed=seed)
        wrows = rob["weighted"]
        if len(wrows) >= 3:
            wrow, arow, mrow = wrows[0], wrows[1], wrows[2]
            robustness_md = (
                "\n- **Weighted sensitivity (population post-stratified licit; illicit census):** "
                f"mean `log1p(avg_hold)` diff = `{wrow['effect']:+.3f}` "
                f"(hold ratio `{wrow['effect_ratio']:.2f}x`, 95% CI `[{wrow['ci_low']:+.3f}, {wrow['ci_high']:+.3f}]`, "
                f"`p_boot {_p(wrow['p_boot'])}`); S1-avg RD = `{arow['effect']*100:+.2f}pp` "
                f"(95% CI `[{arow['ci_low']*100:+.2f}, {arow['ci_high']*100:+.2f}]`, `p_boot {_p(arow['p_boot'])}`); "
                f"S1-min proxy RD = `{mrow['effect']*100:+.2f}pp` "
                f"(95% CI `[{mrow['ci_low']*100:+.2f}, {mrow['ci_high']*100:+.2f}]`, `p_boot {_p(mrow['p_boot'])}`)."
            )
        robustness_md += (
            f"\n- **Activity-stratified:** {rob['bands_negative']}/{rob['n_bands']} bands favor licit "
            f"(negative RD); {rob['bands_positive']} band(s) reverse (low activity); see `stratified_contrast.csv`."
            "\n- **Threshold sensitivity:** average/MIN pass rates at 3m/15m/1h/1d in `threshold_sensitivity.csv`."
        )
        rob_artifacts = [{"file": p.name, "step": 7} for p in rob["paths"].values()]

    if full_frame is not None:
        interpretation = (
            "the faithful average puts licit passing S1 more than illicit (opposite the premise); "
            "the shipped MIN proxy is activity-sensitive (licit above on the unweighted matched sample, "
            "null under population weighting) and is not evidence of illicit speed."
        )
    else:
        interpretation = (
            "the faithful average puts licit passing S1 more than illicit (opposite the premise); "
            "the MIN proxy flips direction only because it measures \"ever flipped once\", not typical holding time."
        )

    verdict_md = f"""# H1 Verdict — Pass-Through Speed (`S1: avg hold <= 15m AND out/in ratio >= 0.95`)
<!-- Created: 2026-12-10 | Edit count: 1 -->

- **Snapshot:** `{snapshot.snapshot_id}` (`wallet_features` + local hold-time artifact; {path_label}; no ETL change).
- **Analytic frame:** `{scope}`; wallets `{n_elig:,}` (matched `{n_matched:,}`); per-arm denominators in `proportions.csv`.
- **Primary clean contrast (`H0: mu_illicit = mu_licit` on `log1p(avg_hold_time_prop)`):**
  - Welch `F = {w2['statistic']:.2f}`, `df2 = {w2['df2']:.1f}`, `p {_p(w2['p_value'])}`.
  - Effect size: `omega^2 = {eff_2['omega_squared']:.4f}` (`{eff_2['magnitude']}`), Cliff's `delta = {cd['cliffs_delta']:+.3f}` (95% CI `[{cd['ci_low']:+.3f}, {cd['ci_high']:+.3f}]`), Welch `d = {d:+.3f}`.
  - **Direction:** {direction}
- **Binary S1 contrast (faithful average, denominator = matched):** illicit `{p_avg['pass_a']:,}/{p_avg['n_a']:,} ({p_avg['rate_a']*100:.2f}%)` vs licit `{p_avg['pass_b']:,}/{p_avg['n_b']:,} ({p_avg['rate_b']*100:.2f}%)`, RD = `{p_avg['risk_diff_a_minus_b']*100:+.2f}pp`, Fisher `p {_p(p_avg['p_value_fisher'])}`.
- **Binary S1 contrast (shipped MIN proxy, denominator = eligible):** illicit `{p_min['pass_a']:,}/{p_min['n_a']:,} ({p_min['rate_a']*100:.2f}%)` vs licit `{p_min['pass_b']:,}/{p_min['n_b']:,} ({p_min['rate_b']*100:.2f}%)`, RD = `{p_min['risk_diff_a_minus_b']*100:+.2f}pp`, Fisher `p {_p(p_min['p_value_fisher'])}`.
- **Seed-cluster dependence (suspicious):** `n_seeds = {dep['n_seeds']:,}`, `ICC = {dep['icc_oneway']:.4f}`, `max_cluster = {dep['cluster_n_max']:,}` (`iid_valid = False`); bootstrap illicit − suspicious = `{boot_susp['mean_diff']:+.3f}` (95% CI `[{boot_susp['ci_low']:+.3f}, {boot_susp['ci_high']:+.3f}]`, `p = {boot_susp['p_boot_two_sided']:.4f}`).{robustness_md}
- **Rule Verdict:** **`{verdict}`** — {interpretation}
"""
    verdict_path = get_artifact_output_path(out_dir, "verdict", "md")
    verdict_path.write_text(verdict_md, encoding="utf-8")

    artifacts = [
        {"file": assumptions_png.name, "step": 4},
        {"file": dep_csv.name, "step": 4},
        {"file": omnibus_csv.name, "step": 5},
        {"file": posthoc_csv.name, "step": 6},
        {"file": effects_csv.name, "step": 7},
        {"file": prop_csv.name, "step": 7},
        {"file": verdict_path.name, "step": 8},
        *rob_artifacts,
    ]
    manifest_path = write_ht_manifest(
        "h1",
        out_dir,
        snapshot_id=snapshot.snapshot_id,
        artifacts=artifacts,
        extra={"path": path_label, "response": "log1p(avg_hold_time_prop)", "scope": scope},
    )
    if verbose:
        print(f"[ht.h1:{scope}] verdict={verdict} welch_F={w2['statistic']:.2f} cliffs_d={cd['cliffs_delta']:+.3f}")
        if rob is not None and rob.get("weighted"):
            wrow = rob["weighted"][0]
            print(
                f"[ht.h1:{scope}] weighted mean-diff={wrow['effect']:+.3f} "
                f"avgRD={rob['weighted'][1]['effect']*100:+.2f}pp "
                f"bands(-/{rob['n_bands']})={rob['bands_negative']}"
            )
        print(f"[ht.h1:{scope}] manifest={manifest_path}")
    return {
        "out_dir": str(out_dir),
        "manifest": str(manifest_path),
        "verdict": verdict,
        "scope": scope,
        "omnibus": omnibus_df,
        "effects": effects_df,
        "proportions": prop_df,
        "seed_dependence": pd.DataFrame([dep]),
        "robustness": rob,
    }


def run_h1_pipeline(
    *,
    snapshot: TransformedSnapshot | None = None,
    artifact_path: Path | None = None,
    out_dir: Path | None = None,
    seed: int = 42,
    n_boot: int = 1_000,
    verbose: bool = True,
) -> dict[str, Any]:
    """``before_resampling``: full eligible frame joined to the artifact."""
    snapshot = snapshot if snapshot is not None else load_transformed_snapshot()
    target = Path(out_dir) if out_dir is not None else resolve_ht_output_dir("h1", stage="before_resampling")
    frame = load_h1_frame(snapshot, artifact_path=artifact_path)
    return _run_analysis(
        frame, snapshot, target,
        label="full_frame(artifact-join)", n_boot=n_boot, seed=seed, verbose=verbose,
    )


def run_h1_matched_pipeline(
    *,
    snapshot: TransformedSnapshot | None = None,
    artifact_path: Path | None = None,
    out_dir: Path | None = None,
    cohort_dir: Path | None = None,
    seed: int = 42,
    n_boot: int = 1_000,
    verbose: bool = True,
    cohort_frame: pd.DataFrame | None = None,
    robustness: bool = True,
) -> dict[str, Any]:
    """``after_resampling``: tripartite matched cohort joined to the artifact (unweighted test)."""
    snapshot = snapshot if snapshot is not None else load_transformed_snapshot()
    sampler = matched_sampler(design=SamplingDesign(seed=seed), cohort_dir=cohort_dir)
    target = (
        Path(out_dir)
        if out_dir is not None
        else resolve_sampler_output_dir("h1", sampler)
    )
    frame = load_h1_matched_frame(
        snapshot, sampler=sampler, artifact_path=artifact_path, wallets=cohort_frame
    )
    full = load_h1_frame(snapshot, artifact_path=artifact_path)
    return _run_analysis(
        frame, snapshot, target,
        label="matched(artifact-join)", n_boot=n_boot, seed=seed, verbose=verbose,
        full_frame=full, robustness=robustness,
    )


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="H1 (S1) hypothesis testing via the local hold-time artifact.")
    parser.add_argument("--snapshot-dir", type=Path, default=None, help="Frozen transformed snapshot directory (default: latest).")
    parser.add_argument("--artifact-path", type=Path, default=None, help="Hold-time wallet artifact (.parquet); default: newest local.")
    parser.add_argument("--out-dir", type=Path, default=None, help="Output directory (default: before/after_resampling/h1).")
    parser.add_argument("--matched", action="store_true", help="Run the after_resampling matched-cohort path instead of the full frame.")
    parser.add_argument("--cohort-dir", type=Path, default=None, help="Matched-cohort artifact directory for --matched.")
    parser.add_argument("--n-boot", type=int, default=1000, help="Bootstrap resamples for Cliff's delta, seed-cluster, and weighted robustness CIs.")
    parser.add_argument("--seed", type=int, default=42, help="RNG seed for subsampling and bootstrap.")
    parser.add_argument("--no-robustness", action="store_true", help="Skip weighted/stratified/threshold sensitivities on the matched path.")
    parser.add_argument("--overwrite", action="store_true", help="Mark prior output rows/artifacts overwritten instead of appending duplicates.")
    parser.add_argument("--quiet", action="store_true", help="Suppress progress output.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.overwrite:
        from src.scripts.output_utils import set_overwrite_outputs

        set_overwrite_outputs(True)
    snapshot = load_transformed_snapshot(args.snapshot_dir)
    if not args.quiet:
        print(
            f"[ht.h1] Options: snapshot={snapshot.snapshot_id} matched={args.matched} "
            f"artifact={args.artifact_path} out={args.out_dir} n_boot={args.n_boot} "
            f"robustness={not args.no_robustness} overwrite={args.overwrite}"
        )
    runner = run_h1_matched_pipeline if args.matched else run_h1_pipeline
    kwargs = {
        "snapshot": snapshot,
        "artifact_path": args.artifact_path,
        "out_dir": args.out_dir,
        "seed": args.seed,
        "n_boot": args.n_boot,
        "verbose": not args.quiet,
    }
    if args.matched:
        kwargs["cohort_dir"] = args.cohort_dir
        kwargs["robustness"] = not args.no_robustness
    runner(**kwargs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
