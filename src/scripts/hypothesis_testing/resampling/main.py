"""CLI entry point for constructing the tripartite matched evaluation cohort."""
from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from src.scripts.eda._shared.snapshot_io import load_transformed_snapshot
from src.scripts.hypothesis_testing.resampling.balance import write_balance_diagnostics
from src.scripts.hypothesis_testing.resampling.design import SamplingDesign
from src.scripts.hypothesis_testing.resampling.draw import (
    build_matched_cohort,
    write_matched_cohort,
)


def run_resampling_pipeline(
    *,
    snapshot_dir: Path | None = None,
    output_dir: Path | None = None,
    design: SamplingDesign | None = None,
    verbose: bool = True,
) -> dict[str, Any]:
    """Build and write ``matched_cohort.parquet``, ``sampling_manifest.json``, and ``nflow.csv``."""
    if design is None:
        design = SamplingDesign()
    snapshot = load_transformed_snapshot(snapshot_dir)
    cohort = build_matched_cohort(snapshot, design)
    paths = write_matched_cohort(cohort, out_dir=output_dir)
    bal_paths = write_balance_diagnostics(
        snapshot,
        paths["parquet"],
        paths["parquet"].parent,
        seed=design.seed,
        min_tx_count=design.min_tx_count,
    )
    all_paths = {**paths, **bal_paths}
    if verbose:
        counts = cohort.manifest["cohort_counts"]
        print(
            f"[ht.resampling] snapshot={snapshot.snapshot_id} total={cohort.manifest['total_sample_size']:,} "
            f"(illicit={counts['illicit']:,}, licit={counts['licit']:,}, suspicious={counts['suspicious']:,}) "
            f"manifest={paths['manifest']} balance={bal_paths['balance']}"
        )
    return {
        "cohort": cohort,
        "paths": {k: str(v) for k, v in all_paths.items()},
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-dir", type=Path, default=None, help='Path to frozen ETL snapshot directory.')
    parser.add_argument("--output-dir", type=Path, default=None, help='Base output directory for generated artifacts.')
    parser.add_argument("--seed", type=int, default=42, help='Random seed for reproducibility.')
    parser.add_argument("--matching-ratio", type=float, default=1.0, help='Specify matching ratio.')
    parser.add_argument("--n-suspicious-seeds", type=int, default=500, help='Specify n suspicious seeds.')
    parser.add_argument("--max-cluster-size", type=int, default=10_000, help='Specify max cluster size.')
    parser.add_argument("--min-tx-count", type=int, default=0, help='Specify min tx count.')
    parser.add_argument("--quiet", action="store_true", help='Suppress progress and option summary output.')
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.quiet:
        opts = ", ".join(f"{k}={v}" for k, v in vars(args).items())
        print(f"[ht.resampling] Options: {opts}")
    design = SamplingDesign(
        seed=args.seed,
        matching_ratio=args.matching_ratio,
        n_suspicious_seeds=args.n_suspicious_seeds,
        max_cluster_size=args.max_cluster_size,
        min_tx_count=args.min_tx_count,
    )
    run_resampling_pipeline(
        snapshot_dir=args.snapshot_dir,
        output_dir=args.output_dir,
        design=design,
        verbose=not args.quiet,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
