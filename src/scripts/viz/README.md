# `src/scripts/viz`
<!-- Last updated: 2026-12-15 | Edit count: 1 -->

Adaptive dual-mode (`audit` and `publication`) figure generation reading verified tabular CSV outputs from `outputs/eda/` and `outputs/hypothesis_testing/`.

Design rationale and mode contract live in [`docs/dev/viz/visualization-modes-design.md`](../../../docs/dev/viz/visualization-modes-design.md).

## Commands

Run from the repository root:

```bash
python -m src.scripts.viz.main --help
python -m src.scripts.viz.main --mode all --overwrite
```

## Outputs

Writes user-scoped, timestamped artifacts via `output_utils.get_artifact_output_path(...)` under `outputs/viz/`:

- `outputs/viz/audit/`: 180 DPI PNGs with provenance footers and exact scientific-notation $p$-values.
- `outputs/viz/publication/`: 300 DPI PNGs and vector PDFs (`fonttype=42`) with mathematical notation and clean academic formatting.
