<!-- Created: 2026-12-20 | Last updated: 2026-12-21 | Edit count: 2 -->
# Next-Phase Audit & Action Plan

Consolidated follow-up from two sources, **re-verified against live code on 2026-12-20**:

1. **Internal pipeline audit:** [`docs/pipeline_evaluation.md`](../pipeline_evaluation.md) (code & statistical review).
2. **External peer reviews:** `resources/audit/Fine-CADT-astra6.3-XGIGH.md`, `resources/audit/FINE_peer_review.pdf`, `resources/audit/FINE_checks.py`, and `resources/audit/cap-analysis.md` (cross-checked in the audit review session).

> **Bottom line:** All four previously flagged high-severity pipeline bugs in `main.py`, `resampling/balance.py`, `h2/h4/h6/main.py`, and `rule_based/model.py` (plus `first_tx_ts` export and `WeightedGBDT` depth/L2 scaling) are **already fixed in code**. What remains open are one real H3 code defect, several methodological/statistical gaps for the next phase, and manuscript/citation corrections.

---

## 1. Already Fixed in Live Code (Verified 2026-12-20)

Do **not** re-open these as bugs unless a regression appears:

| Area | Item | Verified Evidence |
| --- | --- | --- |
| Orchestration | `main.py` passes CLI flags & runs `run_resampling_pipeline()` | `main.py:30,76,91` |
| Resampling | `balance.py` reads `before_resampling/{full,capped}/<h>`, avoids joining on `timestamp`, maps `omega_squared` | `src/scripts/hypothesis_testing/resampling/balance.py:269-270,293,339-340` |
| HT (`after_resampling`) | `h2`, `h4`, `h6` compute `matched_prop_rows` on the matched cohort alongside `full_prop_rows` | `h2/main.py:202-220`, `h4/main.py:156-190`, `h6/main.py:241-260` |
| STL (`rule_based`) | Removed mislabeled `rule_h1_burst` and `.fillna(0.0)` on `log1p_cv_delta_t_all` | `src/scripts/statistical_learning/rule_based/model.py` |
| STL (`preprocessing`) | `first_tx_ts` exported in L3 + DuckDB fallback `attach_first_tx_ts()`; collinear `b_2_4 * cv_all` removed | `05_wallet_features.sql:98`, `preprocessing.py:150-160,442-499` |
| STL (`ml`) | `WeightedGBDT` upgraded to `max_depth=3`; GLM L2 penalty fixed to `l2_reg=1e-3` without `1/n_samples` shrinkage | `src/scripts/statistical_learning/ml/model.py:16,40-42,150-201` |
| Workflow / CI | Serving DDL parity check (`wallet_serving` / `wallet_hop_serving`), advisory `mypy` CI job, and schema-bump/reason-code contract docs | `03d7dda`, `68eeec8`, `3945666` (`src/scripts/check_invariants.py`, `.github/workflows/ci.yml`, `docs/context/export_contract.md`, `docs/dev/handoff_webapp.md`) |

---

## 2. Open Code & Statistical Gaps (Next Phase)

Split fixes into stage-scoped branches per [`github_convention.md`](../dev/github_convention.md).

### Priority 1 — Fix Before Any Re-run or Defense Claim

- [ ] **H3 timestamp tie-grouping bug (`author/hp_test`, `BUG-h3`)**
  - **File:** `src/scripts/hypothesis_testing/h3/data.py:115-145` (`window_pass`)
  - **Issue:** Slides `left` one event at a time even when multiple events share the same timestamp `t[left]`. For 9 simultaneous transfers `[100, 1, 1, 1, 1, 1, 1, 1, 1]`, removing the first row drops `CV` from `2.75` to `0.0` and makes the rule order-dependent.
  - **Done when:** All events with identical timestamp enter/exit the window as one group, with a unit test covering the 9-transfer tie case in both forward and reversed order.

- [ ] **Check `assumptions.py` equal-variance label (`author/hp_test`, `BUG-shared`)**
  - **File:** `src/scripts/hypothesis_testing/shared/assumptions.py:286`
  - **Issue:** Unconditionally prints `"Welch ANOVA required"` regardless of `equal_var_at_005`.
  - **Done when:** Message branches on `equal_var_at_005`.

### Priority 2 — Methodological & Modeling Hardening (Capstone 2)

- [ ] **Simple baseline & activity-band reporting (`author/stl`, `FEAT-combined`)**
  - **Why:** Peer review found bidirectional USDT eligibility alone catches `13,900` vs. `13,902` illicit wallets at `~1% FPR` (`81.54%` vs. `81.56%` recall), and within-band Recall@1%FPR drops to `5.05%–18.35%`.
  - **Action:** Always report (a) simple eligibility-only baseline, (b) activity-only baseline, and (c) per-band PR-AUC / Recall@1%FPR alongside aggregate metrics. Evaluate models on **PR-AUC within fixed activity bands**, not aggregate ROC-AUC.

- [ ] **Covariate balance & era confounding (`author/hp_test`, `FEAT-resampling`)**
  - **Why:** Current 2D CEM matches on `activity_band × has_usdt`, leaving residual imbalance (`|SMD| = 0.451` on `log1p_usdt_tx_count`, `0.394` on calendar era, `3.011` in `tx_100+` USDT).
  - **Action:** Add temporal-era / USDT-volume matching or propensity/CEM ATT weighting (`resampling/design.py`) for general `matching_ratio != 1.0`, and verify post-match `|SMD| < 0.10` across all reported covariates.

- [ ] **Independent holdout & ground-truth validation (`author/stl`, `FEAT-validation`)**
  - **Why:** ~`47.5%` of positive blacklist rows lack listing timestamps (risk of post-freeze leakage), and the promised Huione-linked holdout evaluation was never executed.
  - **Action:** Run temporal holdout via `first_tx_ts` (`temporal_era_split`), isolate pre-listing transactions for dated seeds, and add an independent external holdout evaluation (e.g., reserved Huione set) with zero overlap against training/seed expansion.

- [ ] **Multiple-testing correction (`author/hp_test`, `FEAT-shared`)**
  - **Why:** Report commits to Benjamini–Hochberg (BH) FDR adjustment across hypothesis families, but outputs currently lack complete family-wise adjusted `q`-values.
  - **Action:** Add BH/FDR adjustment table over the primary hypothesis family and disclose any `boot_cap=10,000` subsampling (`shared/effects.py`).

- [ ] **H5 cluster-aware inference & selection-bias caveat (`author/hp_test`, `FEAT-h5`)**
  - **Why:** Unreachable addresses collapse into one artificial cluster during bootstrap, and removing `1.43M` suspicious overlaps from `licit` can inflate H5 separation.
  - **Action:** Fix unreachable-wallet clustering, report cluster-bootstrap `p_boot` (`0.1856`) alongside Fisher `p`, and document the selection-bias caveat on any H5 proximity claim.

- [ ] **L1/L3 feature-spec alignment (`author/etl`, `FEAT-features`)**
  - **H1:** Promote `avg_hold_time_prop` into L3 `wallet_features` (currently artifact-join interim) and enforce `in_out_vol_ratio_usdt >= 0.95` if keeping `S1` conjunction.
  - **H2:** Resolve token-scope asymmetry (`tx_lifetime_days` uses TRX+USDT vs. `burst_ratio_usdt` uses USDT only).
  - **H3 / H6:** Materialize 1.5h rolling-window and intra-session CV features in L3 instead of lifetime aggregates only.
  - **Self-transfers:** Add an explicit `is_self_transfer` flag in L1 (`01_clean_transactions.sql`) so L3 and EDA handle `from_address = to_address` identically.
  - **Future cutoff:** Replace hardcoded `DEFAULT_FUTURE_CUTOFF = 2026-11-27` (`clean/rules.py:24`) with snapshot-driven cutoff if newer data is ingested.
  - **H4 Stake 2.0 blind spot:** Note (or ingest) delegated Energy (`DelegateResourceContract`), since native TRX transfers miss Energy rental/delegation.

- [ ] **H1–H6 explainability consistency (`author/stl` + WA)**
  - **Why:** UI/report explanations must match the features actually driving `risk_score`.
  - **Action:** Generate investigator explanations directly from the active model config (`combined_score_config.json`) coefficients and observed flags; keep H5 (`h5_proximity_le2`) displayed separately ("H5 unavailable" when `NULL`).

- [ ] **Minor EDA cleanup (`author/eda`, `FEAT-additional`)**
  - Make `compute_threshold_sweeps()` symmetric (`additional/metrics.py:47-64`).
  - Align `compute_h6_sessionization_metrics()` direction/gap threshold (`OUT`-only vs. all-direction `cv_delta_t_all`).
  - Remove hardcoded wallet addresses in `compute_h3_rolling_window_metrics()` (`additional/metrics.py:616-624`).

- [ ] **Minor ETL lineage / modularity (`author/etl`, `FEAT-extract`)**
  - Split `src/scripts/etl/extract/main.py` (~2,053 lines) into focused modules (see `docs/dev/software_concepts/01-complexity-and-modules.md`).
  - Write explicit SQL row-count lineage to `_etl_runs` for `transformed` schema exports instead of assuming `"complete"` (`load/main.py:488-492`).

- [ ] **Cross-repo serving sync & CI hardening (`author/general` + `fine`)**
  - Sync `avg_hold_time_prop` into `fine`'s `apps/server/scripts/load-serving-bundle.ts` (present in `export_webapp.py` and `docs/dev/handoff_webapp.md`, absent from the older `webapp_serving_20261205T153950Z`-era loader) when cutting the next serving bundle, using the `expand → sync → verify` rule (`--verify-only` before `--replace`).
  - Emit machine-readable reason/eligibility codes (`not_in_snapshot`, `insufficient_activity_0_1_tx`, `null_metric`, `h5_unavailable`, `unlabeled_provisional`) in serving/manifest outputs as `fine` UI copy is updated.
  - Add a PostgreSQL 17 service-container job to `.github/workflows/ci.yml` once `psycopg`-backed SQL fixture tests are added under `src/scripts/`, and promote the advisory `mypy` job to a hard gate as typing findings clear.

---

## 3. Manuscript / Report & Citation Corrections (Docs Only)

Track in the LaTeX report (`submit/Group25_Report_FINE_LaTeX/`), separate from code PRs:

- [ ] Fix **two-arm vs. three-arm `n` labels**: H2 two-arm `N = 32,082` (not `68,988`), H6 all-tx two-arm `N = 30,435` (not `45,285`).
- [ ] Separate **H1 eligibility funnel** (`300,671 → 259,882 → 259,816`) from 2D-CEM matched cohort (`25,629`).
- [ ] Report **H5 cluster-bootstrap** `p_boot = 0.1856` alongside Fisher `p` (`3.45e-169`).
- [ ] Fix **H2 Simpson's paradox explanation**: `0–1` tx wallets are `NULL`/excluded from lifetime SQL; reversal comes from activity mix among eligible (`2–4` tx+) wallets.
- [ ] Keep **H6 timing-consistency conclusion** qualified by activity band (`5–19`: `+0.574`, `20–99`: `+0.204`, `100+`: `−0.411`).
- [ ] Add **data provenance bridge** between Table 13 CSV archives (`7.46M` tx) and the analytical PostgreSQL snapshot (`26.34M` raw → `26.09M` eligible tx). *(Check if already applied in `06_implementation.tex` before re-editing.)*
- [ ] Fix **citations**:
  - Add fifth author **Jonathan Taylor** to `james2023` (`references.bib`).
  - Correct **Möser et al. (2013)** attribution (mixing services paper, not three-stage laundering framework).
  - Explicitly credit **Tsai et al. (2024)** Feature 82 (`member Jaccard`) as prior work for H4.
  - Note **Bellei et al. (2024)** chose 6 hops for compute, not proximity-decay validation.
  - Add immutable commit hashes for GitHub references.
- [ ] Update **Appendix A screenshots** (or explicitly caption them as early legacy-rule UI mockups).
- [ ] Mark **blacklist/unflagged labels** as proxy labels, not independently verified criminal ground truth.

---

## 4. External Claims Verified as Overblown / False (Do Not Chase)

- **15× data-provenance "missing origin":** Data exists and reconciles (`26,343,989 - 154,288 - 95,493 = 26,094,208`); the issue was missing prose bridging the old CSV archive to the Nov 2026 PostgreSQL snapshot.
- **`hop_level = 0` SQL bug:** Logic in `01_cohort_wallet.sql` is sound; only the report wording needed precision (17,046 blacklisted addresses vs. 16,409 expansion seeds / 478 explicit hop-0 rows).
- **Deliberate fabrication / p-hacking allegations:** Both peer reviews found no evidence of fabrication; the fix is transparent reporting (BH FDR, cluster-bootstrap, simple baselines).
