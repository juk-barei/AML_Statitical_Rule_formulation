<!-- Created: 2026-12-20 | Last updated: 2026-12-20 | Edit count: 1 -->
# Hypothesis Testing (`src/scripts/hypothesis_testing/`)

Tests draft AML rules **`S1`–`S6`** (research questions **`H1`–`H6`**, statistical null/alternative **`H0`/`Ha`**) following the Lecture 05 eight-step workflow. Canonical terminology: [`docs/context/GLOSSARY.md`](../context/GLOSSARY.md).

---

## 1. Shared Engine & Pluggable Sampler (`shared/`)

- **Strategy pattern (`sampling.py`):** CLI selects `--sampler capped` (`before_resampling`) or `--sampler matched` (`after_resampling`). Runners accept `(snapshot, sampler)` and call `sampler.draw(snapshot, SampleRequest(columns, where_sql, cohorts)) -> WalletSample`.
  - **Snapshot guard:** Raises if `sample.snapshot_id != snapshot.snapshot_id` so full-frame denominators and sampled tests never mix exports.
  - **Stage routing:** `resolve_sampler_output_dir("<h>", sampler)` writes to `outputs/hypothesis_testing/{before_resampling,after_resampling}/<h>/`.
  - **Cap:** `MAX_WALLET_SAMPLE_ROWS = 100_000`.
- **Statistical engine:**
  - `assumptions.py`: Exact full-frame one-way random-effects ICC across `primary_seed_address` clusters in DuckDB SQL before any i.i.d. test, plus Brown–Forsythe and normality checks.
  - `omnibus.py` / `posthoc.py`: Welch's ANOVA + Games–Howell primary for `illicit` vs. `licit`; Kruskal–Wallis + Dunn distributional sensitivities; seed-cluster bootstrap for dependent `suspicious` wallets.
  - `effects.py` / `proportions.py`: $O(n \log n)$ Cliff's $\delta$ via `mannwhitneyu`; exact Fisher + Wilson/Newcombe CIs via `two_proportion_contrast` (`scope="matched"` vs. `scope="full_frame"`).

---

## 2. Tripartite Matched Cohort (`resampling/`)

Lives downstream of frozen L5 Parquet exports (never inside `etl/transform/` — matching depends on target-class counts and stays consumer-neutral).

- **Pure core + DuckDB shell:** `strata.py` defines `ACTIVITY_BANDS` (`tx_0_1`, `tx_2_4`, `tx_5_19`, `tx_20_99`, `tx_100_plus`) × `has_usdt` once for both Python and DuckDB SQL. `design.py` allocates CEM quotas and survey weights (`N_h / n_h`). `draw.py` uses deterministic `ORDER BY md5(entity_id || ':' || seed), entity_id`.
- **Whole-seed cluster integrity:** Excludes `19` mega-hub seeds (`> 10,000` wallets, `2,148,700` wallets logged in `nflow.csv`) and draws `500 / 15,598` whole `suspicious` seeds (`partial_seeds == 0`).
- **ML boundary:** Never fit scalers or CV splits on a pre-matched evaluation slice; partition raw wallets/clusters first.

---

## 3. H1–H6 Rules, Designs & Key Findings

> Early draft risk formula `R(A) = min(10, Σ w_i S_i)` is superseded by the calibrated Phase-1 score in [`scoring_contracts.md`](scoring_contracts.md).

| ID | Rule / Mechanism | Key Nuance & Snapshot Result |
| --- | --- | --- |
| **H1 (`S1`)** | Pass-through speed: avg hold time `<= 15m` (`900s`) AND `out/in >= 95%` | **Artifact-join interim** (`outputs/eda/additional/full/*_s1_hold_time_wallet.parquet`, snapshot-id guarded; pending L3 promotion). Both `capped` and `matched` return **`contradict`**: illicit holds *longer* (`δ = +0.267` capped, `+0.164` matched; avg S1 pass `7.26%` vs `26.52%` capped / `18.12%` matched). Full-frame MIN proxy flip (`+9.41pp`) is an activity-selection artifact that disappears after matching (`−16.09pp`). |
| **H2 (`S2`)** | Temporal burstiness: `tx_lifetime_days <= 7` AND 1h `burst_ratio_usdt >= 0.75` | Tests `log1p_tx_lifetime_days` (Welch primary, KW sensitivity, Games–Howell/Dunn, Cliff's `δ`) + Fisher/Wilson binary contrasts on `h2_pass_ge5` and `h2_pass_any_usdt` plus matched activity bands. |
| **H3 (`S3`)** | Spraying/funneling: fan-out `> 7` (`>= 8`) OR fan-in `>= 7` AND amount `CV < 0.05` in **same** 1.5h (`[t, t+5400s)`) USDT window | Two-pointer sliding multiset in `h3/data.py` over `clean_transactions.parquet` for candidate wallets (`out_degree_usdt >= 8 OR in_degree_usdt >= 7`). Both `capped` and `matched` return **`contradict`**: `s3_pass` is `~0.6%` illicit vs `~1.7–1.9%` licit (fixing EDA Figure 07's independent max/min window bug). |
| **H4 (`S4`)** | TRON gas co-occurrence: Jaccard `J(TRX funders, USDT receivers) >= 0.50` | Exact Fisher / Wilson-Newcombe CIs on `h4_pass` and `P(jaccard > 0)` (baseline + `is_1sun_dust = FALSE` no-dust TRX sensitivity) plus conditional positive-only Cliff's `δ`. |
| **H5 (`S5`)** | Seed proximity: normalized `2^(1-d)` (`hop 1 = 1.0 ... hop 4 = 0.125, hop 5 = 0; hop 0 = 1.0`) | **Not a two-arm score test** (licit has no hop/seed by construction). Phase A reports suspicious score distribution + within-`suspicious` gradient (Cochran–Armitage / Spearman with seed-cluster bootstrap). Phase B transaction-graph audit (`19.3M` edges, seed holdout `A=8,654 / B=8,392`) proves the graph is **small-world**: discriminative at **1–2 hops** (`+36.45pp` / `+81.17pp`), **saturated by 4 hops** (`licit 99.5%`) — use `d <= 2`, not `d <= 4`. |
| **H6 (`S6`)** | Inter-arrival consistency: `N >= 5` AND `CV(Δt) < 0.15` | Secondary two-sided test on `log1p_cv_delta_t_all` and `log1p_cv_delta_t_out` (Welch primary, KW sensitivity, Fisher/Wilson binary contrasts, seed-cluster bootstrap). Full-history caveat: no operational session split yet in L3. |

---

## Verification

```bash
python -m unittest src.scripts.hypothesis_testing.shared.tests.test_sampling
python -m unittest src.scripts.hypothesis_testing.shared.tests.test_shared_ht
python -m unittest src.scripts.hypothesis_testing.resampling.tests.test_resampling
python -m pytest src/scripts/hypothesis_testing/h1/tests/test_h1.py
python -m unittest src.scripts.hypothesis_testing.h3.tests.test_h3
python -m unittest src.scripts.hypothesis_testing.h5.tests.test_h5
```
