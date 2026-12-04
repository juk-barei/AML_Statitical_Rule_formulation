"""CLI entry point for Lecture 02 Step 7 exploratory multivariate preview."""
from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt

from src.scripts.eda._shared.export import (
    resolve_eda_section_output_dir,
    write_section_manifest,
)
from src.scripts.output_utils import get_artifact_output_path, get_tabular_output_path
from src.scripts.eda._shared.snapshot_io import (
    VALID_RUN_MODES,
    load_transformed_snapshot,
    sample_wallets_for_mode,
)
from src.scripts.eda.multivariate.plots_preview import (
    MULTIVARIATE_FEATURES,
    plot_multivariate_bubble_and_corr_diff,
    plot_multivariate_pair_grid,
)


def run_multivariate_eda(
    *,
    snapshot_dir: Path | None = None,
    output_base_dir: Path | None = None,
    mode: str = "capped",
    seed: int = 42,
    max_per_cohort: int = 10_000,
    verbose: bool = True,
) -> dict[str, Any]:
    """Run all Lecture 02 Step 7 exploratory multivariate preview plots and write manifest."""
    if mode not in VALID_RUN_MODES:
        raise ValueError(f"mode must be one of {VALID_RUN_MODES}, got {mode!r}")
    snapshot = load_transformed_snapshot(snapshot_dir)
    out_dir = resolve_eda_section_output_dir("multivariate", base_dir=output_base_dir, subdir=mode)
    out_dir.mkdir(parents=True, exist_ok=True)

    wallet_sample = sample_wallets_for_mode(
        snapshot,
        list(MULTIVARIATE_FEATURES),
        mode=mode,
        seed=seed,
        max_per_cohort=max_per_cohort,
        illicit_census=True,
    )

    jobs = (
        ("01_multivariate_pair_grid.png", plot_multivariate_pair_grid),
        ("02_multivariate_bubble_and_corr_diff.png", plot_multivariate_bubble_and_corr_diff),
    )
    generated: list[dict[str, Any]] = []
    for filename, plot_fn in jobs:
        stem = Path(filename).stem
        out_path = get_artifact_output_path(out_dir, stem, "png")
        fig, _, summary = plot_fn(snapshot, sample=wallet_sample, seed=seed, out_path=out_path, verbose=verbose)
        plt.close(fig)
        generated.append(
            {
                "figure": out_path.name,
                "table": get_tabular_output_path(out_dir, stem).name,
                "summary_rows": int(len(summary)),
            }
        )

    manifest_path = write_section_manifest(
        "multivariate",
        out_dir,
        snapshot_id=snapshot.snapshot_id,
        stage=snapshot.stage,
        is_partial=snapshot.is_partial,
        generated=generated,
        extra={"mode": mode, "seed": seed, "max_per_cohort": max_per_cohort if mode == "capped" else None, "exploratory_only": True},
    )
    if verbose:
        print(f"[eda.multivariate] mode={mode} generated={len(generated)} manifest={manifest_path}")
    return {"generated": generated, "manifest_path": str(manifest_path), "snapshot_id": snapshot.snapshot_id, "mode": mode}


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-dir", type=Path, default=None, help='Path to frozen ETL snapshot directory.')
    parser.add_argument("--output-dir", type=Path, default=None, help='Base output directory for generated artifacts.')
    parser.add_argument("--mode", choices=VALID_RUN_MODES, default="capped", help='Sampling mode: capped (HT-weighted) or full.')
    parser.add_argument("--seed", type=int, default=42, help='Random seed for reproducibility.')
    parser.add_argument("--max-per-cohort", type=int, default=10_000, help='Maximum licit wallets per cohort in capped mode.')
    parser.add_argument("--quiet", action="store_true", help='Suppress progress and option summary output.')
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.quiet:
        opts = ", ".join(f"{k}={v}" for k, v in vars(args).items())
        print(f"[eda.multivariate] Options: {opts}")
    run_multivariate_eda(
        snapshot_dir=args.snapshot_dir,
        output_base_dir=args.output_dir,
        mode=args.mode,
        seed=args.seed,
        max_per_cohort=args.max_per_cohort,
        verbose=not args.quiet,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
