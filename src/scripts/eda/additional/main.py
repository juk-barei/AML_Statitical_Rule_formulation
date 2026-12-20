"""CLI entry point for additional EDA threshold sweeps, sensitivities, and n-flow."""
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
)
from src.scripts.eda.additional.plots_critics import (
    plot_h2_simpson_paradox,
    plot_h3_rolling_windowing,
    plot_h6_sessionization,
)
from src.scripts.eda.additional.plots_s1_core import (
    plot_s1_hold_time_distribution,
    plot_s1_hold_time_ecdf,
    plot_s1_hold_time_eligibility,
)
from src.scripts.eda.additional.plots_s1_prep import (
    plot_s1_design_preview,
    plot_s1_frames_and_conjunction,
    plot_s1_hold_time_variants,
)
from src.scripts.eda.additional.plots_s1_ratio import plot_s1_out_in_ratio
from src.scripts.eda.additional.plots_s1_volume import (
    plot_s1_volume_composition,
    plot_s1_volume_wallet_rank_curve,
)
from src.scripts.eda.additional.plots_sensitivities import (
    plot_activity_band_stratification,
    plot_artifact_and_dust_sensitivities,
    plot_phase1_nflow_reconciliation,
)
from src.scripts.eda.additional.plots_sweeps import plot_rule_threshold_sweeps
from src.scripts.output_utils import get_artifact_output_path, get_tabular_output_path


def run_additional_eda(
    *,
    snapshot_dir: Path | None = None,
    output_base_dir: Path | None = None,
    mode: str = "capped",
    verbose: bool = True,
) -> dict[str, Any]:
    """Run all additional EDA sensitivity, sweep, n-flow, and critic update plots and write manifest."""
    if mode not in VALID_RUN_MODES:
        raise ValueError(f"mode must be one of {VALID_RUN_MODES}, got {mode!r}")
    snapshot = load_transformed_snapshot(snapshot_dir)
    out_dir = resolve_eda_section_output_dir("additional", base_dir=output_base_dir, subdir=mode)
    out_dir.mkdir(parents=True, exist_ok=True)

    jobs = (
        ("01_rule_threshold_sweeps.png", plot_rule_threshold_sweeps, {}),
        ("02_artifact_and_dust_sensitivities.png", plot_artifact_and_dust_sensitivities, {}),
        ("03_activity_band_stratification.png", plot_activity_band_stratification, {}),
        ("04_phase1_nflow_reconciliation.png", plot_phase1_nflow_reconciliation, {}),
        ("05_h2_simpson_paradox.png", plot_h2_simpson_paradox, {}),
        ("06_h6_sessionization.png", plot_h6_sessionization, {"mode": mode}),
        ("07_h3_rolling_windowing.png", plot_h3_rolling_windowing, {"mode": mode}),
    )
    if mode == "full":
        from src.scripts.eda.additional.hold_time_compute import (
            compute_hold_time_table,
            load_latest_hold_time_frame,
        )

        hold_time_frame = load_latest_hold_time_frame(snapshot, output_dir=output_base_dir, verbose=verbose)
        if hold_time_frame is None:
            hold_time_frame = compute_hold_time_table(snapshot)
        jobs = jobs + (
            ("08_s1_volume_composition.png", plot_s1_volume_composition, {}),
            ("09_s1_volume_wallet_rank_curve.png", plot_s1_volume_wallet_rank_curve, {}),
            ("10a_s1_hold_time_distribution_prop.png", plot_s1_hold_time_distribution, {"method": "prop", "hold_time_frame": hold_time_frame}),
            ("10b_s1_hold_time_distribution_fifo.png", plot_s1_hold_time_distribution, {"method": "fifo", "hold_time_frame": hold_time_frame}),
            ("11_s1_hold_time_ecdf.png", plot_s1_hold_time_ecdf, {"hold_time_frame": hold_time_frame}),
            ("12_s1_hold_time_eligibility.png", plot_s1_hold_time_eligibility, {"hold_time_frame": hold_time_frame}),
            ("13_s1_out_in_ratio.png", plot_s1_out_in_ratio, {}),
            ("14_s1_hold_time_variants.png", plot_s1_hold_time_variants, {"hold_time_frame": hold_time_frame}),
            ("15_s1_frames_conjunction.png", plot_s1_frames_and_conjunction, {"hold_time_frame": hold_time_frame}),
            ("16_s1_design_preview.png", plot_s1_design_preview, {"hold_time_frame": hold_time_frame}),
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
        "additional",
        out_dir,
        snapshot_id=snapshot.snapshot_id,
        stage=snapshot.stage,
        is_partial=snapshot.is_partial,
        generated=generated,
        extra={"mode": mode},
    )
    if verbose:
        print(f"[eda.additional] mode={mode} generated={len(generated)} manifest={manifest_path}")
    return {"generated": generated, "manifest_path": str(manifest_path), "snapshot_id": snapshot.snapshot_id, "mode": mode}


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-dir", type=Path, default=None, help='Path to frozen ETL snapshot directory.')
    parser.add_argument("--output-dir", type=Path, default=None, help='Base output directory for generated artifacts.')
    parser.add_argument("--mode", choices=VALID_RUN_MODES, default="capped", help='Sampling mode: capped (HT-weighted) or full.')
    parser.add_argument("--quiet", action="store_true", help='Suppress progress and option summary output.')
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.quiet:
        opts = ", ".join(f"{k}={v}" for k, v in vars(args).items())
        print(f"[eda.additional] Options: {opts}")
    run_additional_eda(
        snapshot_dir=args.snapshot_dir,
        output_base_dir=args.output_dir,
        mode=args.mode,
        verbose=not args.quiet,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
