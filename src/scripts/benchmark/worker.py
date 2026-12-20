"""Isolated subprocess worker for benchmarking a single (stage, subpart, mode) unit."""
from __future__ import annotations

import argparse
import json
import os
import platform
import resource
import time
import tracemalloc
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from src.scripts.benchmark.system_metrics import (
    RESULT_PREFIX,
    read_swap_mb,
    read_total_ram_gb,
)
from src.scripts.eda._shared.snapshot_io import load_transformed_snapshot
from src.scripts.eda.additional.main import run_additional_eda
from src.scripts.eda.bivariate.main import run_bivariate_eda
from src.scripts.eda.multivariate.main import run_multivariate_eda
from src.scripts.eda.univariate.main import run_univariate_eda
from src.scripts.hypothesis_testing.h2.main import run_h2_pipeline
from src.scripts.hypothesis_testing.h4.main import run_h4_pipeline
from src.scripts.hypothesis_testing.h6.main import run_h6_pipeline
from src.scripts.hypothesis_testing.shared.sampling import capped_sampler, full_sampler
from src.scripts.statistical_learning.main import run_statistical_learning


def _run_unit(
    *,
    stage: str,
    subpart: str,
    mode: str,
    snapshot_dir: Path | None,
    output_dir: Path | None,
    seed: int,
    n_boot: int,
    n_jobs: int,
    verbose: bool,
) -> None:
    if stage == "eda":
        eda_out = output_dir / "eda" if output_dir is not None else None
        if subpart == "univariate":
            run_univariate_eda(
                snapshot_dir=snapshot_dir, output_base_dir=eda_out, mode=mode, seed=seed, verbose=verbose
            )
        elif subpart == "bivariate":
            run_bivariate_eda(
                snapshot_dir=snapshot_dir, output_base_dir=eda_out, mode=mode, seed=seed, verbose=verbose
            )
        elif subpart == "multivariate":
            run_multivariate_eda(
                snapshot_dir=snapshot_dir, output_base_dir=eda_out, mode=mode, seed=seed, verbose=verbose
            )
        elif subpart == "additional":
            run_additional_eda(
                snapshot_dir=snapshot_dir, output_base_dir=eda_out, mode=mode, verbose=verbose
            )
        else:
            raise ValueError(f"Unknown eda subpart: {subpart!r}")
    elif stage == "ht":
        ht_snapshot = load_transformed_snapshot(snapshot_dir)
        sampler = full_sampler(seed=seed) if mode == "full" else capped_sampler(seed=seed)
        ht_out = (output_dir / "hypothesis_testing" / "before_resampling" / mode / subpart) if output_dir else None
        if subpart == "h2":
            run_h2_pipeline(
                snapshot=ht_snapshot, sampler=sampler, out_dir=ht_out, seed=seed, n_boot=n_boot, verbose=verbose
            )
        elif subpart == "h4":
            run_h4_pipeline(
                snapshot=ht_snapshot, sampler=sampler, out_dir=ht_out, seed=seed, n_boot=n_boot, verbose=verbose
            )
        elif subpart == "h6":
            run_h6_pipeline(
                snapshot=ht_snapshot, sampler=sampler, out_dir=ht_out, seed=seed, n_boot=n_boot, verbose=verbose
            )
        else:
            raise ValueError(f"Unknown ht subpart: {subpart!r}")
    elif stage == "stl":
        stl_out = output_dir / "statistical_learning" if output_dir is not None else None
        if subpart == "ml":
            run_statistical_learning(
                snapshot_dir=snapshot_dir,
                output_base_dir=(stl_out / "ml") if stl_out is not None else None,
                mode=mode,
                seed=seed,
                n_jobs=n_jobs,
                verbose=verbose,
            )
        elif subpart == "rule_based":
            try:
                from src.scripts.statistical_learning.rule_based.main import (
                    run_rule_based,  # type: ignore
                )
            except ImportError as exc:
                raise NotImplementedError(
                    "rule_based statistical learning is not implemented yet. Use --stl-mode ml."
                ) from exc
            run_rule_based(
                snapshot_dir=snapshot_dir,
                output_base_dir=(stl_out / "rule_based") if stl_out is not None else None,
                mode=mode,
                seed=seed,
                verbose=verbose,
            )
        else:
            raise ValueError(f"Unknown stl subpart: {subpart!r}")
    else:
        raise ValueError(f"Unknown stage: {stage!r}")


def _str_to_bool(val: str) -> bool:
    if val.lower() in ("true", "1", "yes", "y"):
        return True
    if val.lower() in ("false", "0", "no", "n"):
        return False
    raise argparse.ArgumentTypeError(f"Boolean value expected, got {val!r}")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", required=True, choices=("eda", "ht", "stl"), help="Pipeline stage to run.")
    parser.add_argument("--subpart", required=True, help="Subpart within the selected stage.")
    parser.add_argument("--mode", required=True, choices=("capped", "full"), help="Sampling mode (capped or full).")
    parser.add_argument("--snapshot-dir", type=Path, default=None, help="Override transformed snapshot directory.")
    parser.add_argument("--output-dir", type=Path, default=None, help="Override pipeline output root directory.")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for sampling and CV splits (default: 42).")
    parser.add_argument("--n-boot", type=int, default=1_000, help="Bootstrap iterations for hypothesis testing (default: 1000).")
    parser.add_argument("--n-jobs", type=int, default=1, help="Number of CPU workers for parallel stages (default: 1).")
    parser.add_argument(
        "--overwrite",
        nargs="?",
        const=True,
        type=_str_to_bool,
        default=False,
        help="Delete prior user timestamped artifacts and mark matching CSV rows as overwritten (default: False).",
    )
    parser.add_argument(
        "--tracemalloc",
        action="store_true",
        help="Force Python tracemalloc heap tracking even in full mode (adds allocation overhead).",
    )
    parser.add_argument("--quiet", action="store_true", help="Suppress verbose stage output.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    from src.scripts.output_utils import set_overwrite_outputs

    args = parse_args(argv)
    set_overwrite_outputs(args.overwrite)
    if not args.quiet:
        opts = ", ".join(f"{k}={v}" for k, v in vars(args).items())
        print(f"[benchmark:worker] Options: {opts}")
    _, swap_before_mb = read_swap_mb()
    track_heap = bool(args.tracemalloc or args.mode == "capped")
    if track_heap:
        tracemalloc.start()
    t0 = time.perf_counter()
    peak_heap_bytes = 0
    try:
        _run_unit(
            stage=args.stage,
            subpart=args.subpart,
            mode=args.mode,
            snapshot_dir=args.snapshot_dir,
            output_dir=args.output_dir,
            seed=args.seed,
            n_boot=args.n_boot,
            n_jobs=args.n_jobs,
            verbose=not args.quiet,
        )
    finally:
        wall_time_s = time.perf_counter() - t0
        if track_heap and tracemalloc.is_tracing():
            _, peak_heap_bytes = tracemalloc.get_traced_memory()
            tracemalloc.stop()
    _, swap_after_mb = read_swap_mb()

    ru_self = resource.getrusage(resource.RUSAGE_SELF)
    ru_child = resource.getrusage(resource.RUSAGE_CHILDREN)
    peak_rss_mb = ru_self.ru_maxrss / 1024.0
    child_peak_rss_mb = ru_child.ru_maxrss / 1024.0
    cpu_time_s = (ru_self.ru_utime + ru_self.ru_stime) + (ru_child.ru_utime + ru_child.ru_stime)
    swap_delta_mb = (
        round(swap_after_mb - swap_before_mb, 2)
        if swap_before_mb is not None and swap_after_mb is not None
        else None
    )

    payload: dict[str, Any] = {
        "stage": args.stage,
        "subpart": args.subpart,
        "mode": args.mode,
        "n_jobs": args.n_jobs,
        "wall_time_s": round(wall_time_s, 4),
        "cpu_time_s": round(cpu_time_s, 4),
        "peak_rss_mb": round(peak_rss_mb, 2),
        "child_peak_rss_mb": round(child_peak_rss_mb, 2),
        "peak_heap_mb": round(peak_heap_bytes / (1024.0 * 1024.0), 2),
        "swap_used_mb": swap_after_mb,
        "swap_delta_mb": swap_delta_mb,
        "os": platform.system(),
        "os_release": platform.release(),
        "cpu_count": os.cpu_count() or 1,
        "total_ram_gb": read_total_ram_gb(),
    }
    print(f"{RESULT_PREFIX}{json.dumps(payload)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
