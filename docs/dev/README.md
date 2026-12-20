# Technical Documentation (`docs/dev/`)
<!-- Last updated: 2026-12-20 | Edit count: 6 -->

> Enforceable rules live in [`AGENTS.md`](../../AGENTS.md). Sibling directories: [`docs/context/`](../context/GLOSSARY.md) (durable contracts & glossary) and [`docs/todos/`](../todos/README.md) (audit follow-ups & next-phase action items). `docs/dev/` is intentionally flat — one main-concept file per pipeline stage, plus `software_concepts/` (`01`–`10` accepted normative baseline).

## Index

- **Conventions & Onboarding**
  - [`github_convention.md`](github_convention.md) — branch, label, and commit rules.
  - [`team_guides.md`](team_guides.md) — DEP full-stack setup & WA serving quickstart.
  - [`handoff_webapp.md`](handoff_webapp.md) — full `wallet_serving` schema & web-app integration contract.
- **Pipeline Mechanism Notes**
  - [`etl_extract.md`](etl_extract.md) — Parquet source adapter & online DB process model.
  - [`etl_transform.md`](etl_transform.md) — DuckDB stage profiling, L1–L3 rules, and execution runbook.
  - [`etl_load.md`](etl_load.md) — DuckDB export path & DS/HT transformed handoff guide.
  - [`eda.md`](eda.md) — profile plots, colorblind-safe palette, Lecture 02 stages, and sensitivities.
  - [`hypothesis_testing.md`](hypothesis_testing.md) — shared engine, pluggable sampler, resampling, and `H1`–`H6`.
  - [`statistical_learning.md`](statistical_learning.md) — two-track modeling, CV/anti-leakage, and safeguards.
  - [`scoring_contracts.md`](scoring_contracts.md) — combined Phase-1 score & standalone Hong `H1`/`H3`/`H5` arm.
  - [`viz.md`](viz.md) — `audit` vs. `publication` visualization modes.
- **Normative Design Baseline**
  - [`software_concepts/`](software_concepts/README.md) — accepted pre-implementation specs (`01`–`10`) plus proposed CI/contract/self-audit companion (`11`).
- **CI & Automated Invariants**
  - `.github/workflows/ci.yml` — fast PR/push checks (`uv sync --frozen`, invariant checker, invariant unit tests, advisory lint/suite ratchet).
  - `src/scripts/check_invariants.py` — validates doc headers, backticked paths, and snapshot manifests (`--verify-sha256` for full digest checks).

## Output Naming Convention

All generated outputs under `outputs/` are scoped by the local username (`.user_config.toml` via `uv run init-env`) using `src/scripts/output_utils.py`:

- **Appendable CSVs:** `<username>_<name>.csv` with `timestamp`, `username`, and `overwritten` columns.
- **Artifacts (PNG, PDF, JSON, MD):** `<YYYY-MM-DD_HH-MM-SS>_<username>_<name>.<ext>`.
- **Overwrite mode (`--overwrite`):** removes prior `*_<username>_<name>.<ext>` artifacts for the current user and marks matching CSV rows `overwritten=True`.
