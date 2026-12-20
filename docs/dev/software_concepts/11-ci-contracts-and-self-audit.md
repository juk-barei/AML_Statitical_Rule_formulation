# CI contracts, test seams, and self-audit loop

- **Status:** proposed
- **Parent:** [`README.md`](README.md)
- **Use when:** adding CI checks, export/manifest verifiers, benchmark gates, or running an infra self-audit against external reference repos.

> Proposed companion inspired by an infrastructure review of `Sliden101/Taishan` and `Sliden101/payway-rs` (2026-12-20). Not normative until approved by the user.

## Scenario

Manual PR checklists drift. A script changes a CLI default (`viz` added to default stages), a test imports a missing dependency (`psycopg2`), or an extra `.parquet` file lingers in a snapshot directory after a re-export. Without automated CI and a repeatable self-audit loop, those issues stay invisible until handoff day.

## Code

```yaml
# .github/workflows/ci.yml — least privilege, frozen lockfile, ratchet backlog
permissions:
  contents: read
concurrency:
  group: ci-${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: true
```

```bash
# Fast checks (every PR / CI run)
uv sync --frozen --group dev
uv run python src/scripts/check_invariants.py
uv run pytest src/scripts/test_check_invariants.py -v

# Release / handoff check (stream-hashes multi-GB Parquet artifacts in 1 MiB chunks)
uv run python src/scripts/check_invariants.py --verify-sha256
```

## Rules (proposed)

1. **Automate invariants in CI with least privilege.** Run `uv sync --frozen`, `src/scripts/check_invariants.py`, and invariant unit tests in `.github/workflows/ci.yml` with `permissions: contents: read` and `concurrency` cancellation.
2. **Ratchet legacy backlogs instead of shipping a permanently red CI.** Keep pre-existing failures (`ruff` backlog, known broken tests) in explicitly commented `continue-on-error: true` steps until cleared, then tighten them to hard gates one by one.
3. **Fail closed on snapshot contracts and orphan files.** Verify every `manifest.json["tables"][*]["file"]` exists, matches `bytes`, carries a valid 64-hex `sha256`, and reject orphaned `*.parquet` files inside snapshot directories. Run `--verify-sha256` before handoff/release.
4. **Test through public seams and test the verifier.** Assert behavior at stage entry points, SQL fixtures, and temp dirs — not private helpers, internal formatting, or mock echoes. Every verification script ships with its own unit test (`src/scripts/test_check_invariants.py`).
5. **One machine-readable source of truth for shared contracts.** Keep shared constants (`phase` in `pyproject.toml`, table metadata/hashes in `manifest.json`) machine-readable rather than duplicated across code and prose.
6. **Codify benchmark acceptance gates.** Record baseline wall time, peak RSS, and primary/fallback targets for `src/scripts/benchmark/` runs before optimizing or claiming speedups.
7. **Run periodic infra self-audits (auto-research loop).**
   - Pick 1–2 well-engineered reference repos (similarly scoped tooling, CI, or verification patterns).
   - Compare side-by-side against our repo (`ci.yml`, lockfile, invariant checker, test suite, docs) without copying stack-irrelevant complexity.
   - Check live baselines first (`ruff`, `pytest`, `check_invariants.py`) and log newly discovered debt into `docs/todos/` rather than hiding it.
   - Land improvements in narrow, phased commits (`[FEAT-general]` / `[DOC-general]`) per `AGENTS.md`.

## Debate

- Should `ruff` and the full `pytest` suite be hard gates immediately?
  - Not until the current baseline backlog (221 `ruff` findings, `test_default_parse_args` drift, `psycopg2` import in `06_feat_hold_time.py`) is cleared in dedicated follow-up phases.
- Should `--verify-sha256` run on every push?
  - No: snapshots under `outputs/etl/load/` are gitignored multi-GB files not present on GitHub-hosted runners. Run `--verify-sha256` locally before handoff, publication, or release.
- Where should future auto-research findings be recorded?
  - Keep durable normative rules in `software_concepts/` (as `proposed` until user approval) and actionable engineering follow-ups in `docs/todos/`.
