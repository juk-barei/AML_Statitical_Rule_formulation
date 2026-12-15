"""Single-source-of-truth Matplotlib themes and helpers for 'audit' and 'publication' modes."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import matplotlib.pyplot as plt

from src.scripts.eda._shared.style import (
    BG_COLOR,
    COHORT_COLORS,
    GRID_COLOR,
    INK_PRIMARY,
    INK_SECONDARY,
    SCHEMA_COLORS,
    STATUS_COLORS,
)
from src.scripts.output_utils import get_artifact_output_path

VisualMode = Literal["audit", "publication"]

PALETTE = {
    **COHORT_COLORS,
    "before": SCHEMA_COLORS["both"],
    "after": COHORT_COLORS["licit"],
    "ink": INK_PRIMARY,
    "meta": INK_SECONDARY,
    "grid": GRID_COLOR,
    "alert": STATUS_COLORS["dropped"],
}

DISPLAY_LABELS = {
    "log1p_tx_lifetime_days": r"Wallet Lifetime $\ln(1 + L)$ [days]",
    "burst_ratio_usdt": r"1-Hour Burst Ratio $B_{1\mathrm{h}}$",
    "jaccard_index": r"TRX–USDT Gas Jaccard $J(w)$",
    "log1p_cv_delta_t_all": r"Inter-Arrival Dispersion $\ln(1 + \mathrm{CV}_{\Delta t})$ (All-tx)",
    "log1p_cv_delta_t_out": r"Inter-Arrival Dispersion $\ln(1 + \mathrm{CV}_{\Delta t})$ (OUT-only)",
    "tx_2_4": "2–4 tx",
    "tx_5_19": "5–19 tx",
    "tx_20_99": "20–99 tx",
    "tx_100_plus": "100+ tx",
}

_BASE_RC = {
    "font.family": "sans-serif",
    "font.sans-serif": ["DejaVu Sans", "Arial", "Helvetica"],
    "axes.unicode_minus": False,
    "axes.edgecolor": INK_PRIMARY,
    "axes.labelcolor": INK_PRIMARY,
    "text.color": INK_PRIMARY,
    "xtick.color": INK_SECONDARY,
    "ytick.color": INK_SECONDARY,
    "axes.linewidth": 0.8,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "grid.color": GRID_COLOR,
    "grid.linestyle": "--",
    "grid.linewidth": 0.6,
    "grid.alpha": 0.7,
    "figure.facecolor": BG_COLOR,
    "axes.facecolor": BG_COLOR,
}


def get_rc_theme(mode: VisualMode = "publication") -> dict:
    """Return a Matplotlib rcParams dictionary tailored to 'audit' or 'publication' mode."""
    if mode == "publication":
        return {
            **_BASE_RC,
            "figure.figsize": (8.5, 4.3),
            "font.size": 9.5,
            "axes.labelsize": 10.0,
            "axes.titlesize": 10.5,
            "xtick.labelsize": 9.0,
            "ytick.labelsize": 9.0,
            "legend.fontsize": 9.0,
            "lines.linewidth": 1.4,
            "lines.markersize": 5.5,
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
        }
    if mode == "audit":
        return {
            **_BASE_RC,
            "figure.figsize": (10.0, 5.2),
            "font.size": 10.0,
            "axes.labelsize": 10.5,
            "axes.titlesize": 11.5,
            "xtick.labelsize": 9.5,
            "ytick.labelsize": 9.5,
            "legend.fontsize": 9.5,
            "lines.linewidth": 1.6,
            "lines.markersize": 6.0,
        }
    raise ValueError(f"Unsupported visual mode: {mode!r}")


def format_p_value(p: float, mode: VisualMode) -> str:
    """Format p-values cleanly for publication vs. exact scientific notation for audit."""
    if mode == "audit":
        return f"p = {p:.2e}"
    if p < 0.001:
        return "p < 0.001"
    if p < 0.01:
        return f"p = {p:.3f}"
    return f"p = {p:.2f}"


def save_figure(
    fig: plt.Figure,
    out_dir: str | Path,
    stem: str,
    mode: VisualMode,
    audit_footer: str | None = None,
    overwrite: bool | None = None,
) -> list[Path]:
    """Save figure in mode-appropriate user-scoped format(s): PNG+PDF for publication, PNG+footer for audit."""
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    if mode == "audit" and audit_footer:
        fig.text(
            0.01,
            0.01,
            audit_footer,
            fontsize=7.5,
            color="#9A3412",
            bbox=dict(boxstyle="round,pad=0.25", fc="#FFF7ED", ec="#FDBA74", lw=0.8),
        )

    fig.tight_layout(rect=[0, 0.05, 1, 1] if (mode == "audit" and audit_footer) else None)

    saved: list[Path] = []
    artifact_name = f"{stem}_{mode}"
    if mode == "publication":
        png_target = get_artifact_output_path(out_path, artifact_name, "png", overwrite=overwrite)
        pdf_target = get_artifact_output_path(out_path, artifact_name, "pdf", overwrite=overwrite)
        fig.savefig(png_target, dpi=300, bbox_inches="tight")
        fig.savefig(pdf_target, format="pdf", bbox_inches="tight")
        saved.extend([png_target, pdf_target])
    else:
        png_target = get_artifact_output_path(out_path, artifact_name, "png", overwrite=overwrite)
        fig.savefig(png_target, dpi=180, bbox_inches="tight")
        saved.append(png_target)
    plt.close(fig)
    return saved
