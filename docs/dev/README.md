# Technical Documentation (`docs/dev/`)
<!-- Last updated: 2026-12-20 | Edit count: 2 -->

> Enforceable rules live in [`AGENTS.md`](../../AGENTS.md) (`docs/dev/` notes). This file is a quick index.

`docs/dev/` mirrors `src/scripts/` and `outputs/` so mechanism notes sit beside the areas they describe:

- [`ARCHITECTURE.md`](ARCHITECTURE.md) — high-level repository layout.
- [`github_convention.md`](github_convention.md) — branch, label, and commit rules.
- [`DEP_guides.md`](DEP_guides.md) / [`WA_guides.md`](WA_guides.md) — team handoff & setup guides.
- `etl/`, `eda/`, `hypothesis_testing/`, `statistical_learning/`, `viz/` — post-implementation mechanism notes (why a design was chosen, its limits, and how to verify it).
- [`software_concepts/`](software_concepts/README.md) — accepted pre-implementation design baseline (`01`–`10`).

## Output Naming Convention

All generated outputs under `outputs/` are scoped by the local username (`.user_config.toml` via `uv run init-env`) using `src/scripts/output_utils.py`:

- **Appendable CSVs:** `<username>_<name>.csv` with `timestamp`, `username`, and `overwritten` columns.
- **Artifacts (PNG, PDF, JSON, MD):** `<YYYY-MM-DD_HH-MM-SS>_<username>_<name>.<ext>`.
- **Overwrite mode (`--overwrite`):** removes prior `*_<username>_<name>.<ext>` artifacts for the current user and marks matching CSV rows `overwritten=True`.
