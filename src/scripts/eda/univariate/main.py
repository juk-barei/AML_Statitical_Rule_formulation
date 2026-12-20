"""CLI entry point for Lecture 02 univariate numerical & categorical EDA."""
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
from src.scripts.eda._shared.snapshot_io import (
    VALID_RUN_MODES,
    load_transformed_snapshot,
    sample_wallets_for_mode,
)
from src.scripts.eda.univariate.metrics import PLOT_GRID_COLUMNS
from src.scripts.eda.univariate.plots_categorical import (
    plot_univariate_categorical_overview,
)
from src.scripts.eda.univariate.plots_numerical import (
    plot_monthly_tx_timeseries,
    plot_univariate_numerical_grid,
    plot_univariate_skew_and_outliers,
)
from src.scripts.output_utils import get_artifact_output_path, get_tabular_output_path


def run_univariate_eda(
    *,
    snapshot_dir: Path | None = None,
    output_base_dir: Path | None = None,
    mode: str = "capped",
    seed: int = 42,
    max_per_cohort: int = 15_000,
    verbose: bool = True,
) -> dict[str, Any]:
    """Run all Lecture 02 Steps 2–3 univariate plots and write manifest."""
    if mode not in VALID_RUN_MODES:
        raise ValueError(f"mode must be one of {VALID_RUN_MODES}, got {mode!r}")
    snapshot = load_transformed_snapshot(snapshot_dir)
    out_dir = resolve_eda_section_output_dir("univariate", base_dir=output_base_dir, subdir=mode)
    out_dir.mkdir(parents=True, exist_ok=True)

    wallet_sample = sample_wallets_for_mode(
        snapshot,
        list(PLOT_GRID_COLUMNS),
        mode=mode,
        seed=seed,
        max_per_cohort=max_per_cohort,
        illicit_census=True,
    )

    jobs = (
        ("01_univariate_numerical_distributions.png", plot_univariate_numerical_grid, {"sample": wallet_sample}),
        ("02_univariate_skew_and_outliers.png", plot_univariate_skew_and_outliers, {}),
        ("03_monthly_tx_timeseries.png", plot_monthly_tx_timeseries, {}),
        ("04_univariate_categorical_overview.png", plot_univariate_categorical_overview, {}),
    )
    generated: list[dict[str, Any]] = []
    for filename, plot_fn, extra_kwargs in jobs:
        stem = Path(filename).stem
        out_path = get_artifact_output_path(out_dir, stem, "png")
        fig, _, summary = plot_fn(snapshot, out_path=out_path, verbose=verbose, **extra_kwargs)
        plt.close(fig)
        generated.append(
            {
                "figure": out_path.name,
                "table": get_tabular_output_path(out_dir, stem).name,
                "summary_rows": len(summary),
            }
        )

    manifest_path = write_section_manifest(
        "univariate",
        out_dir,
        snapshot_id=snapshot.snapshot_id,
        stage=snapshot.stage,
        is_partial=snapshot.is_partial,
        generated=generated,
        extra={"mode": mode, "seed": seed, "max_per_cohort": max_per_cohort if mode == "capped" else None},
    )
    if verbose:
        print(f"[eda.univariate] mode={mode} generated={len(generated)} manifest={manifest_path}")
    return {"generated": generated, "manifest_path": str(manifest_path), "snapshot_id": snapshot.snapshot_id, "mode": mode}


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-dir", type=Path, default=None, help="Override frozen transformed snapshot dir.")
    parser.add_argument("--output-dir", type=Path, default=None, help="Override base EDA output dir.")
    parser.add_argument("--mode", choices=VALID_RUN_MODES, default="capped", help="Run on HT-weighted capped sample or full-frame.")
    parser.add_argument("--seed", type=int, default=42, help="Deterministic wallet sampling seed.")
    parser.add_argument("--max-per-cohort", type=int, default=15_000, help="Max sampled wallets per non-illicit arm.")
    parser.add_argument("--quiet", action="store_true", help="Suppress stdout summaries.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.quiet:
        opts = ", ".join(f"{k}={v}" for k, v in vars(args).items())
        print(f"[eda.univariate] Options: {opts}")
    run_univariate_eda(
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
