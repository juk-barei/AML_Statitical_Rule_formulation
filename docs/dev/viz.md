<!-- Created: 2026-12-15 | Last updated: 2026-12-20 | Edit count: 2 -->
# Visualization Modes (`src/scripts/viz/`)

Single-source-of-truth (SSOT) dual-mode plotting over verified pipeline CSVs (`outputs/eda/...`, `outputs/hypothesis_testing/...`).

## Two Modes

| Mode | Purpose | Outputs | Labels & p-values |
| --- | --- | --- | --- |
| `audit` | Engineering & reproducibility | PNG (`180 DPI`) with snapshot/provenance footer in `outputs/viz/audit/` | Raw column names (`log1p_cv_delta_t_all`), exact scientific notation (`p = 6.20e-193`) |
| `publication` | Reports & IEEE/academic papers | PNG (`300 DPI`) + vector PDF (`fonttype = 42`, zero Type-3 fonts) in `outputs/viz/publication/` | Math notation ($\ln(1 + \text{CV}_{\Delta t})$), `p < 0.001`, no debug footers |

## Architecture (`viz_modes.py`)

1. **Data layer:** Reads verified pipeline CSVs directly.
2. **Theme layer:** `get_rc_theme(mode)` applies Matplotlib `rcParams`; `DISPLAY_LABELS` maps schema columns to math labels; `format_p_value(p, mode)` formats p-values per mode.
3. **Export layer:** `save_figure(fig, out_dir, stem, mode)` writes user-scoped timestamped artifacts via `output_utils.get_artifact_output_path(...)`.
4. **Palette:** Follows the colorblind-safe split-complementary palette in [`eda.md`](eda.md) (`illicit #C83E2B`, `suspicious #D9822B`, `licit #1F6F8B`, before-resampling `#5B4B8A`, ink `#1F2933`).
