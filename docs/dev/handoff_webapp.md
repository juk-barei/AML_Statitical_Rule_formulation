# Transformed Data Handoff Guide — Web Application Team
<!-- Created: 2026-11-28 | Last updated: 2026-12-21 | Edit count: 15 -->

- **Primary WA entry point:** [`team_guides.md`](team_guides.md) — short load-and-use guide.
- **Scope:** How the web application team consumes the frozen Phase-1 transformed Parquet snapshot and the combined Phase-1 score (`combined_score_config.json`), builds and indexes managed PostgreSQL `wallet_serving`, and maps the score/components to UI/API responses.
- **Ready-to-load bundles (OneDrive):** Option A wallet-only (`2.5 GB`, `webapp_serving_20261205T153341Z/`) or Option B wallet + hop lineage (`3.7 GB`, `webapp_serving_20261205T153950Z/`). The final combined score is precomputed by `export_webapp.py`; WA only loads `wallet_serving`.
- **Frozen snapshot:** `phase1_transformed_transform_20261127T224625Z` (`outputs/etl/load/phase1_transformed_transform_20261127T224625Z/`, `4.19 GB` total across 5 Parquet zstd files).
- **Calibrated model/rule exports (`full` mode):**
  - Rule-based (`4` files): `outputs/statistical_learning/rule_based/full/` (`2026-12-04_12-36-06_layhok14_rule_config.json`, `*_manifest.json`, `layhok14_cv_metrics.csv`, `layhok14_rule_weights.csv`).
  - ML Tier-1 GLM + Tier-2 GBDT (`5` files): `outputs/statistical_learning/ml/full/` (`2026-12-04_12-57-31_layhok14_ml_model.json`, `*_manifest.json`, `layhok14_coefficients.csv`, `layhok14_cv_metrics.csv`, `*_pr_and_calibration.png`).
  - **Combined Phase-1 all-rule score (`full`):** `outputs/statistical_learning/combined/full/2026-12-16_12-46-14_kimhong_combined_score_config.json` (plus manifest/CV metrics/thresholds/weights/operating points/PR-calibration PNG). Contract: [`scoring_contracts.md`](scoring_contracts.md).
  - *(Matching `capped/` exports live under `outputs/statistical_learning/{rule_based,ml,combined,hong}/capped/` for lightweight reference.)*
- **Related:** [`team_guides.md`](team_guides.md), [`etl_load.md`](etl_load.md), [`hypothesis_testing.md`](hypothesis_testing.md), [`software_concepts/02-layers-and-boundaries.md`](software_concepts/02-layers-and-boundaries.md).

> [!NOTE]
> `manifest.json` records `"partial": true` and per-table `"status": "unknown"` solely because the derived PostgreSQL `transform` schema has no `_etl_progress` ingestion tracking table. All 5 exported Parquet tables are **100% row-complete** and SHA-256 verified against the materialized local database.

---

## 1. Architecture Scenario: Why You Serve `wallet_serving` (Not Raw Transactions or DuckDB)

Suppose a user pastes a TRON address (`T...`) into the web UI to check its AML risk score under rules `S1`–`S6`.

- **Wrong path 1 — querying DuckDB from the web API:** DuckDB is an embedded single-writer OLAP library, not a multi-client server. Under concurrent HTTP requests it offers no connection pooling, role isolation, or high-concurrency point-lookup SLAs.
- **Wrong path 2 — loading all `26,189,701` rows of `clean_transactions.parquet` into the web database:** A live lookup does not need to scan 26M historical transfers per request; doing so bloats managed PostgreSQL storage (`~10 GB` with indexes) and turns a `< 5 ms` primary-key lookup into a multi-second aggregation.
- **Correct path:** Use DuckDB offline in a one-shot build job to join `wallet_features.parquet` + `cohort_wallet.parquet` (plus calibrated rule scores once DS finalizes weights), bulk `COPY` the resulting `9,876,867`-row wallet table into managed PostgreSQL `wallet_serving`, create `PRIMARY KEY (address)` and web-owned secondary indexes **after** bulk load, and serve point lookups via a read-only API role.

---

## 2. Snapshot Files to Consume (and Which to Skip)

Verify SHA-256 hashes from `manifest.json` before loading anything.

| Parquet file (`phase1_transformed_transform_20261127T224625Z__*.parquet`) | Rows | Size | Web App Action |
| --- | ---: | ---: | --- |
| `wallet_features.parquet` | `9,876,867` | `632 MB` | **Required (Primary).** Wallet-grain behavioral metrics, eligibility flags, and draft rule flags for `S1`–`S6`. |
| `cohort_wallet.parquet` | `9,876,867` | `261 MB` | **Required (Metadata join).** Provides `blacklisted_utc` and `has_blacklist_timestamp` (1:1 join on `wallet_address`). |
| `clean_wallet_hops.parquet` | `6,965,210` | `642 MB` | **Optional.** Load only if the UI renders seed-to-wallet hop lineage (`seed_address -> parent_address -> wallet_address`, `via_tx_hash`, `via_tx_status`). |
| `clean_transactions.parquet` | `26,189,701` | `2.65 GB` | **Do NOT load into web DB.** Analytical L1 archive used offline by DS (and offline batch job for `S3` 1.5h windowing). Can be omitted when transferring the serving bundle. |
| `clean_tx_conflicts.parquet` | `3,194` | `386 KB` | **Do NOT load into web DB.** ETL cross-schema audit log only. |

> [!WARNING]
> **Using `extract/main.py --source parquet` vs. DuckDB direct build:** `src/scripts/etl/extract/parquet_source.py` is designed to restore raw/transform mirror schemas (`--schema transform`), not to build `wallet_serving` directly. If you choose to ingest into a local staging PostgreSQL database with it:
> 1. Pass `--parq-allow-partial` (required because the derived `transform` manifest carries `"partial": true` / `"status": "unknown"`).
> 2. Pass `--tables wallet_features,cohort_wallet` (otherwise `--tables all` copies all `26,189,701` `clean_transactions` rows).
> 3. Create `wallet_serving` and `PRIMARY KEY (address)` afterward via SQL — `POST_INGEST_INDEXES` in `extract/main.py` only indexes raw L0 tables (`accounts`, `transactions`, `blacklisted_wallets`, `wallet_hops`).

### Handling `*_exact` Columns in `wallet_features.parquet`

`wallet_features.parquet` contains `73` columns: `58` typed core columns plus `15` `*_exact` `VARCHAR` shadow columns (emitted automatically by `load/main.py` whenever PostgreSQL stores an unconstrained `NUMERIC` so decimal text is preserved). **Ignore all `*_exact` columns when building `wallet_serving`** and select the typed `DOUBLE` / `BIGINT` / `BOOLEAN` columns.

---

## 3. Recommended `wallet_serving` Table & Column Contract

Keep `wallet_serving` narrow so the entire table (`~1.2–1.6 GB`) and its primary key (`~550 MB`) stay warm in PostgreSQL `shared_buffers`.

```sql
CREATE TABLE IF NOT EXISTS wallet_serving (
    address                    VARCHAR(40)  NOT NULL,
    wallet_class               VARCHAR(16)  NOT NULL,  -- illicit | suspicious | licit | unlabeled
    min_hop_level              SMALLINT,               -- 1..5 for suspicious ONLY; NULL otherwise
    primary_seed_address       VARCHAR(40),            -- nearest/lexicographically first illicit seed
    seed_count                 INTEGER      NOT NULL,
    blacklisted_utc            TIMESTAMPTZ,            -- non-NULL for 8,946 / 17,046 illicit wallets

    -- Headline behavioral summary for UI display
    total_tx_count             BIGINT       NOT NULL,
    usdt_tx_count              BIGINT       NOT NULL,
    trx_tx_count_excl_4444     BIGINT       NOT NULL,  -- excludes licit-only 4444.444444 spam artifact
    usdt_volume                DOUBLE PRECISION,
    tx_lifetime_days           DOUBLE PRECISION,

    -- Rule metrics (S1..S6)
    min_passthrough_sec_usdt   DOUBLE PRECISION,       -- S1 raw metric
    avg_hold_time_prop         DOUBLE PRECISION,       -- H1 hold-time input (ETL L3 or H1 artifact join)
    in_out_vol_ratio_usdt      DOUBLE PRECISION,       -- S1 volume ratio
    burst_ratio_usdt           DOUBLE PRECISION,       -- S2 (>=5 USDT events)
    burst_ratio_usdt_any       DOUBLE PRECISION,       -- STL feature (>=1 USDT event)
    in_degree_usdt             BIGINT,                 -- S3 / STL feature
    out_degree_usdt            BIGINT,                 -- S3 / STL feature
    fan_out_in_ratio_usdt      DOUBLE PRECISION,       -- S3 lifetime proxy
    amount_cv_usdt             DOUBLE PRECISION,       -- S3 lifetime proxy
    jaccard_index              DOUBLE PRECISION,       -- S4 gas co-occurrence
    cv_delta_t_all             DOUBLE PRECISION,       -- S6 inter-arrival CV

    -- Log1p & eligibility inputs consumed by rule_config.json and ml_model.json
    log1p_total_tx_count         DOUBLE PRECISION,
    log1p_usdt_volume            DOUBLE PRECISION,
    log1p_tx_lifetime_days       DOUBLE PRECISION,
    log1p_cv_delta_t_all         DOUBLE PRECISION,
    log1p_cv_delta_t_out         DOUBLE PRECISION,
    log1p_min_passthrough_sec_usdt DOUBLE PRECISION,
    elig_h1                      BOOLEAN,
    elig_h2_ge5                  BOOLEAN,
    elig_h4                      BOOLEAN,
    elig_h6_all                  BOOLEAN,
    elig_h6_out                  BOOLEAN,

    -- Draft rule flags & scores (score at API runtime from rule_config.json / ml_model.json, or pre-populate)
    s1_pass                    BOOLEAN,                -- DEPRECATED draft: MIN proxy; use hong_h1_long_hold_pass
    s2_pass                    BOOLEAN,                -- h2_pass_ge5 = 1
    s3_pass                    BOOLEAN,                -- RESERVED: NULL until 1.5h window S3 batch runs; never fill with the lifetime proxy
    s4_pass                    BOOLEAN,                -- h4_pass = 1
    s5_score                   DOUBLE PRECISION,       -- DEPRECATED draft: 10*2^(1-d), d<=4 is non-specific; use h5_proximity_le2
    s6_pass                    BOOLEAN,                -- h6_pass_all = 1
    risk_score                 DOUBLE PRECISION,       -- Combined Phase-1 calibrated probability from combined_score_config.json
    risk_tier                  VARCHAR(8),             -- low | medium | high | none (from combined operating points)

    -- Hong H1/H3/H5 score (provisional; standalone component/explainability score)
    hong_score                 DOUBLE PRECISION,       -- calibrated probability from hong_score_config.json
    hong_tier                  VARCHAR(8),             -- low | medium | high | none
    hong_h1_long_hold_pass     BOOLEAN,                -- learned long-hold indicator (not S1's <=15m MIN proxy)
    hong_h3_lifetime_proxy     BOOLEAN,                -- band-conditioned lifetime topology proxy (not S3)
    graph_distance_hops        INTEGER,                -- H5 separate graph audit input; NULL if unavailable
    h5_proximity_le2           BOOLEAN,                -- separate graph rule d <= 2; never in weighted score

    -- Combined Phase-1 component flags
    combined_h2_burst_pass     BOOLEAN,                -- H2 burst indicator (fixed Hok threshold)
    combined_h2_short_lifetime_pass BOOLEAN,           -- H2 short-lifetime indicator (tx_5_19 / tx_20_plus)
    combined_h4_gas_overlap_pass BOOLEAN,              -- H4 gas-overlap hurdle indicator
    combined_h6_band_cv_pass   BOOLEAN,                -- H6 band-conditioned CV indicator

    snapshot_id                VARCHAR(80)  NOT NULL,
    updated_at                 TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
```

### Hong H1/H3/H5 score (provisional)

The Hong arm is a **standalone component/explainability score**; it does not modify the H2/H4/H6
`rule_config.json`/`ml_model.json` exports. For the web app's single combined
Phase-1 `risk_score`, use §6.3 and `combined_score_config.json`; this section
remains the recipe for the standalone `hong_score`. Decision, artifact schema, and caveats:
[`docs/dev/scoring_contracts.md`](scoring_contracts.md).
Full narrative: `/home/KIMHONG/Documents/Socket/Y3T1/Capstone/Lab/STL/H1_H3_H5_End_to_End_Interpretation.md`.

- Artifact: `outputs/statistical_learning/hong/{capped,full}/<ts>_<user>_hong_score_config.json`
  plus `h5_proximity_rule.json`. Latest snapshot artifacts:
  `outputs/statistical_learning/hong/capped/2026-12-14_23-22-58_kimhong_hong_score_config.json`
  and `outputs/statistical_learning/hong/full/2026-12-14_23-26-53_kimhong_hong_score_config.json`.
  Always read thresholds/weights from the artifact; do not hardcode this example.
- Current learned values (snapshot 20261127): H1 `avg_hold >= 9059.9s` capped /
  `>= 8513.4s` full (≈2.4–2.5 h), opposite S1; H3 lifetime `in_degree_usdt`
  cutoffs `tx_0_1 >=1` (pooled), `tx_2_4 >=1`, `tx_5_19 >=2`, `tx_20_plus >=3`
  (weight concentrated in `tx_20_plus`); operating tiers capped
  `0.5393 / 0.5393 / 0.0520` (high/medium/low; high=medium) and full
  `0.5542 / 0.5542 / 0.0537`. H1+H3 OOF PR-AUC 0.4167 capped / 0.4378 full vs
  activity-only 0.1927 / 0.1918. H3 adds ranking lift but not Recall@1%FPR.
- Score: `R = β0 + w1·S_h1 + Σ_b w3,b·S_h3,b`; `p = Platt(R)`;
  `hong_tier` from cross-fitted low/medium/high operating points.
- **H1** (`hong_h1_long_hold_pass`): learned **long-hold** indicator. The matched
  evidence is the opposite of S1's `≤15m`; `s1_pass` (MIN proxy) is deprecated.
- **H3** (`hong_h3_lifetime_proxy`): band-conditioned lifetime `in_degree_usdt`
  (optionally `out_degree_usdt`/`amount_cv_usdt`) — a **proxy, not S3**.
  `s3_pass` stays NULL until the 1.5 h window batch exists.
- **H5** (`h5_proximity_le2`): separate `d ≤ 2` rule. The draft
  `s5_score = 10·2^(1−d)`, `d ≤ 4` is non-specific (licit ≈99.5% reachable at
  4 hops) and must not be presented as validated.
- Missingness: `NULL`/ineligible means **cannot pass** (indicator 0), never
  "safe"; display `"N/A (insufficient transactions)"`.
- Batch/runtime: precompute H1 average hold and H5 graph distance; H3 lifetime
  columns already exist. Do not run window scans at API runtime.

### Column Rules the UI Must Respect

1. **Never display `unlabeled` as `licit` or "safe".** Label the four cohorts distinctly: `illicit` (`17,046`), `suspicious` (`3,959,525`), `licit` (`5,180,495`), and `unlabeled` (`719,801` — unverified/provisional).
2. **Respect `NULL` eligibility:** A `NULL` in `jaccard_index`, `burst_ratio_usdt`, or `cv_delta_t_all` means **insufficient activity / ineligible**, **not zero risk**. Render `"N/A (insufficient transactions)"` rather than `0.0`.
3. **Use `trx_tx_count_excl_4444` and `trx_volume_excl_4444` for TRX UI metrics:** `1,017,778` licit TRX rows are upstream vanity address-poisoning spam converted at a hardcoded `0.225` rate (`4444.444444 TRX`); `826,853` licit wallets have no other TRX activity.
4. **Never expose `fee_trx` or schema-origin flags (`in_illicit_accounts`, `in_licit_accounts`) as risk indicators.** Those are crawl provenance flags, not on-chain behavior.

### Machine-Readable Reason Codes & Cross-Repo Schema Bumps

- **Use codes, not prose:** Downstream API/UI layers (e.g., `fine`) should map stable machine-readable reason/eligibility codes to localized copy rather than matching free-form strings or collapsing `NULL` into `0.0` / `false`:

| Code | Meaning | UI rule |
| --- | --- | --- |
| `not_in_snapshot` | Address absent from the frozen `wallet_serving` snapshot | Show unseen-wallet state; never default to `licit` or `low` |
| `insufficient_activity_0_1_tx` | `0–1` eligible transactions | Show ineligible state; do not zero-fill metrics |
| `null_metric` | Underlying metric or rule flag is `NULL` (ineligible) | Render `"N/A (insufficient transactions)"`, never `0.0` |
| `h5_unavailable` | `graph_distance_hops` / `h5_proximity_le2` is `NULL` | Show `"H5 unavailable"`, separate from weighted score |
| `unlabeled_provisional` | `wallet_class = 'unlabeled'` | Display distinctly as provisional; never label as `licit` / safe |

- **Schema-bump rule (expand → sync → verify):** `src/scripts/check_invariants.py` checks `wallet_serving` and `wallet_hop_serving` `CREATE TABLE` parity between `src/scripts/etl/load/export_webapp.py` and this document (excluding the optional standalone `hong_score` / `hong_tier` columns). Whenever columns change, add them as nullable first, update `fine`'s `apps/server/scripts/load-serving-bundle.ts`, and verify SHA-256 checksums (`--verify-only`) before loading with `--replace`.
  - *Known cross-repo delta (as of 2026-12-21):* `avg_hold_time_prop` is present in `export_webapp.py` and this DDL, but absent from `fine`'s older `webapp_serving_20261205T153950Z`-era `load-serving-bundle.ts`. Sync that column when cutting the next serving bundle.

---

## 4. Indexing Strategy (Managed PostgreSQL)

<<<<<<< HEAD
- **You do NOT need any Python modules from `data_analysis` for static `wallet_serving` lookups(rule-based):** `risk_score` and `s1_pass`–`s6_pass` are already precomputed in `wallet_serving.csv`.
- **Do NOT install or copy the full `data_analysis` repo into the web app** (it pulls in ETL, DuckDB, and scientific/plotting dependencies your API does not need).
- **If you score unseen live wallets or run Phase-2 ML (`glm` / `gbdt`) at API runtime:**
  - `2026-12-04_12-36-06_layhok14_rule_config.json` and `2026-12-04_12-57-31_layhok14_ml_model.json` are **100% self-contained** (all thresholds, weights, Platt calibration, scaling stats, and GBDT trees are stored in the JSON).
  - For a separate codebase, either ask the data team to precompute `glm_score` / `gbdt_score` into `wallet_serving.csv` (Phase 2) or extract a single standalone inference file (~100 lines, no `pandas`/`scipy` needed) matching `predict_wallet_from_rule_config` and `predict_wallet_from_ml_model` in `src/scripts/statistical_learning/`.

---

## 5. H1 Average Holding Time Sidecar (`transformed_avg_holding_time/`)

`wallet_features.parquet` (and the `2026-12-05` `wallet_serving` bundle) only ships `min_passthrough_sec_usdt` (the MIN proxy), not proportional average holding time (`avg_hold_time_prop`). To support Hong's redesigned H1 rule (`S_h1(w) = 1[avg_hold_time_prop(w) >= tau_h1]`) without rerunning PostgreSQL ETL, a standalone sidecar Parquet is exported from the same frozen snapshot (`phase1_transformed_transform_20261127T224625Z`):

- **Folder:** `outputs/etl/load/transformed_avg_holding_time/`
  - `s1_hold_time_wallet.parquet` — one row per eligible wallet (`usdt_in_volume > 0 AND usdt_out_volume > 0`), keyed by `wallet_address`
  - `manifest.json` — `snapshot_id` (`phase1_transformed_transform_20261127T224625Z`), `row_count`, `columns`, and `sha256`
- **Key columns:** `wallet_address`, `wallet_class`, `avg_hold_time_prop` (primary H1 metric, seconds), `median_hold_time_prop`, `min_hold_time_prop`, `avg_hold_time_fifo`, `median_hold_time_fifo`, `min_hold_time_fifo`, `matched_vol`, `excess_out_vol`.
- **Joining & NULL semantics:**
  - `LEFT JOIN` onto `wallet_features.parquet` / `wallet_serving` on `wallet_address` (same `snapshot_id`, no ETL rerun needed).
  - Wallets absent from `s1_hold_time_wallet.parquet` (or with `NULL` `avg_hold_time_prop`) are **ineligible** for H1 (`S_h1 = 0` in scoring; render `"N/A (insufficient transactions)"` in UI, never `0.0` seconds).
=======
Follow the project indexing policy (`AGENTS.md` — Indexing by consumer role): **bulk load first, build indexes after.** Maintaining a B-tree during a 9.88M-row load causes heavy WAL amplification and random page splits; creating it afterward runs a single sequential sort.

```sql
-- 1. Bulk-load into an unindexed staging table (wallet_serving_next) via COPY
-- 2. Build the primary key for O(log N) point lookups (~1–3 ms per wallet)
ALTER TABLE wallet_serving_next
    ADD CONSTRAINT wallet_serving_next_pkey PRIMARY KEY (address);

-- 3. Secondary indexes owned by the web app team (create ONLY what your endpoints query)
--    a) Filter by cohort or top-risk leaderboard
CREATE INDEX idx_wallet_serving_class_risk
    ON wallet_serving_next (wallet_class, risk_score DESC NULLS LAST);

--    b) Partial index for illicit/hop drilldowns (tiny footprint: ~17K illicit or ~3.96M suspicious)
CREATE INDEX idx_wallet_serving_seed
    ON wallet_serving_next (primary_seed_address)
    WHERE primary_seed_address IS NOT NULL;

-- 4. Refresh planner statistics before swapping live table
ANALYZE wallet_serving_next;
```

- **Optional hop lineage table (`wallet_hop_serving` from `clean_wallet_hops.parquet`):** If the UI shows hop paths for a looked-up address, bulk `COPY` `wallet_address, seed_address, parent_address, via_tx_hash, hop_level, direction, via_tx_status` and create `CREATE INDEX idx_hop_wallet ON wallet_hop_serving (wallet_address, hop_level);` **after** `COPY`. Remember `78.1%` (`5,441,596 / 6,965,210`) of hop edges are `via_tx_status = 'dust'` (1-SUN TRX) — surface `via_tx_status` as a badge in the graph viewer so users know whether a link was a real transfer or a 1-SUN dust spray.
- **Do NOT index `risk_score` or `wallet_class` before DS populates calibrated scores** if you want faster initial loads; add `idx_wallet_serving_class_risk` when `risk_score` is non-NULL.

---

## 5. Readiness Audit Against `S1`–`S6` Rules (What Is Ready vs. What Is Pending)

> **Current calibrated serving path:** the literal S1–S6 draft flags below are not the
> calibrated risk score. Use the combined Phase-1 `risk_score`/`risk_tier` from
> `combined_score_config.json` (§6.3); H3 is a lifetime proxy (not S3), H5 is the
> separate `d ≤ 2` flag, and Hok's Phase-2 ML model remains separate.

| Rule | Current Readiness in Snapshot | Ready Columns in `wallet_features` / `cohort_wallet` | Remaining Work Before Production |
| --- | --- | --- | --- |
| **S1** (Pass-Through Speed) | **Ready (minor assembly)** | `min_passthrough_sec_usdt`, `in_out_vol_ratio_usdt`, `h1_pass_15m`, `elig_h1` | Combine `h1_pass_15m = 1 AND in_out_vol_ratio_usdt >= 0.95` for joint rule trigger; DS may add 3-min/15-min tiered scoring or mean holding time. |
| **S2** (Temporal Burstiness) | **Ready** | `tx_lifetime_days`, `burst_ratio_usdt`, `h2_pass_ge5`, `elig_h2_ge5` | Wait for DS hypothesis testing (`H2`) to confirm/re-calibrate `7d` and `0.75` cutoffs. |
| **S3** (Spraying & Funneling) | **Gap (windowed rule)** | Lifetime proxies only: `in_degree_usdt`, `out_degree_usdt`, `fan_out_in_ratio_usdt`, `amount_cv_usdt`, `elig_h3` | DS must run a batch pass over `clean_transactions.parquet` for the **1.5-hour rolling window** degree (`>=7` / `>7`) + windowed `CV < 0.05` and ship `h3_pass`. |
| **S4** (TRON Gas Co-Occurrence) | **Ready** | `jaccard_index`, `h4_pass`, `elig_h4` | Wait for DS (`H4`) to verify `>= 0.50` cutoff (note: only `52 / 13,417` eligible illicit wallets pass at `0.50`; threshold/direction may change). |
| **S5** (Seed Proximity) | **Ready (1-line formula)** | `wallet_class`, `min_hop_level`, `seed_count`, `primary_seed_address` | Compute `s5_score = 10 * 2^(1 - min_hop_level)` for `min_hop_level BETWEEN 1 AND 4` (`0` for `5` or `NULL`; override to `10` for `wallet_class = 'illicit'`). |
| **S6** (Inter-Arrival Consistency) | **Ready** | `cv_delta_t_all`, `cv_delta_t_out`, `h6_pass_all`, `h6_pass_out`, `elig_h6_all` | Wait for DS (`H6`) to confirm/re-calibrate `< 0.15` cutoff (and decide all-direction vs OUT-only / session-split). |
| **Calibrated Rule & ML Risk Scoring** | **Ready (`full` & `capped` JSON exported)** | `combined_score_config.json`, `rule_config.json`, `ml_model.json`, `hong_score_config.json` + feature/eligibility inputs above | Use `combined_score_config.json` for the web app's Phase-1 `risk_score`/`risk_tier` (§6.3); `rule_config.json`/`ml_model.json` are Hok's separate arm and `hong_score_config.json` is the standalone Hong explanation score. |
| **Unseen Live Wallets** | **Out of snapshot scope** | Snapshot covers `9,876,867` wallets up to `2026-11-23` | Lookup misses (`404` in `wallet_serving`) need either an "Address not in static snapshot" state or an on-demand TronGrid fetcher running the exact `S1`–`S6` scoring logic. |

---

## 6. Main Operational Steps (Snapshot to Production API)

1. **Verify integrity:** Check `sha256sum` on all downloaded Parquet files against `manifest.json` before touching PostgreSQL.
2. **Option A — Build `wallet_serving_load.csv` via DuckDB (Recommended, streaming `< 2 GB` RAM):** Run a local DuckDB query joining `wallet_features.parquet` and `cohort_wallet.parquet` on `wallet_address`, dropping all `*_exact` columns, keeping all `log1p_*` and `elig_*` inputs needed by `rule_config.json` / `ml_model.json`, computing `s1_pass` and `s5_score`, and tagging `snapshot_id = 'phase1_transformed_transform_20261127T224625Z'`.
   ```sql
   -- DuckDB one-shot assembly into COPY-ready CSV (streaming, < 2 GB RAM)
   COPY (
     SELECT
       f.wallet_address AS address,
       f.wallet_class,
       f.min_hop_level,
       f.primary_seed_address,
       f.seed_count,
       c.blacklisted_utc,
       f.total_tx_count,
       f.usdt_tx_count,
       f.trx_tx_count_excl_4444,
       f.usdt_volume,
       f.tx_lifetime_days,
       f.min_passthrough_sec_usdt,
       f.in_out_vol_ratio_usdt,
       f.burst_ratio_usdt,
       f.burst_ratio_usdt_any,
       f.in_degree_usdt,
       f.out_degree_usdt,
       f.fan_out_in_ratio_usdt,
       f.amount_cv_usdt,
       f.jaccard_index,
       f.cv_delta_t_all,
       f.log1p_total_tx_count,
       f.log1p_usdt_volume,
       f.log1p_tx_lifetime_days,
       f.log1p_cv_delta_t_all,
       f.log1p_cv_delta_t_out,
       f.log1p_min_passthrough_sec_usdt,
       f.elig_h1,
       f.elig_h2_ge5,
       f.elig_h4,
       f.elig_h6_all,
       f.elig_h6_out,
       CASE WHEN f.elig_h1 THEN (f.h1_pass_15m = 1 AND f.in_out_vol_ratio_usdt >= 0.95) END AS s1_pass,
       CASE WHEN f.elig_h2_ge5 THEN (f.h2_pass_ge5 = 1) END AS s2_pass,
       CAST(NULL AS BOOLEAN) AS s3_pass,
       CASE WHEN f.elig_h4 THEN (f.h4_pass = 1) END AS s4_pass,
       CASE
         WHEN f.wallet_class = 'illicit' THEN 10.0
         WHEN f.min_hop_level BETWEEN 1 AND 4 THEN 10.0 * pow(2.0, 1 - f.min_hop_level)
         ELSE 0.0
       END AS s5_score,
       CASE WHEN f.elig_h6_all THEN (f.h6_pass_all = 1) END AS s6_pass,
       CAST(NULL AS DOUBLE) AS risk_score,
       'phase1_transformed_transform_20261127T224625Z' AS snapshot_id
     FROM read_parquet('phase1_transformed_transform_20261127T224625Z__wallet_features.parquet') f
     JOIN read_parquet('phase1_transformed_transform_20261127T224625Z__cohort_wallet.parquet') c
       USING (wallet_address)
   ) TO 'wallet_serving_load.csv' (HEADER, FORMAT CSV);
   ```
   **Option B — Load separate `transform` tables via `extract/main.py --source parquet` (if staging inside PostgreSQL):**
   ```bash
   python -m src.scripts.etl.extract.main \
     --source parquet \
     --parq-source-path /absolute/path/to/phase1_transformed_transform_20261127T224625Z \
     --schema transform \
     --tables wallet_features,cohort_wallet \
     --parq-allow-partial
   ```
   Then run `CREATE TABLE wallet_serving_next AS SELECT ...` inside PostgreSQL joining `transform.wallet_features` and `transform.cohort_wallet`, and apply step 4 below (`PRIMARY KEY (address)` + `ANALYZE`).
3. **Bulk load into staging table (`wallet_serving_next`, Option A):** Use PostgreSQL `\copy wallet_serving_next FROM 'wallet_serving_load.csv' WITH (FORMAT csv, HEADER true)` with zero indexes present.
4. **Create PK, secondary indexes, and `ANALYZE`:** Run the index block in §4, verify row count equals `9,876,867`, and test `EXPLAIN ANALYZE SELECT * FROM wallet_serving_next WHERE address = '<sample>';` (must show `Index Scan using wallet_serving_next_pkey`, `< 5 ms`).
5. **Atomic table swap & read-only role:** Swap `wallet_serving` ↔ `wallet_serving_next` inside a single `BEGIN; ... COMMIT;` transaction, grant `SELECT` only to the web API user, and log `snapshot_id` in your API health/metadata endpoint.

### 6.1 Scoring a Wallet Row from `rule_config.json` & `ml_model.json`

Once the API queries a row `wallet_row` (`dict`) from `wallet_serving`, score it directly with the exported JSON artifacts (or run the same helpers offline in a batch job before `COPY` if populating `wallet_serving.risk_score`):

```python
import json
from pathlib import Path
from src.scripts.statistical_learning.rule_based.model import predict_wallet_from_rule_config
from src.scripts.statistical_learning.ml.model import predict_wallet_from_ml_model

rule_cfg = json.loads(Path("outputs/statistical_learning/rule_based/full/2026-12-04_12-36-06_layhok14_rule_config.json").read_text())
ml_cfg = json.loads(Path("outputs/statistical_learning/ml/full/2026-12-04_12-57-31_layhok14_ml_model.json").read_text())

p_rule = predict_wallet_from_rule_config(wallet_row, rule_cfg)              # calibrated probability in [0, 1]
p_glm = predict_wallet_from_ml_model(wallet_row, ml_cfg, tier="glm")        # Tier-1 GLM probability
p_gbdt = predict_wallet_from_ml_model(wallet_row, ml_cfg, tier="gbdt")      # Tier-2 GBDT probability
```

`predict_wallet_from_rule_config` and `predict_wallet_from_ml_model` derive `activity_band` automatically from `total_tx_count` when omitted and handle `NULL`/`NaN` metrics without mutating raw feature columns.

### 6.2 Scoring a Wallet Row from `hong_score_config.json`

Mirror §6.1, but use the separate Hong artifact. It does not modify or replace the
H2/H4/H6 `rule_config.json`/`ml_model.json`.

```python
import json
from pathlib import Path
from src.scripts.statistical_learning.hong.main import predict_hong_score, predict_hong_tier

hong_cfg = json.loads(Path(
    "outputs/statistical_learning/hong/full/<ts>_<user>_hong_score_config.json"
).read_text())

p_hong = predict_hong_score(wallet_row, hong_cfg)   # calibrated probability
tier   = predict_hong_tier(p_hong, hong_cfg)        # high | medium | low | none
h5_le2 = (wallet_row["graph_distance_hops"] <= 2) if wallet_row.get("graph_distance_hops") is not None else None
```

**Required per-wallet inputs**

| Input | Source | Notes |
| --- | --- | --- |
| `total_tx_count` | `wallet_serving` | derives STL band (`tx_0_1`, `tx_2_4`, `tx_5_19`, `tx_20_plus`) |
| `avg_hold_time_prop` | H1 artifact batch join (`outputs/eda/additional/full/*_s1_hold_time_wallet.parquet`) | seconds; missing -> H1 indicator 0 (score is incomplete without it) |
| `in_degree_usdt` | `wallet_serving` | lifetime proxy; no window scan |
| `graph_distance_hops` | H5 BFS batch (`src/scripts/hypothesis_testing/h5/graph.py`) | only for the separate `d <= 2` rule |

**Batch build (recommended)** — before the `wallet_serving` swap:

1. Join the H1 artifact on `wallet_address` to get `avg_hold_time_prop`.
2. Keep `in_degree_usdt`, `total_tx_count` from `wallet_features`.
3. Attach `graph_distance_hops` from the H5 BFS batch (or leave NULL).
4. For each row, compute `hong_h1_long_hold_pass`, `hong_h3_lifetime_proxy`,
   `hong_score`, `hong_tier`, `h5_proximity_le2` using the JSON config.
5. Store the fields in `wallet_serving`; the API can then return them directly.
   Runtime arithmetic from the row + JSON is also valid; do not run H1/H5 batch
   jobs or window scans per request.

**Fields to return**

- `hong_score`, `hong_tier`
- `hong_h1_long_hold_pass`
- `hong_h3_lifetime_proxy` (label it “lifetime topology proxy”, **not S3**)
- `h5_proximity_le2` (separate; `NULL` if no graph distance)

**Do not**

- fill `s3_pass` with the lifetime proxy — `s3_pass` stays NULL until a 1.5 h
  window batch exists;
- present `s1_pass` (MIN proxy) as the Hong H1 signal;
- present `s5_score = 10·2^(1−d)`, `d ≤ 4` as validated — use `h5_proximity_le2`.

**Validation**

- Read the latest
  `outputs/statistical_learning/hong/full/<ts>_<user>_hong_score_config.json`;
  assert `snapshot_id` matches `wallet_serving.snapshot_id`.
- Recompute the documented test vector
  (`total_tx_count=150`, `avg_hold_time_prop=10000`, `in_degree_usdt=3` ->
  `p≈0.556`, `tier=high`) with `predict_hong_score`; tolerance `1e-12`.
- Rebuild the fields whenever the Hong artifact or snapshot changes.

#### Handoff checklist

- **Artifacts**
  - `hong_score_config.json` (latest `full`; record `snapshot_id`)
  - `h5_proximity_rule.json` (only if shipping H5)
- **Inputs**
  - `in_degree_usdt`, `total_tx_count` — already in `wallet_serving`
  - `avg_hold_time_prop` — from
    `outputs/eda/additional/full/*_s1_hold_time_wallet.parquet`; missing ->
    H1 indicator 0 and the score is incomplete
  - `graph_distance_hops` — only for H5, from the BFS batch
- **Schema**
  - Add `hong_score`, `hong_tier`, `hong_h1_long_hold_pass`,
    `hong_h3_lifetime_proxy`, `h5_proximity_le2`
- **Formula**
  - Port `scoring_contracts.md` §2 or call
    `predict_hong_score` / `predict_hong_tier`
- **Acceptance checks**
  - Test vector: `total_tx_count=150`, `avg_hold_time_prop=10000`,
    `in_degree_usdt=3` -> `p≈0.556`, `tier=high` (tolerance `1e-12`)
  - `snapshot_id` matches; missing/ineligible -> indicator 0 / `"N/A"`
  - `s3_pass` stays NULL; `s1_pass` and 4-hop `s5_score` are not used
- **Open ownership**
  - Who provides the H1 feature table and who runs the H5 BFS; `risk_score` is
    resolved as the combined Phase-1 score in §6.3. Hok ML remains a separate
    Phase-2 track.

---

### 6.3 Scoring a Wallet Row from `combined_score_config.json` (Phase-1 all-rule score)

Use this section for the web app's single **combined Phase-1 `risk_score`**:
H1 + H3 + H2 + H4 + H6 rule indicators, with H5 separate. Hok's Phase-2 ML model
is not included. Full contract and validation:
[`docs/dev/scoring_contracts.md`](scoring_contracts.md).

- Artifact: `outputs/statistical_learning/combined/{capped,full}/<ts>_<user>_combined_score_config.json`
  (latest full: `2026-12-16_12-46-14_kimhong_combined_score_config.json`).
  Always read thresholds/weights/intercept/Platt/tiers from the artifact; do not
  hardcode the test vector values.
- Score:
  `R(w) = β0 + Σ_b a_b·B_b + w1·S_h1 + Σ_b w3,b·S_h3,b + w2b·S_h2_burst + w2lt·S_h2_short_lifetime + w4·S_h4_gas_overlap + w6·S_h6_band_cv`;
  `risk_score = p(w) = Platt(R(w)) ∈ [0,1]`; `risk_tier` from cross-fitted
  low/medium/high operating points. H4 is the `J(w) > 0` hurdle; H3 is the
  lifetime topology proxy, **not S3**.
- H5 is **separate**: `h5_proximity_le2 = (graph_distance_hops <= 2)`; missing
  graph distance is unknown (`Null`), never `0`, and H5 is never in `R(w)`.
- **Inputs:** `total_tx_count` (derive band), `avg_hold_time_prop`
  (`wallet_features.avg_hold_time_prop` after L3 promotion; `export_webapp.py`
  auto-detects this column and ignores the legacy H1 artifact when present;
  only the older frozen snapshot needs `--h1-hold-time` fallback),
  `in_degree_usdt`, `burst_ratio_usdt`, `log1p_tx_lifetime_days`,
  `jaccard_index`, `log1p_cv_delta_t_all`, and optional `graph_distance_hops`
  for H5 only.
- **Score/tier helper:**
  ```python
  from src.scripts.statistical_learning.combined.main import (
      predict_combined_score, predict_combined_tier, predict_h5_proximity,
  )
  p = predict_combined_score(wallet_row, combined_cfg)
  risk_tier = predict_combined_tier(p, combined_cfg)
  h5_le2 = predict_h5_proximity(wallet_row, combined_cfg)
  ```
- **Batch export before `wallet_serving` swap:**
  ```bash
  # New snapshot: avg_hold_time_prop is already in wallet_features (no H1 artifact needed)
  python -m src.scripts.etl.load.export_webapp \
    --snapshot-dir outputs/etl/load/<new_transformed_snapshot> \
    --combined-config outputs/statistical_learning/combined/full/2026-12-16_12-46-14_kimhong_combined_score_config.json \
    --h5-distance /path/to/h5_distance.parquet   # optional; otherwise H5 flag is NULL

  # Legacy frozen snapshot only: pass --h1-hold-time <h1_hold_time.parquet> as fallback.
  ```
  The exporter joins/reads H1, computes `risk_score`, `risk_tier`, component
  flags, and writes `wallet_serving` + SQL/manifest/README. Do not run batch
  H1/H5 jobs or window scans per API request.
- **Fields to add:** `avg_hold_time_prop`, `risk_score`, `risk_tier`,
  `combined_h2_burst_pass`, `combined_h2_short_lifetime_pass`,
  `combined_h4_gas_overlap_pass`, `combined_h6_band_cv_pass`,
  `hong_h1_long_hold_pass`, `hong_h3_lifetime_proxy`, `graph_distance_hops`,
  `h5_proximity_le2`. Standalone `hong_score`/`hong_tier` are optional separate
  explainability fields and are not produced by the combined export.
- **Acceptance test vector (latest full config):**
  `total_tx_count=150`, `avg_hold_time_prop=10000`, `in_degree_usdt=3`,
  `burst_ratio_usdt=0.8`, `log1p_tx_lifetime_days=1.0`,
  `jaccard_index=0.2`, `log1p_cv_delta_t_all=0.5`,
  `graph_distance_hops=2` → `risk_score ≈ 0.8348`, `risk_tier="high"`,
  `h5_proximity_le2=True`. Empty/all-missing vector →
  `risk_score ≈ 0.0006267`, `risk_tier="none"`, `h5_proximity_le2=None`.
  Assert `snapshot_id` matches `wallet_serving.snapshot_id`.
- **Do not:** call the literal S1/S3/S5 draft flags the combined score; present
  the H3 lifetime proxy as S3; fill `s3_pass` from H3; or include Hok ML in this
  Phase-1 score.

---

## 7. UI/API Recommendation: Score Explanations & Edge-Case Messaging

Do not return only a bare `risk_score` or `wallet_class`. Deliver structured explanations at both the **individual rule level** and the **overall wallet level**:

1. **Per-Rule (`S1`–`S6`) Individual Explanations:**
   - For each rule, return its status (`pass` / `fail` / `ineligible (NULL)`), its individual score/flag (`s1_pass`–`s6_pass`, `s5_score`), the underlying metric value (e.g., `min_passthrough_sec_usdt`, `burst_ratio_usdt`, `jaccard_index`, `min_hop_level`, `cv_delta_t_all`), and a short human-readable explanation of what triggered or why it was ineligible.
2. **Overall Score & Summary Explanation:**
   - Pair the overall `risk_score` and predicted class with a concise summary listing the main contributing rules (e.g., *"High risk: triggered S1 passthrough and S5 1-hop proximity to a known illicit seed"*).
3. **Edge-Case Messaging (Unknown / Low-Activity Wallets):**
   - **Wallet not in `wallet_serving` (with live tx history):** Clearly state that graph/hop history is unavailable (`s5_score = 0` / no hop match) and that the score is based on behavioral features only.
   - **Wallet not found / `0–1` tx dust:** Do **not** fill missing features with `0` to compute a score; return `"Insufficient data / Ineligible (0–1 tx)"` or `"Wallet not found"`.

---

## 8. H1 Average Holding Time Sidecar (`transformed_avg_holding_time/`)

For the existing frozen snapshot (`phase1_transformed_transform_20261127T224625Z`), `wallet_features.parquet` only ships `min_passthrough_sec_usdt` (the MIN proxy), not `avg_hold_time_prop`. To support `--h1-hold-time` in `export_webapp.py` (or direct `LEFT JOIN` on `wallet_address`) without rerunning PostgreSQL ETL, a standalone sidecar Parquet is exported from that exact snapshot:

- **Folder:** `outputs/etl/load/transformed_avg_holding_time/`
  - `s1_hold_time_wallet.parquet` — `300,671` eligible rows (`usdt_in_volume > 0 AND usdt_out_volume > 0`), keyed by `wallet_address`
  - `manifest.json` — `snapshot_id` (`phase1_transformed_transform_20261127T224625Z`), `row_count`, `columns`, and `sha256`
- **Key columns:** `wallet_address`, `wallet_class`, `avg_hold_time_prop` (primary H1 metric, seconds), `median_hold_time_prop`, `min_hold_time_prop`, `avg_hold_time_fifo`, `median_hold_time_fifo`, `min_hold_time_fifo`, `matched_vol`, `excess_out_vol`.
- **Joining & NULL semantics:** `LEFT JOIN` on `wallet_address` (same `snapshot_id`, no ETL rerun needed). Wallets absent from `s1_hold_time_wallet.parquet` (or with `NULL` `avg_hold_time_prop`) are ineligible for H1 (`S_h1 = 0` in scoring; render `"N/A (insufficient transactions)"` in UI, never `0.0` seconds).
