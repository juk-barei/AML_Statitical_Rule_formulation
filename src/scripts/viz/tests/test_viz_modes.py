"""Unit tests for the unified 'engineering' and 'internal' visualization template."""

from __future__ import annotations

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest

from src.scripts.viz.main import build_parser
from src.scripts.viz.viz_modes import (
    ARCHETYPE_FIGSIZE,
    BASE_STYLE_PATH,
    COHORT_LINESTYLES,
    COHORT_MARKERS,
    MISSING_STYLE,
    OUTLIER_STYLE,
    PALETTE,
    UNCERTAINTY_STYLE,
    annotate_median_label,
    apply_title_hierarchy,
    configure_transform_axis,
    contrast_ratio,
    format_axis_label,
    format_compact_tick,
    format_p_value,
    format_sample_n,
    get_rc_theme,
    place_legend,
    relative_luminance,
    rgb_distance,
    save_figure,
    simulate_cvd,
    sort_categories,
    validate_public_label,
)


def test_base_style_exists_and_mode_parity() -> None:
    assert BASE_STYLE_PATH.exists()
    eng = get_rc_theme("engineering")
    internal = get_rc_theme("internal")

    shared_keys = [
        "font.family",
        "font.sans-serif",
        "axes.edgecolor",
        "axes.labelcolor",
        "text.color",
        "axes.spines.top",
        "axes.spines.right",
        "axes.axisbelow",
        "grid.color",
        "grid.linewidth",
        "grid.alpha",
        "figure.facecolor",
        "axes.facecolor",
        "pdf.fonttype",
        "ps.fonttype",
        "svg.fonttype",
        "savefig.dpi",
    ]
    for key in shared_keys:
        assert eng[key] == internal[key], f"Mode parity mismatch on {key}"

    assert internal["pdf.fonttype"] == 42
    assert internal["svg.fonttype"] == "none"
    assert internal["savefig.dpi"] == 300
    assert eng["axes.grid"] is True
    assert internal["axes.grid"] is False

    for archetype, size in ARCHETYPE_FIGSIZE.items():
        assert get_rc_theme("internal", archetype=archetype)["figure.figsize"] == size

    with pytest.raises(ValueError, match="Unsupported visual mode"):
        get_rc_theme("invalid")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="Unsupported plot archetype"):
        get_rc_theme("internal", archetype="unknown")  # type: ignore[arg-type]


def test_palette_contrast_and_colorblind_safety() -> None:
    bg = PALETTE["bg"]
    # Text/ink tokens must pass WCAG AA (>= 4.5:1) against white background.
    assert contrast_ratio(PALETTE["ink"], bg) >= 4.5
    assert contrast_ratio(PALETTE["meta"], bg) >= 4.5
    # Core categorical tokens: high contrast (suspicious #D9822B is documented at 2.93:1 with redundant encodings).
    assert contrast_ratio(PALETTE["illicit"], bg) >= 4.5
    assert contrast_ratio(PALETTE["licit"], bg) >= 4.5
    assert contrast_ratio(PALETTE["unlabeled"], bg) >= 3.0
    assert contrast_ratio(PALETTE["suspicious"], bg) >= 2.9

    arms = ["illicit", "suspicious", "licit", "unlabeled"]
    # Redundant non-color encodings must exist and be distinct for grayscale print safety.
    assert len({COHORT_LINESTYLES[a] for a in arms}) == len(arms)
    assert len({COHORT_MARKERS[a] for a in arms}) == len(arms)
    # Grayscale luminance sanity: suspicious stands distinctly lighter than illicit/licit.
    assert relative_luminance(PALETTE["suspicious"]) - relative_luminance(PALETTE["licit"]) > 0.15

    # Machado (2009) CVD pairwise RGB separation >= 0.18 across deuteranopia and protanopia.
    for kind in ("deuteranopia", "protanopia"):
        for i in range(len(arms)):
            for j in range(i + 1, len(arms)):
                d = rgb_distance(simulate_cvd(PALETTE[arms[i]], kind), simulate_cvd(PALETTE[arms[j]], kind))
                assert d >= 0.18, f"Low {kind} separation ({d:.3f}) for {arms[i]} vs {arms[j]}"


def test_labels_units_and_raw_identifier_guard() -> None:
    assert format_axis_label("log1p_cv_delta_t_all", mode="internal") == "Inter-Arrival CV (All Tx) (log1p, ratio)"
    assert format_axis_label("log1p_tx_lifetime_days", mode="internal") == "Wallet Lifetime (log1p, days)"
    assert format_axis_label("Duration", unit="s", mode="internal") == "Duration (s)"
    assert format_axis_label("Age", unit="Years", mode="internal") == "Age (Years)"
    assert format_axis_label("Salary", unit="K USD", mode="internal") == "Salary (K USD)"

    with pytest.raises(ValueError, match="Raw column identifier"):
        validate_public_label("log1p_cv_delta_t_all")
    with pytest.raises(ValueError, match="Raw column identifier"):
        format_axis_label("some_raw_column_name", mode="internal")
    # Engineering mode allows raw identifiers when inspecting pipeline columns.
    assert format_axis_label("some_raw_column_name", mode="engineering") == "some_raw_column_name"

    assert format_compact_tick(0) == "0"
    assert format_compact_tick(50_000) == "50K"
    assert format_compact_tick(150_000) == "150K"
    assert format_compact_tick(1_500_000) == "1.5M"
    assert format_sample_n(5_000) == "n = 5,000"


def test_format_p_value() -> None:
    assert format_p_value(6.2e-193, "engineering") == "p = 6.20e-193"
    assert format_p_value(6.2e-193, "internal") == "p < 0.001"
    assert format_p_value(0.0042, "internal") == "p = 0.004"
    assert format_p_value(0.1234, "internal") == "p = 0.12"


def test_transforms_sorting_and_style_tokens() -> None:
    fig, ax = plt.subplots()
    configure_transform_axis(ax, axis="y", scale="log1p")
    formatter = ax.yaxis.get_major_formatter()
    assert formatter(np.log1p(1_000), 0) == "1K"
    assert formatter(np.log1p(0), 0) == "0"

    configure_transform_axis(ax, axis="x", scale="log")
    assert ax.get_xscale() == "log"
    configure_transform_axis(ax, axis="y", scale="symlog", linthresh=1.0)
    assert ax.get_yscale() == "symlog"

    apply_title_hierarchy(fig, "Test Plot", subtitle="Sample (n = 100)", mode="internal")
    place_legend(ax, outside=True, ncol=2)
    txt = annotate_median_label(ax, 0.5, 1.0, 12.3, unit="s")
    assert txt.get_text() == "12.30 s"
    plt.close(fig)

    df = pd.DataFrame({"group": ["b", "c", "a"], "median": [2.0, 5.0, 1.0]})
    sorted_val = sort_categories(df, "median", "group", ascending=False)
    assert list(sorted_val["group"]) == ["c", "b", "a"]
    sorted_canon = sort_categories(df, "median", "group", canonical_order=["a", "b", "c"])
    assert list(sorted_canon["group"]) == ["a", "b", "c"]

    assert MISSING_STYLE["hatch"] == "//"
    assert OUTLIER_STYLE["marker"] == "o"
    assert UNCERTAINTY_STYLE["ci_label"] == "95% CI"


def test_save_figure_writes_canonical_mode_metric_plot_type(tmp_path) -> None:
    fig_int, ax_int = plt.subplots()
    ax_int.plot([0, 1], [0, 1])
    int_paths = save_figure(
        fig_int,
        tmp_path / "internal",
        "wallet_lifetime",
        "internal",
        plot_type="boxplot",
        formats=("png", "pdf", "svg"),
        overwrite=True,
    )
    assert len(int_paths) == 3
    assert {p.suffix for p in int_paths} == {".png", ".pdf", ".svg"}
    assert all(p.exists() and "_internal_wallet_lifetime_boxplot" in p.name for p in int_paths)

    fig_eng, ax_eng = plt.subplots()
    ax_eng.plot([0, 1], [0, 1])
    eng_paths = save_figure(
        fig_eng,
        tmp_path / "engineering",
        "wallet_lifetime",
        "engineering",
        plot_type="diagnostic",
        audit_footer="Source: test.csv",
        overwrite=True,
    )
    assert len(eng_paths) == 1
    assert eng_paths[0].suffix == ".png"
    assert eng_paths[0].exists()
    assert "_engineering_wallet_lifetime_diagnostic" in eng_paths[0].name


def test_cli_parser_has_modes_help_and_quiet() -> None:
    parser = build_parser()
    actions = {a.dest: a for a in parser._actions if a.dest != "help"}
    assert set(actions) >= {"mode", "out_dir", "overwrite", "quiet"}
    assert actions["mode"].choices == ["engineering", "internal", "all"]
    for name, action in actions.items():
        assert action.help, f"Missing help text for --{name}"
