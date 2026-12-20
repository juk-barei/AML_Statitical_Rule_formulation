<!-- Created: 2026-11-27 | Last updated: 2026-12-20 | Edit count: 3 -->
## Scope

| Field | Value |
| --- | --- |
| **Area** | `ETL` / `EDA` / `HP_TEST` / `STL` / `benchmark` / `viz` / `general` |
| **Subcategory** | <!-- e.g. extract, profile, clean, cohort, features, load, univariate, h2, general --> |
| **Label** | `FEAT` / `BUG` / `DOC` *(use `DOC` only when zero code changed)* |
| **Branch** | `author/<stage>` (`etl`, `eda`, `hp_test`, `stl`, `benchmark`, `general`) |
| **Issue / Task** | <!-- #123 or tasks/... or N/A --> |

## Summary

- **What:** 
- **Why:** 

## Changed Paths

- **Code:** 
- **Tests:** 
- **Outputs:** 
- **Docs:** 

## Data & Evidence *(N/A for doc-only PRs)*

- **Source / Snapshot ID:** <!-- PostgreSQL mirror or phase<N>_<stage>_<schema>_<UTC> -->
- **Row counts / n-flow:** 
- **SQL / memory check:** <!-- if SQL or Parquet changed -->

## Verification

```bash
uv run pytest <stage>/tests/
```

- **Result:** 

## Checklist

- [ ] **Scope & Git:** One subcategory only; commits follow `[LABEL-subcategory]: <imperative description>`.
- [ ] **Data rules:** L0 mirror untouched outside `extract/main.py`; SQL-first; no `datasets/*.csv` mixed in; `blacklist` wins at every hop; `unlabeled` never pooled into `licit`.
- [ ] **Tests & Outputs:** Tests live in `<stage>/tests/`; outputs follow `outputs/<area>/...` via `output_utils.py`.
- [ ] **Hygiene & Docs:** No secrets or unintended `hex_address`; affected docs updated with date and edit count.

