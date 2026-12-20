<!-- Created: 2026-11-27 | Last updated: 2026-12-20 | Edit count: 4 -->
## Summary *(optional)*

Closes #

## Area Affected

- [ ] ETL (`src/scripts/etl/{extract,transform,load}/`)
- [ ] EDA (`src/scripts/eda/`)
- [ ] Hypothesis Testing (`src/scripts/hypothesis_testing/`)
- [ ] Statistical Learning (`src/scripts/statistical_learning/`)
- [ ] Benchmark / Viz (`src/scripts/{benchmark,viz}/`)
- [ ] Documentation / Config (`docs/`, `.github/`, `AGENTS.md`, `README.md`)

## Verification & Testing

- [ ] `uv run ruff check .` passes with zero errors *(if code changed)*
- [ ] `uv run pytest <stage>/tests/` passes locally *(if code changed)*
- [ ] Verified against PostgreSQL mirror or frozen snapshot `phase<N>_<stage>_<schema>_<UTC>` *(never `datasets/*.csv`)*

## Checklist

- [ ] Follows `AGENTS.md` and `docs/dev/github_convention.md` (`author/<stage>`, `[LABEL-subcategory]: ...`)
- [ ] L0 mirror read-only outside `extract/main.py`; `unlabeled` never pooled into `licit`; `blacklist` wins at every hop
- [ ] No `src/.env` secrets, credentials, or unintended `hex_address` staged
- [ ] Updated affected docs with `Last updated` date and incremented `Edit count`
