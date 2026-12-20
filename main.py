"""Unified pipeline orchestrator for TRON AML analysis (EDA -> HT -> Statistical Learning -> Viz).

Default run executes EDA, Hypothesis Testing (before_resampling in capped/full mode +
after_resampling 2D CEM), Statistical Learning, and Visualization. Pass ``--include-etl``
to run ETL extract -> transform -> load first for fresh environments.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from src.scripts.benchmark.main import VALID_STL_MODES, run_benchmark
from src.scripts.benchmark.system_metrics import resolve_n_jobs
from src.scripts.eda._shared.snapshot_io import (
    VALID_RUN_MODES,
    load_transformed_snapshot,
)
from src.scripts.eda.additional.main import run_additional_eda
from src.scripts.eda.bivariate.main import run_bivariate_eda
from src.scripts.eda.multivariate.main import run_multivariate_eda
from src.scripts.eda.univariate.main import run_univariate_eda
from src.scripts.hypothesis_testing.h2.main import run_h2_pipeline
from src.scripts.hypothesis_testing.h4.main import run_h4_pipeline
from src.scripts.hypothesis_testing.h6.main import run_h6_pipeline
from src.scripts.hypothesis_testing.resampling import SamplingDesign, matched_sampler
from src.scripts.hypothesis_testing.resampling.main import run_resampling_pipeline
from src.scripts.hypothesis_testing.shared.sampling import capped_sampler, full_sampler
from src.scripts.statistical_learning.main import run_statistical_learning
from src.scripts.viz.main import run_viz

VALID_STAGES: tuple[str, ...] = ("etl", "eda", "ht", "stl", "viz")


def run_etl_pipeline(*, verbose: bool = True, resume: bool = True) -> None:
    """Run ETL extract (illicit + licit) -> transform (clean, cohort, features) -> load via module CLIs."""
    resume_flag = ["--resume"] if resume else []
    etl_commands: tuple[list[str], ...] = (
        [
            "src.scripts.etl.extract.main",
            "--source",
            "online_db",
            "--pos-db-type",
            "illicit",
            "--schema",
            "illicit",
            *resume_flag,
        ],
        [
            "src.scripts.etl.extract.main",
            "--source",
            "online_db",
            "--pos-db-type",
            "licit",
            "--schema",
            "licit",
            *resume_flag,
        ],
        ["src.scripts.etl.transform.clean.main"],
        ["src.scripts.etl.transform.cohort.main"],
        ["src.scripts.etl.transform.features.main"],
        [
            "src.scripts.etl.load.main",
            "--schema",
            "transform",
            "--stage",
            "transformed",
        ],
    )
    for mod_args in etl_commands:
        if verbose:
            print(f"[main:etl] running {' '.join(mod_args)}")
        subprocess.run([sys.executable, "-m", *mod_args], check=True)


def _run_after_resampling_ht(
    *,
    snapshot_dir: Path | None,
    ht_out: Path | None,
    seed: int,
    n_boot: int,
    verbose: bool,
) -> dict[str, Any]:
    """Materialize matched_cohort/balance artifacts first, then run after_resampling H2/H4/H6."""
    ht_snapshot = load_transformed_snapshot(snapshot_dir)
    ht_after_dir = (ht_out / "after_resampling") if ht_out is not None else None
    shared_dir = (ht_after_dir / "shared") if ht_after_dir is not None else None
    resampling = run_resampling_pipeline(
        snapshot_dir=snapshot_dir,
        output_dir=shared_dir,
        design=SamplingDesign(seed=seed),
        verbose=verbose,
    )
    after_sampler = matched_sampler(design=SamplingDesign(seed=seed), cohort_dir=shared_dir)
    return {
        "resampling": resampling,
        "h2": run_h2_pipeline(
            snapshot=ht_snapshot, sampler=after_sampler, out_dir=ht_after_dir / "h2" if ht_after_dir else None, seed=seed, n_boot=n_boot, verbose=verbose
        ),
        "h4": run_h4_pipeline(
            snapshot=ht_snapshot, sampler=after_sampler, out_dir=ht_after_dir / "h4" if ht_after_dir else None, seed=seed, n_boot=n_boot, verbose=verbose
        ),
        "h6": run_h6_pipeline(
            snapshot=ht_snapshot, sampler=after_sampler, out_dir=ht_after_dir / "h6" if ht_after_dir else None, seed=seed, n_boot=n_boot, verbose=verbose
        ),
    }


def _str_to_bool(val: str) -> bool:
    if val.lower() in ("true", "1", "yes", "y"):
        return True
    if val.lower() in ("false", "0", "no", "n"):
        return False
    raise argparse.ArgumentTypeError(f"Boolean value expected, got {val!r}")


def run_pipeline(
    *,
    mode: str = "capped",
    include_etl: bool = False,
    stages: Sequence[str] = ("eda", "ht", "stl", "viz"),
    stl_mode: str = "both",
    viz_mode: str = "all",
    n_jobs: str | int = 1,
    no_cpu_margin: bool = False,
    include_after_resampling: bool = True,
    benchmark_report: bool = True,
    overwrite: bool = False,
    snapshot_dir: Path | None = None,
    output_dir: Path | None = None,
    seed: int = 42,
    n_boot: int = 1_000,
    verbose: bool = True,
) -> dict[str, Any]:
    """Run selected analytical stages end-to-end in ``capped`` or ``full`` mode."""
    if mode not in VALID_RUN_MODES:
        raise ValueError(f"mode must be one of {VALID_RUN_MODES}, got {mode!r}")
    if stl_mode not in VALID_STL_MODES:
        raise ValueError(f"stl_mode must be one of {VALID_STL_MODES}, got {stl_mode!r}")
    resolved_jobs = resolve_n_jobs(n_jobs, no_cpu_margin=no_cpu_margin)
    selected = tuple(dict.fromkeys(stages))
    invalid_stages = [s for s in selected if s not in VALID_STAGES]
    if invalid_stages:
        raise ValueError(f"Unknown stages {invalid_stages}; choose from {VALID_STAGES}")

    results: dict[str, Any] = {"mode": mode, "stages": {}}
    if include_etl or "etl" in selected:
        run_etl_pipeline(verbose=verbose)
        results["stages"]["etl"] = {"status": "completed"}

    eda_out = output_dir / "eda" if output_dir is not None else None
    ht_out = output_dir / "hypothesis_testing" if output_dir is not None else None
    stl_out = output_dir / "statistical_learning" if output_dir is not None else None
    viz_out = output_dir / "viz" if output_dir is not None else None

    bench_stages = tuple(s for s in selected if s in ("eda", "ht", "stl"))
    if benchmark_report and bench_stages:
        results["benchmark"] = run_benchmark(
            stages=bench_stages,
            modes=(mode,),
            stl_mode=stl_mode,
            n_jobs=n_jobs,
            no_cpu_margin=no_cpu_margin,
            snapshot_dir=snapshot_dir,
            pipeline_output_dir=output_dir,
            seed=seed,
            n_boot=n_boot,
            overwrite=overwrite,
            quiet=not verbose,
        )
        if "ht" in selected and include_after_resampling:
            results["stages"]["ht"] = {
                "after_resampling": _run_after_resampling_ht(
                    snapshot_dir=snapshot_dir,
                    ht_out=ht_out,
                    seed=seed,
                    n_boot=n_boot,
                    verbose=verbose,
                )
            }
        if "viz" in selected:
            results["stages"]["viz"] = run_viz(
                mode=viz_mode,
                out_dir=viz_out,
                overwrite=overwrite,
                verbose=verbose,
            )
        return results

    if "eda" in selected:
        results["stages"]["eda"] = {
            "univariate": run_univariate_eda(
                snapshot_dir=snapshot_dir, output_base_dir=eda_out, mode=mode, seed=seed, verbose=verbose
            ),
            "bivariate": run_bivariate_eda(
                snapshot_dir=snapshot_dir, output_base_dir=eda_out, mode=mode, seed=seed, verbose=verbose
            ),
            "multivariate": run_multivariate_eda(
                snapshot_dir=snapshot_dir, output_base_dir=eda_out, mode=mode, seed=seed, verbose=verbose
            ),
            "additional": run_additional_eda(
                snapshot_dir=snapshot_dir, output_base_dir=eda_out, mode=mode, verbose=verbose
            ),
        }

    if "ht" in selected:
        ht_snapshot = load_transformed_snapshot(snapshot_dir)
        before_sampler = full_sampler(seed=seed) if mode == "full" else capped_sampler(seed=seed)
        ht_before_dir = (ht_out / "before_resampling" / mode) if ht_out is not None else None
        ht_results: dict[str, Any] = {
            "before_resampling": {
                "h2": run_h2_pipeline(
                    snapshot=ht_snapshot, sampler=before_sampler, out_dir=ht_before_dir / "h2" if ht_before_dir else None, seed=seed, n_boot=n_boot, verbose=verbose
                ),
                "h4": run_h4_pipeline(
                    snapshot=ht_snapshot, sampler=before_sampler, out_dir=ht_before_dir / "h4" if ht_before_dir else None, seed=seed, n_boot=n_boot, verbose=verbose
                ),
                "h6": run_h6_pipeline(
                    snapshot=ht_snapshot, sampler=before_sampler, out_dir=ht_before_dir / "h6" if ht_before_dir else None, seed=seed, n_boot=n_boot, verbose=verbose
                ),
            }
        }
        if include_after_resampling:
            ht_results["after_resampling"] = _run_after_resampling_ht(
                snapshot_dir=snapshot_dir,
                ht_out=ht_out,
                seed=seed,
                n_boot=n_boot,
                verbose=verbose,
            )
        results["stages"]["ht"] = ht_results

    if "stl" in selected:
        stl_res: dict[str, Any] = {}
        if stl_mode in ("rule_based", "both"):
            try:
                from src.scripts.statistical_learning.rule_based.main import run_rule_based  # type: ignore
            except ImportError as exc:
                raise NotImplementedError(
                    "rule_based statistical learning is not implemented yet. Use --stl-mode ml."
                ) from exc
            stl_res["rule_based"] = run_rule_based(
                snapshot_dir=snapshot_dir,
                output_base_dir=(stl_out / "rule_based") if stl_out is not None else None,
                mode=mode,
                seed=seed,
                verbose=verbose,
            )
        if stl_mode in ("ml", "both"):
            stl_res["ml"] = run_statistical_learning(
                snapshot_dir=snapshot_dir,
                output_base_dir=(stl_out / "ml") if stl_out is not None else None,
                mode=mode,
                seed=seed,
                n_jobs=resolved_jobs,
                verbose=verbose,
            )
        results["stages"]["stl"] = stl_res

    if "viz" in selected:
        results["stages"]["viz"] = run_viz(
            mode=viz_mode,
            out_dir=viz_out,
            overwrite=overwrite,
            verbose=verbose,
        )

    return results


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=VALID_RUN_MODES, default="capped", help="Run capped (HT-weighted) or full-frame.")
    parser.add_argument("--include-etl", action="store_true", help="Run ETL extract -> transform -> load before analysis.")
    parser.add_argument(
        "--stages",
        nargs="+",
        choices=VALID_STAGES,
        default=["eda", "ht", "stl", "viz"],
        help="Pipeline stages to run (default: eda ht stl viz).",
    )
    parser.add_argument("--stl-mode", choices=VALID_STL_MODES, default="both", help="Statistical learning sub-stage (ml, rule_based, or both; default: both).")
    parser.add_argument(
        "--viz-mode",
        choices=["engineering", "internal", "all"],
        default="all",
        help="Visualization mode when 'viz' stage runs (engineering, internal, or all; default: all).",
    )
    parser.add_argument("--n-jobs", default="1", help="CPU workers ('1', integer N, or 'max'). Default: 1.")
    parser.add_argument("--no-cpu-margin", action="store_true", help="Use all cores when --n-jobs max is set.")
    parser.add_argument("--skip-after-resampling", action="store_true", help="Skip 2D-CEM after_resampling HT runs.")
    parser.add_argument("--snapshot-dir", type=Path, default=None, help="Override transformed snapshot directory.")
    parser.add_argument("--output-dir", type=Path, default=None, help="Override pipeline output root directory.")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for sampling and CV splits (default: 42).")
    parser.add_argument("--n-boot", type=int, default=1_000, help="Bootstrap iterations for hypothesis testing (default: 1000).")
    parser.add_argument(
        "--benchmark_report",
        type=_str_to_bool,
        default=True,
        help="Record per-subpart time & RAM and update benchmark report (True/False, default: True).",
    )
    parser.add_argument(
        "--overwrite",
        nargs="?",
        const=True,
        type=_str_to_bool,
        default=False,
        help="Delete prior user timestamped artifacts and mark matching CSV rows as overwritten (True/False, default: False).",
    )
    parser.add_argument("--quiet", action="store_true", help="Suppress verbose stage progress output.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    from src.scripts.output_utils import set_overwrite_outputs

    args = parse_args(argv)
    set_overwrite_outputs(args.overwrite)
    if not args.quiet:
        opts = ", ".join(f"{k}={v}" for k, v in vars(args).items())
        print(f"[main] Options: {opts}")
    run_pipeline(
        mode=args.mode,
        include_etl=args.include_etl,
        stages=args.stages,
        stl_mode=args.stl_mode,
        viz_mode=args.viz_mode,
        n_jobs=args.n_jobs,
        no_cpu_margin=args.no_cpu_margin,
        include_after_resampling=not args.skip_after_resampling,
        benchmark_report=args.benchmark_report,
        overwrite=args.overwrite,
        snapshot_dir=args.snapshot_dir,
        output_dir=args.output_dir,
        seed=args.seed,
        n_boot=args.n_boot,
        verbose=not args.quiet,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
