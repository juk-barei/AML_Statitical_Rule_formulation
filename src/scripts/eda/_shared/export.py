"""Uniform JupyterLab and CLI export helpers across all EDA sections."""
from __future__ import annotations

import inspect
import json
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.figure import Figure

from src.scripts.config import EDA_OUTPUT_DIR
from src.scripts.eda._shared.style import save_figure_and_table
from src.scripts.output_utils import get_artifact_output_path, with_user_metadata

VALID_EDA_SECTIONS: tuple[str, ...] = (
    "profile",
    "univariate",
    "bivariate",
    "multivariate",
    "additional",
)


def resolve_eda_section_output_dir(
    section: str,
    *,
    base_dir: Path | None = None,
    subdir: str | None = None,
) -> Path:
    """Resolve canonical output directory ``outputs/eda/<section>[/<subdir>]``.

    Avoids double-nesting when ``base_dir`` already ends with ``section``.

    Raises
    ------
    ValueError
        If ``section`` is not in ``VALID_EDA_SECTIONS``.
    """
    if section not in VALID_EDA_SECTIONS:
        raise ValueError(f"section must be one of {VALID_EDA_SECTIONS}, got {section!r}")
    root = Path(base_dir) if base_dir is not None else EDA_OUTPUT_DIR
    section_dir = root if root.name == section else root / section
    if not subdir:
        return section_dir
    clean_subdir = Path(subdir)
    if section_dir.name == clean_subdir.name and len(clean_subdir.parts) == 1:
        return section_dir
    return section_dir / clean_subdir


def export_eda_plot(
    plot_fn: Callable[..., tuple[Figure, Any, pd.DataFrame]],
    *args: Any,
    section: str,
    filename: str | None = None,
    export: bool = True,
    out_path: Path | None = None,
    output_base_dir: Path | None = None,
    subdir: str | None = None,
    dpi: int = 180,
    close: bool = False,
    **kwargs: Any,
) -> tuple[Figure, Any, pd.DataFrame]:
    """Call an EDA plot function with uniform inline display and optional PNG+CSV export.

    Designed for both JupyterLab cells (``close=False``, toggling ``export=EXPORT_PLOTS``)
    and headless runners (``close=True``). Delegates saving natively when ``plot_fn``
    accepts an ``out_path`` keyword parameter; otherwise writes paired PNG+CSV via
    ``save_figure_and_table`` after invoking ``plot_fn``.

    Raises
    ------
    ValueError
        If ``export=True`` without either ``out_path`` or ``filename``, or if
        ``section`` is invalid.
    """
    resolved_out_path: Path | None = None
    if out_path is not None:
        resolved_out_path = Path(out_path)
    elif export:
        if not filename:
            raise ValueError("export_eda_plot requires filename or out_path when export=True.")
        target_dir = resolve_eda_section_output_dir(
            section,
            base_dir=output_base_dir,
            subdir=subdir,
        )
        resolved_name = Path(filename).stem
        resolved_out_path = get_artifact_output_path(target_dir, resolved_name, "png")

    fn_params = inspect.signature(plot_fn).parameters
    accepts_out_path = "out_path" in fn_params or any(
        param.kind == inspect.Parameter.VAR_KEYWORD for param in fn_params.values()
    )

    if accepts_out_path:
        fig, axes, summary_table = plot_fn(*args, out_path=resolved_out_path, **kwargs)
    else:
        fig, axes, summary_table = plot_fn(*args, **kwargs)
        save_figure_and_table(fig, summary_table, resolved_out_path, dpi=dpi)

    if close:
        plt.close(fig)
    return fig, axes, summary_table


def write_section_manifest(
    section: str,
    output_dir: Path,
    *,
    snapshot_id: str,
    stage: str = "transformed",
    is_partial: bool = False,
    generated: Sequence[Mapping[str, Any]],
    skipped: Sequence[Mapping[str, Any]] = (),
    extra: Mapping[str, Any] | None = None,
) -> Path:
    """Write a standardized provenance ``manifest.json`` for an EDA section run."""
    if section not in VALID_EDA_SECTIONS:
        raise ValueError(f"section must be one of {VALID_EDA_SECTIONS}, got {section!r}")
    target_dir = Path(output_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {
        "section": section,
        "stage": stage,
        "snapshot_id": snapshot_id,
        "is_partial": bool(is_partial),
        "generated_at_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generated": [dict(entry) for entry in generated],
        "skipped": [dict(entry) for entry in skipped],
    }
    if extra:
        manifest.update(dict(extra))
    manifest_payload = with_user_metadata(manifest)
    manifest_path = get_artifact_output_path(target_dir, "manifest", "json")
    manifest_path.write_text(json.dumps(manifest_payload, indent=2) + "\n", encoding="utf-8")
    return manifest_path
