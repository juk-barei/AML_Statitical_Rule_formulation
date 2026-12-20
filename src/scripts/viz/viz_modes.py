"""Single-source-of-truth visualization template for 'engineering' and 'internal' modes.

Both modes load ``base.mplstyle`` and share identical color semantics, typography,
axis/unit labeling rules, and export contracts. Mode presets differ only in
diagnostic density (test statistics, exact p-values, provenance footers in
``engineering`` vs. streamlined presentation chrome in ``internal``).
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import matplotlib
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd

from src.scripts.config import COHORT_ORDER
from src.scripts.eda._shared.style import (
    BG_COLOR,
    COHORT_COLORS,
    COHORT_LINESTYLES,
    COHORT_MARKERS,
    GRID_COLOR,
    HOP_COLORS,
    INK_PRIMARY,
    INK_SECONDARY,
    PANEL_BG,
    SCHEMA_COLORS,
    SPINE_COLOR,
    STATUS_COLORS,
    TOKEN_COLORS,
)
from src.scripts.output_utils import get_artifact_output_path

VisualMode = Literal["engineering", "internal"]
PlotArchetype = Literal["single", "wide", "dual_panel", "tall", "grid_2x2"]
ExportFormat = Literal["png", "pdf", "svg"]
TransformScale = Literal["linear", "log", "log1p", "symlog"]

BASE_STYLE_PATH: Path = Path(__file__).with_name("base.mplstyle")

# Canonical semantic palette — identical across engineering and internal modes.
PALETTE: dict[str, str] = {
    **COHORT_COLORS,
    "before": SCHEMA_COLORS["both"],
    "after": COHORT_COLORS["licit"],
    "ink": INK_PRIMARY,
    "meta": INK_SECONDARY,
    "grid": GRID_COLOR,
    "spine": SPINE_COLOR,
    "bg": BG_COLOR,
    "panel_bg": PANEL_BG,
    "alert": STATUS_COLORS["dropped"],
    "missing": "#94A3B8",
}

# Canonical figure sizes (width, height in inches) by plot archetype.
ARCHETYPE_FIGSIZE: dict[PlotArchetype, tuple[float, float]] = {
    "single": (7.2, 4.4),
    "wide": (9.2, 4.4),
    "dual_panel": (10.0, 4.6),
    "tall": (7.2, 6.2),
    "grid_2x2": (10.0, 8.0),
}

# Fixed relative typography scale shared by both modes.
TYPOGRAPHY_SCALE: dict[str, dict[str, Any]] = {
    "title": {"fontsize": 12.0, "fontweight": "bold", "color": INK_PRIMARY},
    "subtitle": {"fontsize": 9.0, "fontweight": "normal", "color": INK_SECONDARY},
    "panel_title": {"fontsize": 10.0, "fontweight": "bold", "color": INK_PRIMARY},
    "axis_label": {"fontsize": 10.0, "fontweight": "normal", "color": INK_PRIMARY},
    "tick": {"fontsize": 9.0, "fontweight": "normal", "color": INK_SECONDARY},
    "legend": {"fontsize": 8.5, "fontweight": "normal", "color": INK_PRIMARY},
    "annotation": {"fontsize": 8.0, "fontweight": "normal", "color": INK_PRIMARY},
    "footer": {"fontsize": 7.5, "fontweight": "normal", "color": "#9A3412"},
}

# Uniform visual treatment for missing data, outliers, and uncertainty intervals.
MISSING_STYLE: dict[str, Any] = {
    "color": PALETTE["missing"],
    "hatch": "//",
    "edgecolor": INK_SECONDARY,
    "alpha": 0.65,
    "label": "Missing / NaN",
}

OUTLIER_STYLE: dict[str, Any] = {
    "marker": "o",
    "markersize": 3.5,
    "markerfacecolor": "none",
    "markeredgecolor": INK_SECONDARY,
    "alpha": 0.55,
    "linestyle": "none",
}

UNCERTAINTY_STYLE: dict[str, Any] = {
    "ecolor": INK_PRIMARY,
    "elinewidth": 1.1,
    "capsize": 3.5,
    "capthick": 1.0,
    "error_kw": {"ecolor": INK_PRIMARY, "elinewidth": 1.1, "capthick": 1.0},
    "ci_label": "95% CI",
}

# Raw identifier guard for internal/public axis labels and titles.
_RAW_ID_PATTERN = re.compile(r"^[a-z][a-z0-9]*(?:_[a-z0-9]+){2,}$")


@dataclass(frozen=True)
class MetricSpec:
    """Human-readable label specification for a dataset metric."""

    name: str
    unit: str | None = None
    transform: str | None = None


METRIC_SPECS: dict[str, MetricSpec] = {
    "log1p_tx_lifetime_days": MetricSpec("Wallet Lifetime", unit="days", transform="log1p"),
    "tx_lifetime_days": MetricSpec("Wallet Lifetime", unit="days"),
    "burst_ratio_usdt": MetricSpec("1-Hour USDT Burst Ratio", unit="ratio"),
    "jaccard_index": MetricSpec("TRX–USDT Gas Jaccard Index", unit="normalized"),
    "cv_delta_t_all": MetricSpec("Inter-Arrival CV (All Tx)", unit="ratio"),
    "log1p_cv_delta_t_all": MetricSpec("Inter-Arrival CV (All Tx)", unit="ratio", transform="log1p"),
    "log1p_cv_delta_t_out": MetricSpec("Inter-Arrival CV (OUT-Only)", unit="ratio", transform="log1p"),
    "zero_share": MetricSpec("Exact-Zero Proportion", unit="%"),
    "shapiro_w": MetricSpec("Shapiro–Wilk Statistic W"),
    "stddev": MetricSpec("Group Standard Deviation"),
    "cliffs_delta": MetricSpec("Cliff's δ Effect Size"),
    "risk_diff_a_minus_b": MetricSpec("Risk Difference", unit="pp"),
}

DISPLAY_LABELS: dict[str, str] = {
    **{
        key: (
            f"{spec.name} ({spec.transform}, {spec.unit})"
            if spec.transform and spec.unit
            else f"{spec.name} ({spec.transform or spec.unit})"
            if (spec.transform or spec.unit)
            else spec.name
        )
        for key, spec in METRIC_SPECS.items()
    },
    "tx_2_4": "2–4 tx",
    "tx_5_19": "5–19 tx",
    "tx_20_99": "20–99 tx",
    "tx_100_plus": "100+ tx",
}

__all__ = [
    "ARCHETYPE_FIGSIZE",
    "BASE_STYLE_PATH",
    "COHORT_COLORS",
    "COHORT_LINESTYLES",
    "COHORT_MARKERS",
    "COHORT_ORDER",
    "DISPLAY_LABELS",
    "ExportFormat",
    "HOP_COLORS",
    "METRIC_SPECS",
    "MISSING_STYLE",
    "MetricSpec",
    "OUTLIER_STYLE",
    "PALETTE",
    "PlotArchetype",
    "SCHEMA_COLORS",
    "STATUS_COLORS",
    "TOKEN_COLORS",
    "TYPOGRAPHY_SCALE",
    "TransformScale",
    "UNCERTAINTY_STYLE",
    "VisualMode",
    "annotate_median_label",
    "apply_title_hierarchy",
    "configure_transform_axis",
    "contrast_ratio",
    "format_axis_label",
    "format_compact_tick",
    "format_p_value",
    "format_sample_n",
    "get_rc_theme",
    "place_legend",
    "relative_luminance",
    "rgb_distance",
    "save_figure",
    "simulate_cvd",
    "sort_categories",
    "validate_public_label",
]


# ---------------------------------------------------------------------------
# Color accessibility & contrast utilities
# ---------------------------------------------------------------------------


def _hex_to_rgb01(hex_color: str) -> tuple[float, float, float]:
    value = hex_color.lstrip("#")
    if len(value) != 6:
        raise ValueError(f"Expected 6-digit hex color, got {hex_color!r}")
    return (
        int(value[0:2], 16) / 255.0,
        int(value[2:4], 16) / 255.0,
        int(value[4:6], 16) / 255.0,
    )


def _linearize_channel(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def relative_luminance(hex_color: str) -> float:
    """Compute WCAG 2.1 relative luminance in [0, 1] for a hex color."""
    r, g, b = (_linearize_channel(c) for c in _hex_to_rgb01(hex_color))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(hex_a: str, hex_b: str) -> float:
    """Compute WCAG 2.1 contrast ratio between two hex colors (range 1.0–21.0)."""
    l1, l2 = sorted((relative_luminance(hex_a), relative_luminance(hex_b)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


def simulate_cvd(hex_color: str, kind: Literal["deuteranopia", "protanopia"]) -> tuple[float, float, float]:
    """Simulate full deuteranopia or protanopia using Machado (2009) matrices."""
    r, g, b = _hex_to_rgb01(hex_color)
    if kind == "deuteranopia":
        matrix = (
            (0.367322, 0.860646, -0.227968),
            (0.280085, 0.672501, 0.047413),
            (-0.011820, 0.042940, 0.968881),
        )
    elif kind == "protanopia":
        matrix = (
            (0.152286, 1.052583, -0.204868),
            (0.114503, 0.786281, 0.099216),
            (-0.003882, -0.048116, 1.051998),
        )
    else:
        raise ValueError(f"Unsupported CVD simulation kind: {kind!r}")
    return tuple(
        min(1.0, max(0.0, row[0] * r + row[1] * g + row[2] * b))
        for row in matrix
    )  # type: ignore[return-value]


def rgb_distance(rgb_a: Sequence[float], rgb_b: Sequence[float]) -> float:
    """Euclidean distance between two normalized RGB triplets."""
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(rgb_a, rgb_b)))


# ---------------------------------------------------------------------------
# Theme loading & mode presets
# ---------------------------------------------------------------------------


def _validate_mode(mode: str) -> VisualMode:
    if mode not in ("engineering", "internal"):
        raise ValueError(f"Unsupported visual mode: {mode!r} (expected 'engineering' or 'internal')")
    return mode  # type: ignore[return-value]


def get_rc_theme(
    mode: VisualMode = "internal",
    *,
    archetype: PlotArchetype | None = None,
) -> dict[str, Any]:
    """Load ``base.mplstyle`` and apply lightweight preset overrides for the mode.

    Colors, fonts, spines, and label sizing remain identical across both modes;
    ``engineering`` enables subtle dashed gridlines on both axes by default for
    diagnostic reading, while ``internal`` keeps clean plot chrome.
    """
    resolved_mode = _validate_mode(mode)
    base_rc: dict[str, Any] = dict(
        matplotlib.rc_params_from_file(str(BASE_STYLE_PATH), use_default_template=False)
    )
    if archetype is not None:
        if archetype not in ARCHETYPE_FIGSIZE:
            raise ValueError(f"Unsupported plot archetype: {archetype!r}")
        base_rc["figure.figsize"] = ARCHETYPE_FIGSIZE[archetype]
    else:
        base_rc["figure.figsize"] = ARCHETYPE_FIGSIZE["dual_panel"]

    if resolved_mode == "engineering":
        base_rc["axes.grid"] = True
        base_rc["axes.grid.which"] = "major"
    else:
        base_rc["axes.grid"] = False
    return base_rc


# ---------------------------------------------------------------------------
# Labels, units, p-values, and sample context
# ---------------------------------------------------------------------------


def validate_public_label(label: str) -> str:
    """Raise ValueError if a public/internal label looks like a raw column identifier."""
    stripped = label.strip()
    if _RAW_ID_PATTERN.match(stripped):
        raise ValueError(
            f"Raw column identifier {label!r} is banned from internal/public labels. "
            "Provide a human-readable name via METRIC_SPECS or format_axis_label()."
        )
    return label


def format_axis_label(
    metric: str,
    *,
    unit: str | None = None,
    transform: str | None = None,
    mode: VisualMode = "internal",
) -> str:
    """Format an axis label as ``Metric Name (unit)`` with explicit transform when present.

    If ``metric`` is a known key in ``METRIC_SPECS``, it resolves to the canonical
    human-readable name, unit, and transform (unless overridden explicitly).
    In ``internal`` mode, raw snake_case identifiers are rejected.
    """
    resolved_mode = _validate_mode(mode)
    spec = METRIC_SPECS.get(metric)
    if spec is not None:
        name = spec.name
        resolved_unit = unit if unit is not None else spec.unit
        resolved_transform = transform if transform is not None else spec.transform
    else:
        name = metric
        resolved_unit = unit
        resolved_transform = transform
        if resolved_mode == "internal":
            validate_public_label(name)

    parts = [p for p in (resolved_transform, resolved_unit) if p]
    if parts:
        return f"{name} ({', '.join(parts)})"
    return name


def format_compact_tick(value: float, _pos: float | None = None) -> str:
    """Format tick numbers concisely (e.g., ``50K``, ``1.5M``) without repeating units."""
    if not math.isfinite(value):
        return ""
    abs_val = abs(value)
    if abs_val >= 1_000_000_000:
        scaled = value / 1_000_000_000
        return f"{scaled:g}B"
    if abs_val >= 1_000_000:
        scaled = value / 1_000_000
        return f"{scaled:g}M"
    if abs_val >= 1_000:
        scaled = value / 1_000
        return f"{scaled:g}K"
    if abs_val == 0:
        return "0"
    if float(value).is_integer():
        return f"{int(value)}"
    return f"{value:g}"


def format_p_value(p: float, mode: VisualMode) -> str:
    """Format p-values cleanly for internal mode vs. exact scientific notation for engineering."""
    resolved_mode = _validate_mode(mode)
    if resolved_mode == "engineering":
        return f"p = {p:.2e}"
    if p < 0.001:
        return "p < 0.001"
    if p < 0.01:
        return f"p = {p:.3f}"
    return f"p = {p:.2f}"


def format_sample_n(n: int) -> str:
    """Format a sample size consistently as ``n = 5,000``."""
    return f"n = {int(n):,}"


# ---------------------------------------------------------------------------
# Layout, annotations, transforms, and categorical sorting
# ---------------------------------------------------------------------------


def apply_title_hierarchy(
    fig: plt.Figure,
    title: str,
    *,
    subtitle: str | None = None,
    mode: VisualMode = "internal",
    y_title: float = 1.03,
    y_subtitle: float = 0.97,
) -> None:
    """Apply the canonical declarative title + optional scope/sample subtitle hierarchy."""
    resolved_mode = _validate_mode(mode)
    if resolved_mode == "internal":
        validate_public_label(title)
    fig.suptitle(title, y=y_title, **TYPOGRAPHY_SCALE["title"])
    if subtitle:
        fig.text(0.5, y_subtitle, subtitle, ha="center", va="top", **TYPOGRAPHY_SCALE["subtitle"])


def place_legend(
    target: plt.Axes | plt.Figure,
    *,
    handles: Sequence[Any] | None = None,
    labels: Sequence[str] | None = None,
    outside: bool = False,
    ncol: int = 1,
    loc: str | None = None,
    bbox_to_anchor: tuple[float, float] | None = None,
) -> Any:
    """Place a frameless legend using consistent anchor positions."""
    kwargs: dict[str, Any] = {
        "frameon": False,
        "ncol": ncol,
        "fontsize": TYPOGRAPHY_SCALE["legend"]["fontsize"],
    }
    if handles is not None and labels is not None:
        kwargs["handles"] = handles
        kwargs["labels"] = labels

    if outside:
        kwargs["loc"] = loc or "upper center"
        kwargs["bbox_to_anchor"] = bbox_to_anchor or (0.5, 0.93)
    else:
        kwargs["loc"] = loc or "best"
        if bbox_to_anchor is not None:
            kwargs["bbox_to_anchor"] = bbox_to_anchor
    return target.legend(**kwargs)


def annotate_median_label(
    ax: plt.Axes,
    x: float,
    y: float,
    median: float,
    *,
    unit: str | None = None,
    fmt: str = ".2f",
    ha: str = "center",
    va: str = "bottom",
    color: str | None = None,
) -> plt.Text:
    """Place a concise direct median annotation (with optional unit only when ambiguous)."""
    text = f"{median:{fmt}} {unit}".strip() if unit else f"{median:{fmt}}"
    return ax.text(
        x,
        y,
        text,
        ha=ha,
        va=va,
        fontsize=TYPOGRAPHY_SCALE["annotation"]["fontsize"],
        fontweight="bold",
        color=color or INK_PRIMARY,
    )


def configure_transform_axis(
    ax: plt.Axes,
    *,
    axis: Literal["x", "y"] = "y",
    scale: TransformScale = "linear",
    compact_ticks: bool = True,
    linthresh: float = 1.0,
) -> None:
    """Configure axis scaling and raw-magnitude tick formatting for transformed axes.

    For ``log1p``, ticks are assumed to lie in ``log1p(raw)`` space and tick labels
    display the back-transformed ``expm1(v)`` magnitude concisely so readers can
    interpret raw values directly.
    """
    target_axis = ax.xaxis if axis == "x" else ax.yaxis

    if scale == "log":
        if axis == "x":
            ax.set_xscale("log")
        else:
            ax.set_yscale("log")
        if compact_ticks:
            target_axis.set_major_formatter(mticker.FuncFormatter(format_compact_tick))
    elif scale == "symlog":
        if axis == "x":
            ax.set_xscale("symlog", linthresh=linthresh)
        else:
            ax.set_yscale("symlog", linthresh=linthresh)
        if compact_ticks:
            target_axis.set_major_formatter(mticker.FuncFormatter(format_compact_tick))
    elif scale == "log1p":
        def _log1p_formatter(val: float, pos: float | None = None) -> str:
            try:
                raw = float(np.expm1(val))
            except OverflowError:
                return ""
            if math.isfinite(raw) and abs(raw - round(raw)) < 1e-6:
                raw = float(round(raw))
            return format_compact_tick(raw, pos) if compact_ticks else f"{raw:g}"

        target_axis.set_major_formatter(mticker.FuncFormatter(_log1p_formatter))
    elif scale == "linear":
        if compact_ticks:
            target_axis.set_major_formatter(mticker.FuncFormatter(format_compact_tick))
    else:
        raise ValueError(f"Unsupported transform scale: {scale!r}")


def sort_categories(
    df: pd.DataFrame,
    value_col: str,
    category_col: str,
    *,
    ascending: bool = False,
    canonical_order: Sequence[str] | None = None,
) -> pd.DataFrame:
    """Sort rows by canonical group order when given, otherwise by value/median magnitude."""
    if canonical_order is not None:
        rank = {cat: idx for idx, cat in enumerate(canonical_order)}
        order_key = df[category_col].map(lambda c: rank.get(c, len(rank)))
        return df.assign(_sort_rank=order_key).sort_values("_sort_rank").drop(columns=["_sort_rank"])
    return df.sort_values(value_col, ascending=ascending, na_position="last")


# ---------------------------------------------------------------------------
# Export layer
# ---------------------------------------------------------------------------


def save_figure(
    fig: plt.Figure,
    out_dir: str | Path,
    stem: str,
    mode: VisualMode,
    *,
    plot_type: str = "chart",
    audit_footer: str | None = None,
    formats: Iterable[ExportFormat] | None = None,
    overwrite: bool | None = None,
) -> list[Path]:
    """Save a figure with canonical ``<mode>_<stem>_<plot_type>.<ext>`` naming.

    Defaults:
    - ``engineering``: 300 DPI PNG (+ optional provenance footer box)
    - ``internal``: 300 DPI PNG + vector PDF (``fonttype=42``); pass ``formats`` for SVG.
    """
    resolved_mode = _validate_mode(mode)
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    if resolved_mode == "engineering" and audit_footer:
        fig.text(
            0.01,
            0.01,
            audit_footer,
            **TYPOGRAPHY_SCALE["footer"],
            bbox=dict(boxstyle="round,pad=0.25", fc="#FFF7ED", ec="#FDBA74", lw=0.8),
        )

    fig.tight_layout(rect=[0, 0.05, 1, 0.94] if (resolved_mode == "engineering" and audit_footer) else [0, 0, 1, 0.94])

    resolved_formats: tuple[ExportFormat, ...]
    if formats is not None:
        resolved_formats = tuple(formats)
    elif resolved_mode == "internal":
        resolved_formats = ("png", "pdf")
    else:
        resolved_formats = ("png",)

    artifact_name = f"{resolved_mode}_{stem}_{plot_type}"
    saved: list[Path] = []
    for fmt in resolved_formats:
        if fmt not in ("png", "pdf", "svg"):
            raise ValueError(f"Unsupported export format: {fmt!r}")
        target = get_artifact_output_path(out_path, artifact_name, fmt, overwrite=overwrite)
        if fmt == "png":
            fig.savefig(target, dpi=300, bbox_inches="tight")
        else:
            fig.savefig(target, format=fmt, bbox_inches="tight")
        saved.append(target)

    plt.close(fig)
    return saved
