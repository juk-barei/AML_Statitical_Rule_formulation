"""Unit tests for adaptive visualization themes, formatting, and output saving."""

from __future__ import annotations

import matplotlib.pyplot as plt
import pytest

from src.scripts.viz.main import build_parser
from src.scripts.viz.viz_modes import format_p_value, get_rc_theme, save_figure


def test_get_rc_theme_modes() -> None:
    pub = get_rc_theme("publication")
    aud = get_rc_theme("audit")
    assert pub["pdf.fonttype"] == 42
    assert pub["ps.fonttype"] == 42
    assert aud["figure.figsize"] != pub["figure.figsize"]
    with pytest.raises(ValueError, match="Unsupported visual mode"):
        get_rc_theme("invalid")  # type: ignore[arg-type]


def test_format_p_value() -> None:
    assert format_p_value(6.2e-193, "audit") == "p = 6.20e-193"
    assert format_p_value(6.2e-193, "publication") == "p < 0.001"
    assert format_p_value(0.0042, "publication") == "p = 0.004"
    assert format_p_value(0.1234, "publication") == "p = 0.12"


def test_save_figure_writes_user_scoped_outputs(tmp_path) -> None:
    fig_pub, ax_pub = plt.subplots()
    ax_pub.plot([0, 1], [0, 1])
    pub_paths = save_figure(fig_pub, tmp_path / "publication", "fig_test", "publication", overwrite=True)
    assert len(pub_paths) == 2
    assert {p.suffix for p in pub_paths} == {".png", ".pdf"}
    assert all(p.exists() and "_fig_test_publication" in p.name for p in pub_paths)

    fig_aud, ax_aud = plt.subplots()
    ax_aud.plot([0, 1], [0, 1])
    aud_paths = save_figure(
        fig_aud,
        tmp_path / "audit",
        "fig_test",
        "audit",
        audit_footer="Source: test.csv",
        overwrite=True,
    )
    assert len(aud_paths) == 1
    assert aud_paths[0].suffix == ".png"
    assert aud_paths[0].exists()
    assert "_fig_test_audit" in aud_paths[0].name


def test_cli_parser_has_help_and_quiet() -> None:
    parser = build_parser()
    actions = {a.dest: a for a in parser._actions if a.dest != "help"}
    assert set(actions) >= {"mode", "out_dir", "overwrite", "quiet"}
    for name, action in actions.items():
        assert action.help, f"Missing help text for --{name}"
