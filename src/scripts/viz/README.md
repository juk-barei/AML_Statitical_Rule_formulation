# `src/scripts/viz`
<!-- Last updated: 2026-12-20 | Edit count: 2 -->

Unified-template dual-mode (`engineering` and `internal`) figure generation reading verified tabular CSV outputs from `outputs/eda/` and `outputs/hypothesis_testing/`.

Both modes load [`base.mplstyle`](base.mplstyle) via `viz_modes.py` so color semantics, typography, axis/unit labels, and export contracts stay identical while diagnostic density varies by mode.

Full design rationale and accessibility/export contract live in [`docs/dev/viz.md`](../../../docs/dev/viz.md).

## Commands

Run from the repository root:

```bash
python -m src.scripts.viz.main --help
python -m src.scripts.viz.main --mode all --overwrite
```

## Outputs

Writes user-scoped, timestamped artifacts via `output_utils.get_artifact_output_path(...)` using `<mode>_<metric>_<plot_type>.<ext>`:

- `outputs/viz/engineering/`: 300 DPI PNGs with diagnostic cues (test statistics, exact scientific-notation $p$-values, provenance footers).
- `outputs/viz/internal/`: 300 DPI PNGs and vector PDFs (`fonttype=42`, SVG supported via `formats=("png", "svg")`) with clean presentation chrome and human-readable labels.
