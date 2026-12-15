# TRON AML Data Analysis Pipeline — Technical Report
<!-- Last updated: 2026-12-15 | Edit count: 2 -->

> **Snapshot baseline:** `phase1_transformed_transform_20261127T224625Z` (`9,876,867` wallets: `17,046` `illicit`, `3,959,525` `suspicious`, `5,180,495` `licit`, `719,801` `unlabeled`).  
> **Matched cohort baseline (`after_resampling/shared/`):** `91,667` wallets (`17,046` `illicit` 100% census, `17,046` 2D-CEM `licit` controls, `57,575` `suspicious` across `500 / 15,598` whole seeds with `max_cluster_size = 10,000`).  
> **Canonical terminology:** See [GLOSSARY.md](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/docs/context/GLOSSARY.md). Research questions are `H1`–`H6`; AML rules are `S1`–`S6`; null/alternative hypotheses are `H0`/`Ha` (never `H1`).

---

## 1. Executive Summary & Architectural Principle

This pipeline transforms raw, multi-schema TRON blockchain transaction dumps into statistically defensible causal/associational evidence for AML rules (`H2`, `H4`, `H6` active in Phase 1; `H1`–`H6` features materialized in ETL) and leak-free predictive risk scorers (`rule_based` and `ml`).

Every stage boundary exists to enforce one invariant: **the upstream layer computes only what is valid across all downstream consumers without assuming a sampling frame, training fold, or statistical model.**

- **PostgreSQL computes; pandas displays.** Full-frame joins, deduplication, cohort priority, and feature aggregation run in SQL (`L1`–`L3`). Analytical consumers scan frozen ZSTD-compressed Parquet snapshots via DuckDB.
- **Stateless vs. stateful split.** Monotonic, row-local transforms (`log1p`) run once in `L3` SQL. Stateful transforms (Winsorization, median imputation, z-score scaling, Platt calibration) live exclusively inside `FoldPreprocessor` fit on training folds only.
- **Zero silent drops.** Anomalous transactions remain in `L1` with explicit flags; hop-only wallets remain in `L2`; undefined feature denominators produce `NULL` paired with explicit `elig_h*` booleans so every downstream test reports an exact n-flow.
- **Single test path across sampling regimes.** The `Sampler` contract decouples *how wallets are drawn* (`capped`, `full`, `matched`) from *how Steps 4–8 run*.

---

## 2. End-to-End Pipeline Architecture & Decision Trees

### 2.1 Overall Data Flow & Consumer Boundaries

```mermaid
flowchart TD
    L0["L0 Mirror (PostgreSQL, read-only)<br/>illicit.* and licit.*"] --> L1["L1 Clean (SQL)<br/>clean_transactions, clean_tx_conflicts, clean_wallet_hops"]
    L0 --> L2["L2 Cohort (SQL)<br/>cohort_wallet (1 row per wallet)"]
    L1 --> L3["L3 Features (SQL)<br/>wallet_features (H1-H6 + elig_h* + log1p)"]
    L2 --> L3
    L3 --> EXP["ETL Load (Parquet + manifest.json)<br/>phaseN_transformed_schema_UTC"]
    L1 --> EXP

    EXP --> EDA["EDA (Lecture 02)<br/>DuckDB full-frame + bounded plots"]
    EXP --> HT_PRE["Hypothesis Testing: before_resampling<br/>--sampler capped or --sampler full"]
    EXP --> RESAMP["Resampling (DuckDB)<br/>2D CEM + whole-seed cluster draw"]
    RESAMP --> MC["matched_cohort.parquet<br/>sampling_manifest.json + nflow.csv"]
    MC --> HT_POST["Hypothesis Testing: after_resampling<br/>--sampler matched (ATT estimand)"]
    EXP --> STL["Statistical Learning<br/>RuleBasedScorer + GLM + GBDT"]
    MC --> STL
    STL --> SERVE["Serving Artifacts<br/>rule_config.json + ml_model.json"]
```

### 2.2 Master Pipeline Decision Tree

Why each branch exists and what happens if its precondition fails:

```mermaid
flowchart TD
    Q1{"Raw tx_hash in<br/>both schemas?"}
    Q1 -- "Yes" --> A1["Log diff in clean_tx_conflicts;<br/>ROW_NUMBER() keeps valid row,<br/>tie-break illicit (rank 1) < licit (rank 2)"]
    Q1 -- "No" --> A2["Flag amount_flag & timestamp_flag;<br/>never delete rows"]
    A1 --> Q2{"timestamp ok AND<br/>amount_flag not in<br/>null/neg/sentinel/above_supply/zero?"}
    A2 --> Q2
    Q2 -- "Yes" --> A3["is_valid_for_features = TRUE<br/>(feeds L3 feature SQL)"]
    Q2 -- "No" --> A4["Excluded from feature math;<br/>zero-amount kept in zero_tx_count"]

    A3 --> Q3{"Wallet cohort priority<br/>(L2 cohort_wallet)"}
    Q3 -- "blacklist label=1<br/>OR hop_level=0" --> C1["illicit<br/>(min_hop_level = NULL)"]
    Q3 -- "else min(hop) in 1..5" --> C2["suspicious<br/>(min_hop_level nested in 1..5)"]
    Q3 -- "else in licit.accounts" --> C3["licit<br/>(min_hop_level = NULL)"]
    Q3 -- "else" --> C4["unlabeled<br/>(never pooled into licit)"]

    C1 & C2 & C3 --> Q4{"Analysis task?"}
    Q4 -- "Causal/rule contrast<br/>(confounding check)" --> M1["Build 2D CEM + whole-seed<br/>matched_cohort.parquet"]
    Q4 -- "Descriptive baseline<br/>or population rate" --> M2["Full-frame DuckDB SQL<br/>or capped/full sampler"]
    Q4 -- "Prediction<br/>(illicit vs licit)" --> M3["StratifiedGroupKFold on<br/>COALESCE(primary_seed, wallet)"]
```

---

## 3. Stage-by-Stage Technical & Mathematical Specification

### 3.1 Stage 1 — ETL Extract & L0 Mirror

- **Single writer rule:** `src/scripts/etl/extract/main.py` is the only writer to the local L0 mirror (`illicit.*`, `licit.*`). All downstream scripts treat L0 as strictly read-only and unindexed.
- **Rationale:** Bulk ingestion avoids index maintenance overhead, and keeping L0 unmutated guarantees every transform run is reproducible from the same raw baseline.

---

### 3.2 Stage 2 — ETL Transform (`L1` → `L2` → `L3`)

#### 3.2.1 Layer 1: Transaction Cleaning & Deduplication
Source: [01_clean_transactions.sql](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/etl/transform/clean/01_clean_transactions.sql#L1-L170), [rules.py](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/etl/transform/clean/rules.py#L1-L100), [02_clean_wallet_hops.sql](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/etl/transform/clean/02_clean_wallet_hops.sql#L1-L36).

1. **Cross-schema conflict audit (`clean_tx_conflicts`).** Inner-joins `illicit.transactions` and `licit.transactions` on `tx_hash` using NULL-safe `IS DISTINCT FROM` across `token_symbol`, `amount`, `block_timestamp`, `from_address`, and `to_address` (`lines 25-52`).
2. **Strict amount flag precedence (`rules.py`, lines 58-85; SQL lines 104-120):**
   $$\text{amount\_flag}(a, \tau) = \begin{cases}
   \text{null} & a \text{ is NULL or NaN} \\
   \text{negative} & a < 0 \\
   \text{sentinel} & a \ge 10^{70} \text{ or exact prefix} \in \{2^{256}/10^6, 2^{255}/10^6 \text{ variants}\} \\
   \text{above\_supply} & (\tau=\text{USDT} \land a > 94{,}248{,}192{,}941.363764) \lor (\tau=\text{TRX} \land a > 10^{11}) \\
   \text{zero} & a = 0 \\
   \text{dust} & 0 < a < 0.01 \\
   \text{large\_review} & a > 10^{6} \\
   \text{ok} & \text{otherwise}
   \end{cases}$$
   Artifacts also get explicit boolean flags: `is_1sun_dust` ($\tau=\text{TRX} \land |a - 10^{-6}| < 10^{-12}$) and `is_trx_4444_artifact` ($\tau=\text{TRX} \land |a - 4444.444444| < 10^{-5}$).
3. **Timestamp flag (`rules.py`, lines 88-100; SQL lines 121-126):** `null` if missing; `pre_mainnet` if $t < \text{2018-06-25T00:00Z}$; `future` if $t > \text{2026-11-27T00:00Z}$; else `ok`.
4. **Deterministic deduplication (`SQL lines 135-141`):**
   ```sql
   ROW_NUMBER() OVER (
       PARTITION BY f.tx_hash
       ORDER BY
           CASE WHEN f.amount_flag IN ('null','negative','sentinel','above_supply') THEN 1 ELSE 0 END ASC,
           CASE WHEN f.timestamp_flag <> 'ok' THEN 1 ELSE 0 END ASC,
           f.src_rank ASC  -- illicit = 1, licit = 2
   ) AS rn
   ```
   A valid row in either schema always beats an invalid row in the other; ties deterministically prefer `illicit`.
5. **Feature-validity predicate (`SQL lines 163-166`):**
   $$\text{is\_valid\_for\_features} \iff (\text{timestamp\_flag} = \text{ok}) \land (\text{amount\_flag} \notin \{\text{null}, \text{negative}, \text{sentinel}, \text{above\_supply}, \text{zero}\})$$
6. **Hop audit (`02_clean_wallet_hops.sql`, lines 16-36):** Preserves 100% of `illicit.wallet_hops` and attaches `via_tx_status` (`null_hop0`, `missing_tx`, or `tx.amount_flag`) so graph sensitivity checks never silently drop missing edges.

#### 3.2.2 Layer 2: Cohort Priority & Strict Nesting
Source: [01_cohort_wallet.sql](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/etl/transform/cohort/01_cohort_wallet.sql#L1-L175), [rules.py](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/etl/transform/cohort/rules.py#L1-L58).

Let $U = A_{\text{illicit}} \cup A_{\text{licit}} \cup B_{\text{label}=1} \cup H_{0} \cup H_{1..5}$ be the reconciled wallet universe. Each wallet $w \in U$ is assigned to exactly one cohort under a total priority order:
$$\text{wallet\_class}(w) = \begin{cases}
\text{illicit} & w \in B_{\text{label}=1} \cup H_0 \\
\text{suspicious} & w \notin (B_{\text{label}=1} \cup H_0) \land w \in H_{1..5} \\
\text{licit} & w \notin (B_{\text{label}=1} \cup H_0 \cup H_{1..5}) \land w \in A_{\text{licit}} \\
\text{unlabeled} & \text{otherwise}
\end{cases}$$

**Key invariants:**
- **Mutually exclusive, collectively exhaustive:** $\sum_{c \in \{\text{illicit},\text{suspicious},\text{licit},\text{unlabeled}\}} |C_c| = |U|$ (`assert_cohort_partition`, `rules.py` lines 47-58).
- **Blacklist wins at every hop (0–5):** Prevents confirmed illicit wallets discovered during 1–5 hop expansion from diluting the `suspicious` arm.
- **Strict nesting of hop depth:** `min_hop_level` is populated *only* when $\text{wallet\_class} = \text{suspicious}$, and is `NULL` everywhere else (`SQL lines 131-134`). This forbids invalid crossed `class × hop` ANOVA models.
- **Zero fan-out:** `wallet_hops` is aggregated to wallet grain *before* joining (`hop_agg`, `primary_seed`). Tie-breaking for `primary_seed_address` is deterministic: `(hop_level ASC, discovered_at ASC NULLS LAST, seed_address ASC)` (`SQL lines 76-79`).
- **Contamination flags:** `is_contaminated_licit_seed` and `from_contaminated_licit_seed` use `EXISTS` (never `NOT IN`) to flag licit-DB seeds that collide with the blacklist.

#### 3.2.3 Layer 3: Wallet-Grain Feature Engineering (`H1`–`H6`)
Sources: [01_feat_scalar.sql](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/etl/transform/features/01_feat_scalar.sql), [02_feat_degrees_and_h4.sql](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/etl/transform/features/02_feat_degrees_and_h4.sql), [03_feat_usdt_temporal.sql](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/etl/transform/features/03_feat_usdt_temporal.sql), [04_feat_h6_cv.sql](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/etl/transform/features/04_feat_h6_cv.sql), [05_wallet_features.sql](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/etl/transform/features/05_wallet_features.sql).

Note on leakage: **`fee_trx` is intentionally excluded** because it is 100% zero in `licit`, making it pure schema-origin leakage (`01_feat_scalar.sql`, line 10). Zero-amount valid-timestamp events are isolated in `zero_tx_count` and excluded from `is_valid_for_features` feature math.

| Hypothesis / Group | Feature | Formula & Eligibility Gate | Rule Indicator (`S_n`) |
| --- | --- | --- | --- |
| **Shared** | `total_tx_count`, `usdt_volume`, `trx_volume` | Valid-event counts & sums (plus `*_excl_4444`, `*_nodust` sensitivities) | — |
| **H1** (Pass-through) | `in_out_vol_ratio_usdt` | $V_{\text{out}}^{\text{USDT}} / V_{\text{in}}^{\text{USDT}}$ if both $>0$ | — |
| **H1** | `min_passthrough_sec_usdt` | $\min_{e \in \text{OUT},\, t_{\text{prev\_in}} \neq \emptyset} (t_e - t_{\text{prev\_in}})$ (sec) | `h1_pass_15m`: $\le 900\text{ s}$ |
| **H2** (Burstiness) | `tx_lifetime_days` | $\frac{t_{\max} - t_{\min}}{86400}$ if `total_tx_count` $\ge 2$ | `h2_pass_ge5`: lifetime $\le 7\text{ d} \land$ burst $\ge 0.75$ |
| **H2** | `burst_ratio_usdt` | $\frac{\max_e \sum_{t_{e'} \in [t_e - 1\text{h}, t_e]} a_{e'}}{\sum_e a_e}$ (USDT; `>=5` events for primary, `>=1` for `_any`) | `h2_pass_any_usdt`: `COALESCE(lifetime,0)` $\le 7 \land$ burst$_{\text{any}} \ge 0.75$ |
| **H3** (Degree/CV) | `fan_out_in_ratio_usdt` | $\frac{d_{\text{out}}^{\text{USDT}} + 1}{d_{\text{in}}^{\text{USDT}} + 1}$ if $d_{\text{in}} + d_{\text{out}} > 0$ | — |
| **H3** | `amount_cv_usdt` | $s(a) / \bar{a}$ for USDT if $n_{\text{USDT}} \ge 5$ | — |
| **H4** (Gas overlap) | `jaccard_index` | $\frac{\|F_{\text{TRX}} \cap R_{\text{USDT}}\|}{\|F_{\text{TRX}}\| + \|R_{\text{USDT}}\| - \|F_{\text{TRX}} \cap R_{\text{USDT}}\|}$ (no self-loops; requires $\|F_{\text{TRX}}\|>0 \land \|R_{\text{USDT}}\|>0$) | `h4_pass`: $\ge 0.50$ |
| **H6** (Regularity) | `cv_delta_t_all`, `cv_delta_t_out` | $s(\Delta t) / \overline{\Delta t}$ where $\Delta t_i = t_i - t_{i-1}$ sorted by `(block_timestamp, tx_hash)`, requiring $n \ge 5$ | `h6_pass_*`: $< 0.15$ |
| **Stateless** | `log1p_*` | $\ln(1 + x)$ for non-null $x$ (`tx_lifetime_days`, `cv_delta_t_*`, `usdt_volume`, `trx_volume`, `total_tx_count`, `min_passthrough_sec_usdt`) | — |

**Why single-pass edge deduplication (`02_feat_degrees_and_h4.sql`)?** Materializing `_stg_distinct_edges` once with `(has_usdt, has_trx, has_trx_nodust)` booleans prevents PostgreSQL from holding multiple concurrent 50M-row `COUNT(DISTINCT)` hash tables inside an 8 GB memory budget.

**Why `ROWS` vs. `RANGE` in `03_feat_usdt_temporal.sql`?**
- `prev_in_ts` uses `ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING` with deterministic tie-breaking (`IN` before `OUT`, then `tx_hash`) so simultaneous transfers yield a zero-second lag rather than peeking into the future.
- `win_1h_vol` uses `RANGE BETWEEN INTERVAL '1 hour' PRECEDING AND CURRENT ROW` because burstiness is a physical calendar-time window, not a fixed row count.

---

### 3.3 Stage 3 — ETL Load & Frozen Parquet Snapshot Contract

- Default snapshot identifier: `phase<N>_<stage>_<schema>_<UTC>` where `N` comes from `[tool.capstone].phase` in [pyproject.toml](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/pyproject.toml#L45-L46) (currently `1`).
- Parquet (ZSTD) is the analytical handoff format; DuckDB scans it sequentially without B-tree indexes. PostgreSQL `wallet_serving` creates `address PRIMARY KEY` *after* bulk load solely for concurrent web-app point lookups.
- Every downstream consumer validates `snapshot_id` consistency (`ensure_same_snapshot` in [sampling.py](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/hypothesis_testing/shared/sampling.py#L77-L84)) so full-frame denominators and sample statistics can never mix snapshots.

---

### 3.4 Stage 4 — Exploratory Data Analysis (Lecture 02 Structure)

Source: [eda/bivariate/metrics.py](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/eda/bivariate/metrics.py#L32-L120).

EDA computes full-frame summaries in DuckDB (never sampling for reported counts) and defines two reusable proportion/association primitives used later by hypothesis testing:

- **Wilson score 95% confidence interval** (`wilson_ci`, lines 32-41) for binomial proportion $\hat{p} = k / n$ with $z = 1.959964$:
  $$\text{CI}_{\text{Wilson}} = \frac{\hat{p} + \frac{z^2}{2n} \pm z\sqrt{\frac{\hat{p}(1-\hat{p})}{n} + \frac{z^2}{4n^2}}}{1 + \frac{z^2}{n}}$$
  Preferred over the Wald interval ($\hat{p} \pm z\sqrt{\hat{p}(1-\hat{p})/n}$) because rule pass rates are often near $0$ or $1$, where Wald collapses or escapes $[0,1]$.
- **Pearson $\chi^2$ and Cramér's $V$** (`chi2_cramers_v`, lines 44-80) for an $r \times c$ contingency table of total count $N$:
  $$V = \sqrt{\frac{\chi^2}{N \cdot \min(r-1,\, c-1)}}$$
  Explicitly flags `has_sparse_cells` when any expected cell count is $< 5$.

---

### 3.5 Stage 5 — Hypothesis Testing (`H2`, `H4`, `H6`) — Steps 4–8 Engine

Sources: [assumptions.py](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/hypothesis_testing/shared/assumptions.py), [omnibus.py](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/hypothesis_testing/shared/omnibus.py), [posthoc.py](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/hypothesis_testing/shared/posthoc.py), [effects.py](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/hypothesis_testing/shared/effects.py), [proportions.py](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/hypothesis_testing/shared/proportions.py), [sampling.py](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/hypothesis_testing/shared/sampling.py).

#### Decision Tree for Selecting Statistical Tests

```mermaid
flowchart TD
    S0["Input: SampleRequest + Sampler<br/>(capped / full / matched)"] --> S1["Step 4: Assumption Diagnostics"]
    S1 --> D1{"Seed-cluster dependence<br/>(suspicious arm)"}
    D1 --> D1A["Compute one-way ICC & DEFF;<br/>i.i.d. is ALWAYS False for suspicious"]
    D1A --> D2{"Normality (Shapiro-Wilk, AD)<br/>& Equal Variance (Brown-Forsythe)"}

    D2 -- "Skewed / heavy-tailed<br/>or var ratio >> 1" --> T_CONT["Step 5 Continuous Omnibus:<br/>1. Primary: Welch one-way ANOVA<br/>2. Sensitivity: Kruskal-Wallis<br/>3. Ref only: Classic ANOVA<br/>4. illicit vs suspicious: Seed-cluster bootstrap"]
    T_CONT --> P_CONT["Step 6 Post-hoc + Multiplicity:<br/>Games-Howell (unequal var) +<br/>Dunn (tie-corrected ranks) +<br/>Holm-Bonferroni step-down"]
    P_CONT --> E_CONT["Step 7 Effect Sizes:<br/>eta^2, omega^2, Cliff's delta (boot CI),<br/>Welch Cohen's d"]

    S0 --> T_BIN["Binary Rule Pass Rate (Sn):<br/>illicit vs licit (independent arms)"]
    T_BIN --> E_BIN["Wilson 95% CI, Newcombe RD CI,<br/>pooled 2-prop z-test, Fisher's exact,<br/>relative risk & odds ratio"]

    E_CONT & E_BIN --> V["Step 8 Verdict:<br/>support / contradict / underpowered"]
```

#### Exact Formulas

1. **One-way random-effects ICC & Design Effect** (`assumptions.py`, lines 105-113) across $k$ seed clusters totaling $n$ eligible `suspicious` wallets with cluster sizes $n_j$:
   $$n_0 = \frac{n - \frac{\sum_j n_j^2}{n}}{k - 1}, \qquad \text{ICC} = \max\!\left(0,\; \frac{\text{MS}_B - \text{MS}_W}{\text{MS}_B + (\max(n_0,1) - 1)\,\text{MS}_W}\right)$$
   $$\text{DEFF} \approx 1 + (\bar{n}_{\text{cluster}} - 1)\cdot \text{ICC}$$
   *Why it matters:* Non-parametric rank tests relax normality and homoscedasticity, **not dependence**. Whenever `ICC > 0`, treating `suspicious` wallets as i.i.d. severely understates standard errors.

2. **Brown-Forsythe / Levene test** (`assumptions.py`, lines 201-202): Levene's $F$-test centered on the **median** (`center="median"`), robust to heavy-tailed distributions.

3. **Welch's one-way ANOVA** (`omnibus.py`, lines 24-54) for $k$ groups with weights $w_i = n_i / s_i^2$, $W = \sum_i w_i$, and weighted grand mean $\bar{x}_w = \frac{1}{W}\sum_i w_i \bar{x}_i$:
   $$\Lambda = \sum_{i=1}^k \frac{(1 - w_i / W)^2}{n_i - 1}, \qquad F_W = \frac{\frac{1}{k-1}\sum_{i=1}^k w_i(\bar{x}_i - \bar{x}_w)^2}{1 + \frac{2(k-2)}{k^2 - 1}\Lambda}$$
   $$df_1 = k - 1, \qquad df_2 = \frac{k^2 - 1}{3\Lambda}$$

4. **Seed-cluster bootstrap** (`omnibus.py`, lines 94-157): Pre-aggregates per-seed `(count, sum)` so each of $B = 1{,}000$ draws is $O(n_{\text{clusters}})$ instead of $O(n_{\text{wallets}})$. Each replicate resamples `reference` wallets with replacement and `clustered` **whole seeds** with replacement:
   $$\Delta^*_b = \bar{x}^*_{\text{ref}} - \frac{\sum_{j \in S^*_b} \text{sum}_j}{\sum_{j \in S^*_b} \text{count}_j}, \qquad p_{\text{boot}} = \frac{\#\{|\Delta^*_b - \bar{\Delta}^*| \ge |\Delta_{\text{obs}}|\} + 1}{B + 1}$$

5. **Games-Howell pairwise post-hoc** (`posthoc.py`, lines 33-88):
   $$\text{SE}_{ij} = \sqrt{\frac{s_i^2}{n_i} + \frac{s_j^2}{n_j}}, \qquad q_{ij} = \frac{\sqrt{2}\,|\bar{x}_i - \bar{x}_j|}{\text{SE}_{ij}}, \qquad df_{ij} = \frac{\text{SE}_{ij}^4}{\frac{(s_i^2/n_i)^2}{n_i - 1} + \frac{(s_j^2/n_j)^2}{n_j - 1}}$$
   Evaluated against the Studentized range distribution $Q_{k,\, df_{ij}}$ with CI half-width $(q_{\text{crit}} / \sqrt{2})\,\text{SE}_{ij}$.

6. **Dunn's tie-corrected rank-sum post-hoc** (`posthoc.py`, lines 91-142): With total $N$, tie group sizes $t_r$, and $T = \sum_r (t_r^3 - t_r)$:
   $$V_0 = \frac{N(N+1)}{12} - \frac{T}{12(N-1)}, \qquad z_{ij} = \frac{\bar{R}_i - \bar{R}_j}{\sqrt{V_0 \left(\frac{1}{n_i} + \frac{1}{n_j}\right)}}$$

7. **Holm-Bonferroni step-down adjustment** (`posthoc.py`, lines 13-30): Sorting $p_{(1)} \le \dots \le p_{(k)}$,
   $$\tilde{p}_{(r)} = \max_{j \le r}\;\min\!\left(1,\; (k - j + 1)\,p_{(j)}\right)$$

8. **Effect sizes** (`effects.py`, lines 37-130):
   - $\eta^2 = \text{SS}_B / \text{SS}_T$ and bias-corrected $\omega^2 = \max\!\left(0,\; \frac{\text{SS}_B - (k-1)\,\text{MS}_W}{\text{SS}_T + \text{MS}_W}\right)$ (cutoffs: $<0.01$ negligible, $<0.06$ small, $<0.14$ medium, $\ge 0.14$ large).
   - **Cliff's $\delta$** computed in $O(n \log n)$ via Mann-Whitney $U$:
     $$\delta = \frac{2U}{n_a n_b} - 1 \in [-1, 1]$$
     (cutoffs: $<0.147$ negligible, $<0.33$ small, $<0.474$ medium, $\ge 0.474$ large).
   - **Welch Cohen's $d$:** $d = \frac{\bar{x} - \bar{y}}{\sqrt{(s_x^2 + s_y^2)/2}}$.

9. **Binary rule pass-rate contrasts** (`proportions.py`, lines 24-80): Given passes $k_a/n_a = \hat{p}_a$ and $k_b/n_b = \hat{p}_b$ with Wilson intervals $[l_a, u_a]$ and $[l_b, u_b]$, the risk difference $\text{RD} = \hat{p}_a - \hat{p}_b$ uses the **Newcombe-Wilson hybrid 95% CI**:
   $$\left[\text{RD} - \sqrt{(\hat{p}_a - l_a)^2 + (u_b - \hat{p}_b)^2},\;\; \text{RD} + \sqrt{(u_a - \hat{p}_a)^2 + (\hat{p}_b - l_b)^2}\right]$$
   Paired with a pooled two-proportion $z$-test and **Fisher's exact test** (safe for near-zero cell counts).

---

### 3.6 Stage 6 — Tripartite Resampling (`after_resampling`)

Sources: [strata.py](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/hypothesis_testing/resampling/strata.py), [design.py](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/hypothesis_testing/resampling/design.py), [draw.py](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/hypothesis_testing/resampling/draw.py), [balance.py](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/hypothesis_testing/resampling/balance.py).

**Why resampling exists:** In the raw population (`before_resampling`), `illicit` and `licit` have drastically different transaction-volume and token-mix distributions. Comparing them directly suffers from **Simpson's Paradox** (for example, continuous `H2` lifetime flips from $\delta = +0.466$ before matching to $\delta = -0.239$ after 2D CEM matching per [current_progress_and_gaps.md](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/docs/context/current_progress_and_gaps.md#L16)).

#### 2D Coarsened Exact Matching (CEM) & Whole-Seed Cluster Design

Ten mutually exclusive strata are formed from the Cartesian product:
$$\text{stratum} \in \{\text{tx\_0\_1}, \text{tx\_2\_4}, \text{tx\_5\_19}, \text{tx\_20\_99}, \text{tx\_100\_plus}\} \times \{\text{has\_usdt} \in \{\text{false}, \text{true}\}\}$$

For each stratum $h$ with matching ratio $k$ (`default = 1.0`):
- **`illicit` (100% rare-case census):** $n_{\text{il},h} = N_{\text{il},h}$, weight $w_{\text{il},h} = 1.0$.
- **`licit` (2D CEM control):** $n_{\text{li},h} = \min(\text{round}(k \cdot n_{\text{il},h}),\, N_{\text{li},h})$, post-stratification weight $w_{\text{li},h} = N_{\text{li},h} / n_{\text{li},h}$.
- **`suspicious` (whole-seed cluster draw):** Excludes `NULL` seeds and mega-clusters (`cluster_size > max_cluster_size`, default `10,000`) *before* ranking so all $m$ slots are filled. Keeps 100% of wallets inside each drawn seed, verified by a post-draw SQL assertion (`partial_seeds == 0`, `draw.py` lines 282-309). Horvitz-Thompson cluster weight:
  $$w_{\text{susp}} = \frac{N_{\text{seeds, eligible}}}{m_{\text{drawn}}}$$
- **Portable deterministic ordering:** `ORDER BY md5(entity_id || ':' || seed) ASC, entity_id ASC` (`draw.py`, lines 212, 253) ensures bit-identical draws across DuckDB versions and hardware.
- **Unlabeled holdout:** Excluded from the 3-arm matched design (`n_out = 0`) and never pooled into `licit`.

#### Balance Diagnostics & Estimand

Balance is evaluated on `log1p_total_tx_count`, `log1p_usdt_tx_count`, and `era_days_since_epoch` (`balance.py`, lines 31-50) using the **ATT standardized mean difference**:
$$\text{SMD}_{\text{ATT}} = \frac{\bar{x}_{\text{treated}} - \bar{x}_{\text{control}}}{s_{\text{treated}}}, \qquad \text{VR} = \frac{s_{\text{treated}}^2}{s_{\text{control}}^2}$$
Love plots benchmark $|\text{SMD}_{\text{ATT}}|$ against $0.05$ (strict) and $0.10$ (acceptable). The unweighted matched contrast estimates the **ATT** ($\hat{\tau}_{\text{ATT}} = \bar{Y}_{\text{illicit}} - \bar{Y}_{\text{licit, matched}}$).

---

### 3.7 Stage 7 — Statistical Learning (`rule_based` & `ml`)

Sources: [preprocessing.py](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/statistical_learning/shared/preprocessing.py), [rule_based/model.py](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/statistical_learning/rule_based/model.py), [ml/model.py](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/statistical_learning/ml/model.py).

#### Decision Tree: Validation, Preprocessing, Model Tiers & Calibration

```mermaid
flowchart TD
    IN["wallet_features (illicit vs licit)"] --> SP["Split Strategy:<br/>1. Outer holdout (20% of groups)<br/>2. Inner 5-fold StratifiedGroupKFold<br/>   group = COALESCE(primary_seed, wallet)<br/>   strata = y x activity_band x has_usdt<br/>3. Forward-time temporal_era_split<br/>   (80/20 on first_tx_ts)"]
    SP --> FP["FoldPreprocessor (fit on TRAIN fold ONLY)<br/>weighted quantiles (0.5%, 99.5%) -> clip<br/>-> weighted median impute<br/>-> weighted z-score (28 features)"]
    FP --> T0["Phase 1: RuleBasedScorer<br/>4 binary rules (H2 burst, H2 lifetime>=5,<br/>H4 gas overlap, H6 band-flipped CV)"]
    FP --> T1["Phase 2 Tier-1: WeightedLogisticRegression<br/>unit-normalized BCE + L2 (L-BFGS-B)"]
    FP --> T2["Phase 2 Tier-2: WeightedGBDT<br/>histogram-binned 2nd-order trees (depth=3)"]
    T0 & T1 & T2 --> CAL["Out-of-fold Platt Scaling<br/>(or prior-odds shift for population base rate)"]
    CAL --> EVAL["Metrics: weighted PR-AUC (AP), ROC-AUC,<br/>Recall@1%FPR, Recall@5%FPR, Brier, 10-bin ECE,<br/>Suspicious hop monotonicity (Spearman rho)"]
```

#### 3.7.1 Train-Fold-Only Preprocessing (`FoldPreprocessor`)
28 predictors total: 14 continuous features, 5 eligibility flags (`elig_h1`, `elig_h2_ge5`, `elig_h4`, `elig_h6_all`, `elig_h6_out`), and 9 derived terms (`has_gas_overlap`, 3 `activity_band` one-hots relative to `tx_0_1`, and 5 band × lifetime / CV interactions).

For each continuous column on the training fold with non-negative weights $w_i$ ($\sum w_i > 0$):
1. Weighted empirical CDF midpoint: $F(v_{(i)}) = \frac{\sum_{m \le i} w_{(m)} - 0.5\,w_{(i)}}{\sum w_m}$.
2. Winsorize to $[q_{0.005}, q_{0.995}]$ computed from $F$.
3. Impute non-finite values with weighted median $q_{0.50}$ of the clipped values.
4. Standardize each block: $z_{ij} = \frac{x_{ij} - \mu_{w,j}}{\sigma_{w,j}}$, guarding $\sigma_{w,j} = 1.0$ when $\sigma_{w,j} \le 10^{-12}$.

*Why `StratifiedGroupKFold`?* Grouping by `COALESCE(primary_seed_address, wallet_address)` guarantees that wallets sharing a laundering seed never straddle train and validation folds. Multi-row seed groups are assigned greedily first; singletons water-fill remaining stratum deficits.

#### 3.7.2 Phase-1 `RuleBasedScorer` (Interpretable Baseline)
Strictly grounded in `H2`, `H4`, `H6`:
- `rule_h2_burst`: `burst_ratio_usdt >= 0.5`
- `rule_h2_short_lifetime_ge5`: `activity_band in {tx_5_19, tx_20_plus}` $\land$ `log1p_tx_lifetime_days <= 1.5`
- `rule_h4_gas_overlap`: `jaccard_index > 0.0`
- `rule_h6_band_cv_delta_t` (encodes the empirical **activity-band sign flip**; `NULL` never triggers):
  $$S_{\text{H6}}(w) = \mathbb{I}\!\left[\text{finite}(\tilde{c}) \land \big((\text{band} \in \{\text{tx\_2\_4},\text{tx\_5\_19}\} \land \tilde{c} \ge 1.0) \lor (\text{band} = \text{tx\_20\_plus} \land \tilde{c} \le 0.8)\big)\right]$$
Weights $w_i$ and intercept $b$ are calibrated via `WeightedLogisticRegression` (`l2_reg = 1e-3`) on the binary indicator matrix $S$.

#### 3.7.3 Phase-2 Tier-1: `WeightedLogisticRegression`
Let normalized weights be $\tilde{w}_i = w_i / \sum_j w_j$ and $\hat{p}_i = \sigma(\text{clip}(x_i^\top \beta + b,\,-30,\,30))$. L-BFGS-B minimizes:
$$\mathcal{L}(\beta, b) = -\sum_{i=1}^n \tilde{w}_i \left[y_i \ln(\hat{p}_i + \epsilon) + (1-y_i)\ln(1-\hat{p}_i + \epsilon)\right] + \frac{\lambda}{2} \|\beta\|_2^2$$
Normalizing $\tilde{w}_i$ to sum to $1$ keeps the L2 penalty $\lambda$ invariant to sample size and Horvitz-Thompson weight scale.

#### 3.7.4 Phase-2 Tier-2: `WeightedGBDT`
Active weights are normalized so mean active weight $= 1.0$ ($w_i \leftarrow w_i \cdot \frac{n_{\text{active}}}{\sum w_j}$). Initial log-odds: $f_0 = \ln(\sum w_i y_i / \sum w_i (1 - y_i))$. At boosting round $t$ with $p_i = \sigma(f_{t-1}(x_i))$:
- First- and second-order gradients: $g_i = w_i (p_i - y_i)$, $h_i = w_i \max(p_i(1-p_i),\, 10^{-6})$.
- For each candidate weighted-quantile histogram split into left $(G_L, H_L)$ and right $(G_R, H_R)$:
  $$\text{Gain} = \frac{G_L^2}{H_L + \lambda} + \frac{G_R^2}{H_R + \lambda} - \frac{(G_L + G_R)^2}{H_L + H_R + \lambda}$$
- Optimal leaf value: $v^* = -\frac{G}{H + \lambda}$.
- Additive update: $f_t(x) = f_{t-1}(x) + \eta \cdot T_t(x)$ (`learning_rate = 0.1`, `max_depth = 3`, `l2_reg = 1.0`).

#### 3.7.5 Calibration & Prior-Odds Correction
- **Prior-odds shift** (`calibrate_prior_odds`, `ml/model.py` lines 65-77): Corrects a model trained at prior $\pi_{\text{train}}$ for deployment at population prior $\pi_{\text{pop}}$:
  $$\text{logit}(p_{\text{cal}}) = \text{logit}(p) + \ln\!\left(\frac{\pi_{\text{pop}}}{1-\pi_{\text{pop}}}\right) - \ln\!\left(\frac{\pi_{\text{train}}}{1-\pi_{\text{train}}}\right)$$
- **Out-of-fold Platt scaling** (`out_of_fold_platt_calibrate`, lines 365-379): Fits a 1D weighted logistic regression $\text{logit}(p_{\text{cal}}) = a \cdot \text{logit}(p) + c$ on the remaining folds, avoiding optimistic in-sample calibration.

#### 3.7.6 Evaluation Metrics & Sanity Gate
Under `1:304` `illicit:licit` class imbalance, ROC-AUC alone is misleading. Primary metrics (`compute_pr_and_roc_auc`, lines 80-145) are:
- **Weighted PR-AUC (step-function Average Precision):** $\text{AP} = \sum_k (\text{TPR}_k - \text{TPR}_{k-1})\,\text{Prec}_k$ (thresholds aggregated at unique scores for tie invariance).
- **Weighted ROC-AUC** (trapezoidal rule), **Recall@1%FPR**, and **Recall@5%FPR**.
- **Weighted Brier Score:** $\frac{1}{\sum w_i}\sum w_i (s_i - y_i)^2$.
- **10-bin Expected Calibration Error (ECE):** $\sum_{m=1}^{10} \frac{W_m}{W} |\text{acc}_m - \text{conf}_m|$.
- **Suspicious hop monotonicity** (`check_suspicious_monotonicity`, lines 436-458): Tie-averaged Spearman $\rho$ between predicted risk score and `min_hop_level` ($1..5$), checking that mean risk decreases monotonically with distance from blacklisted seeds.

---

## 4. Logical Connection Matrix (Why Every Part Connects)

| Upstream → Downstream | What Flows Across | Why This Boundary Is Necessary | What Breaks If Removed |
| --- | --- | --- | --- |
| `L0` → `L1` | Read-only raw tx + hop rows | Flags anomalies identically across schemas with deterministic `ROW_NUMBER()` dedupe | Sentinel amounts (`~1.15e71`) blow up sums/means; duplicate `tx_hash` double-counts volume |
| `L1` → `L2` | Clean universe of addresses | Enforces `illicit > suspicious > licit > unlabeled` & strict `min_hop_level` nesting | Blacklisted hop 1–5 wallets leak into `suspicious`; `unlabeled` contaminates `licit` |
| `L1 + L2` → `L3` | Validated tx + cohort grain | Computes `H1`–`H6` wallet features once with explicit `elig_h*` flags and stateless `log1p` | Silent zero-dropping corrupts denominators; `fee_trx` leaks schema origin |
| `L3` → Parquet | Frozen `phaseN_*` snapshot | Immutable DuckDB scan target + `manifest.json` snapshot lock | Mixed counts across runs; unrepeatable stats |
| Parquet → `EDA` | Full-frame DuckDB queries | Lecture 02 diagnostics surface skew, heavy tails, zero-inflation, and dust artifacts | Running parametric ANOVA blindly on skewed/inflated responses |
| `EDA` → `HT (before)` | Hypothesis framing & CIs | Welch/KW/Games-Howell/Dunn/Cliff's $\delta$ + Wilson/Fisher pass-rate contrasts | Invalid $p$-values under heteroscedasticity or near-zero rule pass rates |
| `HT (before)` → `Resampling` | Confounding diagnosis | 2D CEM (`activity_band × has_usdt`) + whole-seed draw isolates ATT | Simpson's Paradox flips continuous effect signs (`H2` lifetime) |
| `Resampling` → `HT (after)` | `matched_cohort.parquet` | Same Steps 4–8 code path via `Sampler` yields apples-to-apples before/after table | Code drift between raw and matched statistical pipelines |
| `L3 + Resampling` → `STL` | Frozen features + seeds + weights | `FoldPreprocessor` fit on train fold + `StratifiedGroupKFold` by seed prevents leakage | Train/test seed leakage; sentinel outliers corrupt GLM weights |
| `STL` → Web Serving | `rule_config.json`, `ml_model.json` | Pure-Python single-wallet inference mirrors training transform & Platt calibration | Training–serving skew in production risk scoring |

---

## 5. Documentation Freshness Audit Note

During the Phase 1 read-only audit of the codebase, two minor documentation/alignment items were noted and subsequently resolved:

1. **Activity band granularity differs between Resampling and STL (now documented in `GLOSSARY.md`):**
   - [resampling/strata.py](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/hypothesis_testing/resampling/strata.py#L14-L20) uses **5 bands** (`tx_0_1`, `tx_2_4`, `tx_5_19`, `tx_20_99`, `tx_100_plus`).
   - [statistical_learning/shared/preprocessing.py](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/src/scripts/statistical_learning/shared/preprocessing.py#L35-L62) collapses the upper two into **4 bands** (`tx_0_1`, `tx_2_4`, `tx_5_19`, `tx_20_plus`).
   - Documented under `Activity Bands (5-band vs. 4-band)` in [GLOSSARY.md](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/docs/context/GLOSSARY.md).
2. **Branch naming wording drift (aligned):**
   - [AGENTS.md](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/AGENTS.md) §2 is now aligned with [github_convention.md](file:///home/annoy/projects/team/capstone-1/dev/data_analysis/docs/dev/github_convention.md#L21-L30) (`author/{etl,eda,hp_test,stl,benchmark,general}`).
