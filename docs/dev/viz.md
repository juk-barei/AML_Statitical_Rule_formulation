<!-- Created: 2026-12-15 | Last updated: 2026-12-20 | Edit count: 3 -->
# Visualization Template (`src/scripts/viz/`)

Single-source-of-truth (SSOT) unified plotting template for `engineering` (pipeline/model diagnostics, assumption checks) and `internal` (reporting/presentation) modes over verified pipeline CSVs (`outputs/eda/...`, `outputs/hypothesis_testing/...`).

## Mode Presets

Both modes load [`src/scripts/viz/base.mplstyle`](../../src/scripts/viz/base.mplstyle) first and apply lightweight overrides in `get_rc_theme(mode, archetype=...)`. Core colors, font family, spine visibility, label conventions, and 300 DPI export settings never diverge.

| Mode | Purpose | Outputs (`<mode>_<metric>_<plot_type>.<ext>`) | Diagnostics & Labels |
| --- | --- | --- | --- |
| `engineering` | Diagnostics, assumption checks, provenance | 300 DPI PNG in `outputs/viz/engineering/` (PDF/SVG optional via `formats`) | Dashed major gridlines on by default, exact scientific `p = 6.20e-193`, Brown–Forsythe $F$ / variance ratio, provenance footer box |
| `internal` | Reporting & stakeholder presentation | 300 DPI PNG + vector PDF (`fonttype = 42`, SVG optional) in `outputs/viz/internal/` | Clean chrome (`axes.grid = False` unless opted in per axis), `p < 0.001`, human-readable labels with raw column identifiers rejected by `validate_public_label()` |

## Shared Visual Grammar

1. **Color system & accessibility:** Re-exports canonical tokens from `src/scripts/eda/_shared/style.py` (`illicit #C83E2B`, `suspicious #D9822B`, `licit #1F6F8B`, `unlabeled #7A8694`, `before #5B4B8A`, `ink #1F2933`, `meta #52606D`, `grid #E5E9EF`, `spine #CBD2D9`, `missing #94A3B8`). Note: `suspicious` (`#D9822B`) sits at WCAG contrast `2.93:1` against `#FFFFFF` (just under `3.0:1`), so plots pair color with redundant encodings (`COHORT_LINESTYLES`, `COHORT_MARKERS`) and distinct grayscale luminance (`0.309` vs. `0.159`/`0.135`). All cohort pairs pass Machado (2009) deuteranopia/protanopia separation tests in `test_viz_modes.py`.
2. **Typography & geometry:** Single sans-serif stack (`DejaVu Sans`, `Arial`, `Helvetica`) with fixed relative sizes in `TYPOGRAPHY_SCALE` (`title 12pt bold`, `subtitle 9pt`, `panel_title 10pt bold`, `axis_label 10pt`, `tick 9pt`, `legend 8.5pt`, `annotation 8pt`, `footer 7.5pt`). Canonical figure sizes per archetype live in `ARCHETYPE_FIGSIZE` (`single`, `wide`, `dual_panel`, `tall`, `grid_2x2`).
3. **Titles, units & transforms:** `apply_title_hierarchy()` sets declarative title + optional scope/sample subtitle (`format_sample_n(n)` -> `n = 5,000`). `format_axis_label()` emits `Metric Name (unit)` or `Metric Name (transform, unit)` from `METRIC_SPECS`. `format_compact_tick()` scales ticks (`50K`, `1.5M`) without repeating units. `configure_transform_axis()` handles `linear`, `log`, `log1p` (back-transforming via `expm1`), and `symlog`.
4. **Missing data, outliers, uncertainty & sorting:** Standardized via `MISSING_STYLE` (`#94A3B8` + `//` hatch), `OUTLIER_STYLE`, `UNCERTAINTY_STYLE` (`95% CI`, `capsize=3.5`), and `sort_categories()` (canonical order or sorted by value/median).
5. **Spines, gridlines & legends:** Top/right spines removed, `axes.axisbelow = True`, subtle dashed `#E5E9EF` gridlines, frameless legends via `place_legend()` with consistent inside or outside anchors.
6. **Export contract:** `save_figure(fig, out_dir, stem, mode, plot_type=...)` enforces `outputs/viz/<mode>/<timestamp>_<username>_<mode>_<stem>_<plot_type>.<ext>` via `output_utils.get_artifact_output_path(...)`. Vector exports keep `pdf.fonttype = 42`, `ps.fonttype = 42`, and `svg.fonttype = none`.

## Commands

```bash
python -m src.scripts.viz.main --mode all --overwrite
.venv/bin/pytest src/scripts/viz/tests/test_viz_modes.py -q
```
