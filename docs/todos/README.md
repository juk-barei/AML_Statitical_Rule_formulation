<!-- Created: 2026-12-20 | Last updated: 2026-12-20 | Edit count: 1 -->
# Next-Phase Todos (`docs/todos/`)

Human-readable action items derived from completed audits and peer review. Each file tracks concrete next steps, owner branch/area, and acceptance criteria so work can be split into stage-scoped GitHub issues and PRs per [`github_convention.md`](../dev/github_convention.md).

## Index

| File | Scope | Status |
| --- | --- | --- |
| [`next_phase_audit.md`](next_phase_audit.md) | Consolidated code, statistical, and report gaps from the internal audit ([`pipeline_evaluation.md`](../pipeline_evaluation.md)) and external peer reviews (`resources/audit/`), verified against live code | Active |

## Relationship to Other Trackers

- `tasks/` tracks the live 8-step hypothesis-testing workflow (`H2`, `H4`, `H6`).
- `docs/todos/` tracks cross-cutting audit follow-ups and next-phase action items (Capstone 2 / post-submission hardening).
- Once a todo becomes an active implementation task, open a stage-scoped issue/branch (`author/{etl,eda,hp_test,stl,benchmark,general}`) and remove or mark it `done` here.
