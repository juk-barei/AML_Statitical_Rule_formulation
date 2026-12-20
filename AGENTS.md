# AGENTS.md — project contract
<!-- Last updated: 2026-12-20 | Edit count: 23 -->

Short, enforceable contract for agents working in this repo.
Durable contracts live in `docs/context/` (`GLOSSARY.md`, `cohort_contract.md`, `export_contract.md`, `final_report.md`). Read only the doc your task branch touches.

## Task execution

Branch, label, and scope rules live in `docs/dev/github_convention.md` — read it before editing.

### 1. Scope gate (before any edit)
- Classify the request: area (`ETL`, `EDA`, `HP_TEST`, `STL`), subcategory (owning folder), and label (`BUG`, `FEAT`, `DOC`).
- One phase = one narrow scope (one subcategory + its tests + its docs). Split cross-scope requests into phases.
- **Stall before editing** if the working tree holds unrelated uncommitted changes or the request mixes scopes.

### 2. Stall response
Reply in this order and stop (do not execute any phase in the same turn):
1. **Alert:** uncommitted change or cross-scope conflict blocking work.
2. **Recommendation:** branch `author/{etl,eda,hp_test,stl,benchmark,general}` and commit `[LABEL-subcategory]: <short imperative description>` (`[DOC-...]` only for doc-only changes).
3. **Plan to completion:** each phase with its paths, scope (area / subcategory / label), and verification.
4. **Approval question:** ask the user to approve the plan before starting.

### 3. Phase loop
- Verify prerequisite before phase N: right branch, expected commit, no unrelated uncommitted files (else stall with §2).
- Edit only phase N's declared paths; verify with tests/lint/checks and report the evidence.
- Stop and ask the user to review with the recommended commit message. Wait for commit + explicit go-ahead before phase N+1.
- **Doc freshness trigger:** after renames, stage migrations, schema changes, or ingestion milestones, audit `AGENTS.md`, `README.md`, and `docs/` for stale paths or invariants and remind the user.
- Every stall and phase report names location (paths), scope (area / subcategory / label), and exact next user action.

## Data authority
- Canonical terminology (`docs/context/GLOSSARY.md`): rules `S1`–`S6`, research questions `H1`–`H6`, null/alternative `H0`/`Ha` (never `H1`), cohort levels `illicit`, `suspicious`, `licit`, `unlabeled` (never `background`; never pool `unlabeled` into `licit`).
- **PostgreSQL mirror** is the analysis dataset. Only `src/scripts/etl/extract/main.py` writes the local mirror; only `src/scripts/etl/load/main.py` writes shared exports.
- `datasets/*.csv` is a stale, partial export. Never mix CSV and mirror counts in one table or claim.
- Cite snapshot ID and full-frame row counts beside every quantitative claim.
- Use `src/.env.example` as the variable contract. Never read or print `src/.env`, connection strings, or credentials.

## Data access, memory, and export
Details and code patterns: `src/scripts/etl/README.md`, `docs/dev/etl_*.md`, `docs/context/export_contract.md`.
- **PostgreSQL computes; pandas displays.** Push filters, joins, cohort priority, eligibility, dedupe, and aggregation into SQL. Never load `accounts`, `transactions`, or `wallet_hops` wholesale into pandas.
- Return small results (wallet-level aggregates or bounded `50k–100k` samples). `LIMIT` is for exploration only; reported counts come from full-frame SQL.
- Stream row-level work via `engine.connect().execution_options(stream_results=True)` and `pd.read_sql_query(..., chunksize=50_000)`.
- L0 mirror (`illicit.*`, `licit.*`) is read-only and unindexed outside `extract/main.py`. Create transform-schema join-key indexes only after bulk materialization; Parquet `COPY` needs none; `wallet_serving` adds `address PRIMARY KEY` after bulk load.
- Express cleaning in transform SQL (applied identically across arms), report the n-flow, and never silently drop zero-event or undefined rows.
- **Export format:** Parquet for analysis handoff; CSV only for small manifests/dictionaries; managed PostgreSQL only for `wallet_serving`. DuckDB queries Parquet and does not replace the mirror or serving DB.
- **Snapshot naming:** `phase<N>_<stage>_<schema>_<UTC>` (`N` from `[tool.capstone].phase` in `pyproject.toml`; `stage` is `raw` or `transformed`). `manifest.json` must record `snapshot`, `directory`, `phase`, `stage`, and `schema` with counts/exclusions/hash.
- **Sampling:** sample wallets, never transaction rows. Census rare arms; keep all events for selected wallets; record seed, strata, cluster, and weights.

## Repository layout
- Code: `src/scripts/{etl,eda,hypothesis_testing,statistical_learning,benchmark,viz}`. Entry points are `main.py` inside each stage directory; tests live with the stage (`extract/tests/`, `load/tests/`, `transform/<module>/tests/`).
- **ETL (`src/scripts/etl/{extract,transform,load}`):** `profile/` is a read-only step inside `transform/{profile,clean,cohort,features}` (L1 clean, L2 cohort, L3 features + stateless `log1p`). Stateful ML scaling belongs in `statistical_learning/` fit on train folds only. Transform builds features for **all `H1`–`H6`** before export.
- **Hypothesis testing (`src/scripts/hypothesis_testing/{shared,resampling,h1,h2,h3,h4,h5,h6}`):** details in `docs/dev/hypothesis_testing.md`. `resampling/` runs downstream of frozen Parquet exports.
- **Outputs mirror code areas:** `outputs/{etl/{extract,transform/profile/{raw,transformed},load},eda/{univariate,bivariate,multivariate,profile,additional},hypothesis_testing/{before_resampling,after_resampling}/{shared,h1..h6},statistical_learning/{rule_based,ml,hong,combined},benchmark,viz/{engineering,internal}}`. Do not add top-level `outputs/` or `tasks/` folders without updating this file and `src/scripts/README.md`.
- **User-scoped outputs (`src/scripts/output_utils.py`):** set `username` via `uv run init-env` (`.user_config.toml`). New/updated scripts must write tabular CSVs to `<area>/<username>_<name>.csv` (`get_tabular_output_path`, `append_csv_rows` adding `timestamp`, `username`, `overwritten`) and artifacts to `<area>/<YYYY-MM-DD_HH-MM-SS>_<username>_<name>.<ext>` (`get_artifact_output_path`, `with_user_metadata`).
- **Software-design baseline:** `docs/dev/software_concepts/README.md`. Files marked `Status: Accept`/`accepted`/`approved` (`01`–`10`) are normative; only the user changes status.
- **Naming:** renames update Python, SQL, tests, docs, and output columns in one change with no aliases.

## Cohort contract

| Group | Rule |
| --- | --- |
| `illicit` | `blacklisted_wallets` plus hop-0 wallets |
| `suspicious` | `min(hop_level) ∈ 1..5` **and** not blacklisted |
| `licit` | External licit DB minus illicit/suspicious overlaps (cleaned in L2 `cohort_wallet`) |
| `unlabeled` | Universe minus illicit, suspicious, and licit; provisional, never called licit |

- **Priority:** blacklist wins at every hop (hop 1–5 blacklist is `illicit`, not `suspicious`).
- **Nesting:** `min_hop_level` is nested inside `suspicious`, never crossed with `wallet_class`.

## Inference & EDA rules
- Non-parametric tests relax normality/equal-variance, **not** dependence. `suspicious` is graph-derived from blacklisted seeds — use seed-cluster permutation/bootstrap, mixed models, or report as nested/descriptive.
- Clean independent contrast: **illicit vs licit** (verify overlap and sampling-frame compatibility before pooling).
- Follow Lecture 05 eight-step ANOVA workflow and Lecture 02 EDA structure (keep four-arm comparison inside numerical–categorical with `min_hop_level` nested inside `suspicious`).
- Report effect sizes, exact denominators, and an n-flow table (`wallet_class × filter`) for every response; never rely on p-values alone.
- Drop `hex_address` from analysis views unless explicitly required.
- Scripts (`src/scripts/`) are reproducible and print the numbers they support; notebooks (`src/notebooks/`) import them and stay read-only against the mirror.
- Every new rule, transform, or feature ships with a pure-rule test, SQL fixture test, and n-flow assertion where applicable. Cite script path + line number for every number taken from code.

## Documentation & task tracking
- **One source of truth:** `docs/context/` (durable decisions/glossary), `docs/dev/` (flat stage mechanism notes + `software_concepts/`; index: `docs/dev/README.md`), `docs/todos/` (audit follow-ups), `tasks/hypothesis_testing/` (live 8-step tracker for `H2`/`H4`/`H6`; move `done` tasks to `tasks/_archive/hypothesis_testing/<step>/`).
- **Doc header:** every authored Markdown doc puts `<!-- Created: YYYY-MM-DD | Last updated: YYYY-MM-DD | Edit count: N -->` (or `Last updated` + `Edit count` for pre-existing docs) on line 1–2 below H1; increment `Edit count` on every edit.
- **Boundary with code:** comments explain local invariants/why; docstrings state call contracts; `docs/dev/` owns mechanism, trade-offs, limits, verification, and commands. Mark history as history.
- **Current stage docs (read when touching the stage):** `docs/dev/scoring_contracts.md` (Hong H1/H3/H5 & combined Phase-1 score), `docs/dev/handoff_webapp.md` (`wallet_serving` WA/DEP handoff), `docs/dev/statistical_learning.md`, `docs/dev/viz.md`.
- **Task updates:** after runs, update touched `tasks/hypothesis_testing/<step>/main.md` and `H2.md`/`H4.md`/`H6.md` (`H1`/`H3`/`H5` update `docs/dev/hypothesis_testing.md`) with status (`todo`/`in_progress`/`blocked`/`done`), blockers, output, and date.

## Terminology
- **Hedgehog mode:** mirror directory categorization across `src/scripts/`, `outputs/`, `tasks/`, and `docs/dev/` (e.g., `etl/{extract,transform,load}`).
- **CLI convention:** every `ArgumentParser` in `src/scripts/` defines `help="..."` on every `add_argument(...)` and prints resolved options (with defaults) unless `--quiet` is passed.
