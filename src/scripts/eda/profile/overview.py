"""Side-by-side raw vs. transformed profile overview and notebook export helpers.

Composes matching plot types from ``STAGE_PLOT_SPECS`` (Plots 01–11) into a
single 1x2 ``[RAW | TRANSFORMED]`` figure by invoking the existing stage plot
functions directly. Provides notebook-friendly inline rendering and optional
paired PNG+CSV export under ``outputs/eda/profile/compare/overview/``.

Examples:
    python -m src.scripts.eda.profile.overview
    python -m src.scripts.eda.profile.overview --plots 05,08,09
    python -m src.scripts.eda.profile.overview --groups cohort,features
"""
from __future__ import annotations

import argparse
import io
import json
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import matplotlib.image as mpimg
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from src.scripts.eda.profile.io import (
    ProfileBundle,
    load_profile_bundle,
    resolve_eda_profile_output_dir,
    validate_compare_compatibility,
)
from src.scripts.eda.profile.main import (
    STAGE_PLOT_SPECS,
    VALID_GROUPS,
    PlotSpec,
    _can_run_plot,
)
from src.scripts.eda.profile.style import (
    SCHEMA_COLORS,
    SPINE_COLOR,
    STATUS_COLORS,
    apply_theme,
    save_figure_and_table,
    stamp_figure,
)
from src.scripts.output_utils import (
    get_artifact_output_path,
    get_tabular_output_path,
    with_user_metadata,
)

OVERVIEW_SUBDIR_NAME = "overview"


def list_overview_plot_ids() -> tuple[str, ...]:
    """Return canonical plot stems available for side-by-side overview."""
    return tuple(Path(filename).stem for _, filename, _, _ in STAGE_PLOT_SPECS)


def resolve_overview_output_dir(output_base_dir: Path | None = None) -> Path:
    """Resolve output directory ``outputs/eda/profile/compare/overview``."""
    compare_dir = resolve_eda_profile_output_dir("compare", base_dir=output_base_dir)
    if compare_dir.name == OVERVIEW_SUBDIR_NAME:
        return compare_dir
    return compare_dir / OVERVIEW_SUBDIR_NAME


def _resolve_plot_spec(plot_selector: int | str) -> PlotSpec:
    """Match a numeric ID (``5``/``"05"``), stem, or filename to ``STAGE_PLOT_SPECS``."""
    normalized = str(plot_selector).strip()
    if normalized.isdigit():
        numeric_prefix = f"{int(normalized):02d}_"
        for spec in STAGE_PLOT_SPECS:
            if spec[1].startswith(numeric_prefix):
                return spec
    normalized_stem = Path(normalized).stem
    for spec in STAGE_PLOT_SPECS:
        if spec[1] == normalized or Path(spec[1]).stem == normalized_stem:
            return spec
    valid_ids = ", ".join(list_overview_plot_ids())
    raise ValueError(f"Unknown profile plot selector {plot_selector!r}. Choose from: {valid_ids}")


def _rasterize_figure_to_rgba(source_figure: Figure, *, dpi: int) -> np.ndarray:
    """Render an existing matplotlib Figure into an in-memory RGBA array."""
    buffer = io.BytesIO()
    source_figure.savefig(buffer, format="png", dpi=dpi, bbox_inches="tight")
    buffer.seek(0)
    return mpimg.imread(buffer, format="png")


def _combine_stage_summaries(
    raw_summary: pd.DataFrame,
    transformed_summary: pd.DataFrame,
) -> pd.DataFrame:
    """Concatenate raw and transformed summary tables with leading ``profile_stage`` column."""
    raw_tagged = raw_summary.copy()
    if "profile_stage" in raw_tagged.columns:
        raw_tagged["profile_stage"] = "raw"
    else:
        raw_tagged.insert(0, "profile_stage", "raw")
    transformed_tagged = transformed_summary.copy()
    if "profile_stage" in transformed_tagged.columns:
        transformed_tagged["profile_stage"] = "transformed"
    else:
        transformed_tagged.insert(0, "profile_stage", "transformed")
    return pd.concat([raw_tagged, transformed_tagged], ignore_index=True)


def export_profile_plot(
    plot_fn: Callable[..., tuple[Figure, Any, pd.DataFrame]],
    *args: Any,
    export: bool = True,
    out_path: Path | None = None,
    stage: str = "compare",
    filename: str | None = None,
    output_base_dir: Path | None = None,
    close: bool = False,
    **kwargs: Any,
) -> tuple[Figure, Any, pd.DataFrame]:
    """Call an existing profile plot helper with uniform JupyterLab export support.

    Wraps any ``plot_*`` function returning ``(fig, axes, summary_df)``. When
    ``export=True`` and ``out_path`` is omitted, resolves the canonical path
    under ``outputs/eda/profile/<stage>/<filename>`` and delegates PNG+CSV
    writing to the wrapped function (or ``save_figure_and_table`` if the
    function does not accept ``out_path``).
    """
    resolved_out_path: Path | None = None
    if out_path is not None:
        resolved_out_path = Path(out_path)
    elif export:
        if not filename:
            raise ValueError("export_profile_plot requires filename or out_path when export=True.")
        stage_dir = resolve_eda_profile_output_dir(stage, base_dir=output_base_dir)
        resolved_name = filename if filename.endswith(".png") else f"{filename}.png"
        resolved_out_path = stage_dir / resolved_name

    fig, axes, summary = plot_fn(*args, out_path=resolved_out_path, **kwargs)
    if close:
        plt.close(fig)
    return fig, axes, summary


def plot_side_by_side_overview(
    plot_selector: int | str,
    raw_bundle: ProfileBundle | None = None,
    transformed_bundle: ProfileBundle | None = None,
    *,
    export: bool = False,
    out_path: Path | None = None,
    profile_base_dir: Path | None = None,
    output_base_dir: Path | None = None,
    allow_cross_snapshot: bool = False,
    panel_dpi: int = 160,
    verbose: bool = True,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    """Render raw and transformed versions of one profile plot side by side.

    Parameters
    ----------
    plot_selector:
        Plot index (``1``..``11`` or ``"01"``..``"11"``), stem (e.g.
        ``"05_cohort_composition_nflow"``), or filename.
    raw_bundle, transformed_bundle:
        Loaded stage bundles. When omitted, loaded automatically via
        ``load_profile_bundle`` using ``profile_base_dir``.
    export:
        If ``True`` and ``out_path`` is ``None``, writes paired PNG and CSV to
        ``outputs/eda/profile/compare/overview/<stem>_side_by_side.{png,csv}``.
    out_path:
        Explicit output PNG path (overrides ``export=False``).
    allow_cross_snapshot:
        Override mixed-phase refusal from ``validate_compare_compatibility``.
    panel_dpi:
        Rasterization DPI for each mounted stage figure (default: ``160``).
    verbose:
        Print a concise one-line stdout summary when ``True``.

    Returns
    -------
    tuple[Figure, np.ndarray, pd.DataFrame]
        Combined 1x2 matplotlib Figure, axes array ``[raw_ax, transformed_ax]``,
        and stage-tagged summary DataFrame (``profile_stage`` in ``{"raw", "transformed"}``).

    Raises
    ------
    ValueError
        If ``plot_selector`` is invalid, snapshot phases are incompatible, or
        either bundle lacks required inputs for the requested plot.
    """
    apply_theme()
    group, filename, required_hint, plot_fn = _resolve_plot_spec(plot_selector)
    plot_stem = Path(filename).stem

    loaded_raw = (
        raw_bundle
        if raw_bundle is not None
        else load_profile_bundle("raw", profile_base_dir=profile_base_dir)
    )
    loaded_transformed = (
        transformed_bundle
        if transformed_bundle is not None
        else load_profile_bundle("transformed", profile_base_dir=profile_base_dir)
    )

    raw_snap, transformed_snap = validate_compare_compatibility(
        loaded_raw,
        loaded_transformed,
        allow_cross_snapshot=allow_cross_snapshot,
    )

    if not _can_run_plot(loaded_raw, filename, required_hint):
        raise ValueError(
            f"Raw bundle is missing required inputs for {filename} ({', '.join(required_hint)})."
        )
    if not _can_run_plot(loaded_transformed, filename, required_hint):
        raise ValueError(
            f"Transformed bundle is missing required inputs for {filename} ({', '.join(required_hint)})."
        )

    # Render source figures via existing stage plot methods and close them
    # immediately after rasterization so batch RSS stays flat.
    raw_fig: Figure | None = None
    transformed_fig: Figure | None = None
    try:
        raw_fig, _, raw_summary = plot_fn(loaded_raw, out_path=None, verbose=False)
        transformed_fig, _, transformed_summary = plot_fn(
            loaded_transformed, out_path=None, verbose=False
        )
        raw_image = _rasterize_figure_to_rgba(raw_fig, dpi=panel_dpi)
        transformed_image = _rasterize_figure_to_rgba(transformed_fig, dpi=panel_dpi)
    finally:
        if raw_fig is not None:
            plt.close(raw_fig)
        if transformed_fig is not None:
            plt.close(transformed_fig)

    raw_aspect = raw_image.shape[0] / max(raw_image.shape[1], 1)
    transformed_aspect = transformed_image.shape[0] / max(transformed_image.shape[1], 1)
    panel_width_in = 10.2
    panel_height_in = max(raw_aspect, transformed_aspect) * panel_width_in
    overview_fig_height = max(6.4, min(panel_height_in + 1.8, 14.5))
    overview_fig, axes = plt.subplots(1, 2, figsize=(panel_width_in * 2.0 + 0.8, overview_fig_height))
    axes_arr = np.atleast_1d(axes)

    stage_panels = (
        (axes_arr[0], raw_image, "RAW STAGE (Pre-Transform Baseline)", STATUS_COLORS["neutral"]),
        (
            axes_arr[1],
            transformed_image,
            "TRANSFORMED STAGE (Post-L1/L2/L3 Parquet)",
            SCHEMA_COLORS["transformed"],
        ),
    )
    for axis, panel_image, panel_title, accent_color in stage_panels:
        axis.imshow(panel_image)
        axis.set_xticks([])
        axis.set_yticks([])
        axis.grid(False)
        for spine in axis.spines.values():
            spine.set_visible(True)
            spine.set_edgecolor(SPINE_COLOR)
            spine.set_linewidth(1.0)
        axis.set_title(panel_title, loc="left", fontsize=11.0, fontweight="bold", color=accent_color, pad=8)

    readable_name = plot_stem.replace("_", " ").title()
    is_partial = loaded_raw.metadata.is_partial or loaded_transformed.metadata.is_partial
    stamp_figure(
        overview_fig,
        title=f"Overview Side-by-Side: {readable_name}",
        subtitle=(
            f"Direct visual comparison of identical profile plot type ({group}) "
            "before vs. after ETL transform."
        ),
        stage="compare (raw | transformed)",
        snapshot_at=f"raw={raw_snap} | tr={transformed_snap}",
        denominator_text=(
            f"raw_summary_rows={len(raw_summary):,} | "
            f"transformed_summary_rows={len(transformed_summary):,}"
        ),
        is_partial=is_partial,
        top=0.88,
        bottom=0.07,
    )
    overview_fig.subplots_adjust(left=0.02, right=0.98, wspace=0.04)

    combined_summary = _combine_stage_summaries(raw_summary, transformed_summary)

    resolved_out_path: Path | None = None
    if out_path is not None:
        resolved_out_path = Path(out_path)
    elif export:
        resolved_out_path = resolve_overview_output_dir(output_base_dir) / f"{plot_stem}_side_by_side.png"

    if verbose:
        export_note = f" saved={resolved_out_path}" if resolved_out_path is not None else ""
        print(
            f"[overview:{plot_stem}] raw_rows={len(raw_summary)} "
            f"transformed_rows={len(transformed_summary)}{export_note}"
        )
    save_figure_and_table(overview_fig, combined_summary, resolved_out_path, dpi=panel_dpi)
    return overview_fig, axes_arr, combined_summary


def run_side_by_side_overview(
    *,
    plots: Sequence[int | str] = ("all",),
    groups: Sequence[str] = ("all",),
    profile_base_dir: Path | None = None,
    output_base_dir: Path | None = None,
    allow_cross_snapshot: bool = False,
    panel_dpi: int = 160,
    verbose: bool = True,
) -> dict[str, Any]:
    """Generate side-by-side raw vs. transformed overview plots and manifest.

    Writes paired ``<plot_stem>_side_by_side.{png,csv}`` files plus
    ``manifest.json`` under ``outputs/eda/profile/compare/overview/``.
    """
    raw_bundle = load_profile_bundle("raw", profile_base_dir=profile_base_dir)
    transformed_bundle = load_profile_bundle("transformed", profile_base_dir=profile_base_dir)
    raw_snap, transformed_snap = validate_compare_compatibility(
        raw_bundle,
        transformed_bundle,
        allow_cross_snapshot=allow_cross_snapshot,
    )

    normalized_plots = [str(item).strip() for item in plots if str(item).strip()]
    if "all" in [item.lower() for item in normalized_plots]:
        active_groups = {"schema", "cohort", "features"} if "all" in groups else set(groups)
        selected_specs = [spec for spec in STAGE_PLOT_SPECS if spec[0] in active_groups]
    else:
        selected_specs = [_resolve_plot_spec(item) for item in normalized_plots]

    overview_dir = resolve_overview_output_dir(output_base_dir)
    overview_dir.mkdir(parents=True, exist_ok=True)

    generated: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []

    for group, filename, required_hint, _ in selected_specs:
        plot_stem = Path(filename).stem
        out_filename = f"{plot_stem}_side_by_side.png"
        raw_ready = _can_run_plot(raw_bundle, filename, required_hint)
        transformed_ready = _can_run_plot(transformed_bundle, filename, required_hint)
        if not (raw_ready and transformed_ready):
            missing_stages = [
                stage_name
                for stage_name, is_ready in (("raw", raw_ready), ("transformed", transformed_ready))
                if not is_ready
            ]
            reason = f"missing inputs in {', '.join(missing_stages)} ({', '.join(required_hint)})"
            skipped.append({"group": group, "figure": out_filename, "reason": reason})
            if verbose:
                print(f"[eda.profile:overview] skipped {out_filename} ({reason})")
            continue

        out_stem = f"{plot_stem}_side_by_side"
        out_path = get_artifact_output_path(overview_dir, out_stem, "png")
        fig, _, combined_summary = plot_side_by_side_overview(
            plot_stem,
            raw_bundle,
            transformed_bundle,
            out_path=out_path,
            allow_cross_snapshot=allow_cross_snapshot,
            panel_dpi=panel_dpi,
            verbose=verbose,
        )
        plt.close(fig)
        generated.append(
            {
                "group": group,
                "source_plot": filename,
                "figure": out_path.name,
                "table": get_tabular_output_path(overview_dir, out_stem).name,
                "summary_rows": len(combined_summary),
            }
        )

    manifest = with_user_metadata(
        {
            "stage": "compare_overview",
            "generated_at_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "raw_source_dir": str(raw_bundle.source_dir),
            "transformed_source_dir": str(transformed_bundle.source_dir),
            "raw_snapshot_at": raw_snap,
            "transformed_snapshot_at": transformed_snap,
            "is_partial": raw_bundle.metadata.is_partial or transformed_bundle.metadata.is_partial,
            "generated": generated,
            "skipped": skipped,
        }
    )
    manifest_path = get_artifact_output_path(overview_dir, "manifest", "json")
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    if verbose:
        print(
            f"[eda.profile:overview] generated={len(generated)} skipped={len(skipped)} "
            f"manifest={manifest_path}"
        )
    return manifest


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for side-by-side overview generation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--plots",
        default="all",
        help="Comma-separated plot IDs/stems (e.g. 01,05,08) or 'all'.",
    )
    parser.add_argument(
        "--groups",
        default="all",
        help="Comma-separated plot groups when --plots=all: all, schema, cohort, features.",
    )
    parser.add_argument(
        "--profile-dir",
        type=Path,
        default=None,
        help="Override base directory for ETL profile CSVs (default: outputs/etl/transform/profile).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Override base directory for EDA profile outputs (default: outputs/eda/profile).",
    )
    parser.add_argument(
        "--panel-dpi",
        type=int,
        default=160,
        help="Rasterization DPI per stage panel (default: 160).",
    )
    parser.add_argument(
        "--allow-cross-snapshot",
        action="store_true",
        help="Allow side-by-side comparison across differing snapshot phases.",
    )
    parser.add_argument("--quiet", action="store_true", help="Suppress stdout summary lines.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for side-by-side raw vs. transformed overview plots."""
    args = parse_args(argv)
    if not args.quiet:
        opts = ", ".join(f"{k}={v}" for k, v in vars(args).items())
        print(f"[eda.profile.overview] Options: {opts}")
    plots = [token.strip() for token in args.plots.split(",") if token.strip()]
    groups = [token.strip().lower() for token in args.groups.split(",") if token.strip()]
    unknown_groups = [group for group in groups if group not in VALID_GROUPS]
    if unknown_groups:
        raise ValueError(f"Unknown --groups values: {unknown_groups}. Choose from {VALID_GROUPS}.")
    run_side_by_side_overview(
        plots=plots,
        groups=groups,
        profile_base_dir=args.profile_dir,
        output_base_dir=args.output_dir,
        allow_cross_snapshot=args.allow_cross_snapshot,
        panel_dpi=args.panel_dpi,
        verbose=not args.quiet,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
