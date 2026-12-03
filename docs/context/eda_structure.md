# Lecture 02 EDA Structure, Variable Taxonomy & Chart Map
<!-- Last updated: 2026-11-29 | Edit count: 1 -->

Canonical reference for `src/notebooks/1_EDA.ipynb` and `src/scripts/eda/` over frozen snapshot `phase1_transformed_transform_20261127T224625Z` (`9,876,867` wallets; `26,094,208` valid transactions).

## 1. Directory-Mirrored Notebook Sections

| Notebook Section | Module (`src/scripts/eda/`) | Lecture 02 Step | Export Folder (`outputs/eda/`) |
| --- | --- | --- | --- |
| `0. Setup & Snapshot Contract` | `_shared/` + `src/scripts/config.py` | Provenance & read-only DuckDB contract | — |
| `1. Profile` | `profile/` (`overview.py`, `plots_compare.py`) | Step 1: Data types, chart map, raw vs. transformed audit | `outputs/eda/profile/` |
| `2. Univariate` | `univariate/` | Steps 2–3: Univariate numerical & categorical | `outputs/eda/univariate/` |
| `3. Bivariate` | `bivariate/` | Steps 4–6: Num–Num, 4-arm & nested-hop Num–Cat, Cat–Cat | `outputs/eda/bivariate/` |
| `4. Multivariate` | `multivariate/` | Step 7: Exploratory multivariate preview (no PCA/clustering) | `outputs/eda/multivariate/` |
| `5. Additional` | `additional/` | Threshold sweeps, TRX `4444`/dust & H4 sensitivities, activity bands, n-flow, and 3 critic updates (H2 Simpson's paradox, H6 sessionization, H3 rolling windowing) | `outputs/eda/additional/` |

## 2. Variable Taxonomy & Chart Map (Phase-1 Active Scope: H2, H4, H6)

| Variable | Type | Scale / Domain | Role | Primary Charts |
| --- | --- | --- | --- | --- |
| `wallet_class` | Categorical (Nominal, 4 levels) | `illicit`, `suspicious`, `licit`, `unlabeled` | Cohort factor (`illicit` vs. `licit` primary independent contrast) | Zero-baseline bar, 4-arm box/KDE/mean±SD, crosstab heatmap |
| `min_hop_level` | Categorical (Ordinal, 1–5) | Strictly nested inside `suspicious` (`NULL` elsewhere) | Nested graph depth (never crossed with `wallet_class`) | Ordinal bar + cumulative %, hop 1–5 median/IQR line |
| `tx_lifetime_days` / `log1p_tx_lifetime_days` | Numerical (Continuous) | Right-skewed (`[0, ∞)`); `log1p` primary | H2 primary response (`S2 <= 7d`) | Sturges histogram + KDE, 4-arm box/KDE/mean±SD, activity-band lines |
| `burst_ratio_usdt` / `burst_ratio_usdt_any` | Numerical (Continuous) | Bounded `[0, 1]` | H2 descriptive & floor sensitivity (`S2 >= 0.75`) | Histogram + KDE, 4-arm comparison, lifetime×burst scatter |
| `jaccard_index` | Numerical (Continuous, zero-inflated) | Bounded `[0, 1]`, `75%–99%` exact zeros | H4 response (`S4 >= 0.50`) | Zero-vs-nonzero hurdle bar (Wilson CI) + conditional positive median + no-dust TRX sensitivity |
| `cv_delta_t_all` / `cv_delta_t_out` (`log1p_*`) | Numerical (Continuous) | Right-skewed (`[0, ∞)`); `log1p` primary | H6 response (`S6 < 0.15`, inverted direction) | Histogram + KDE, 4-arm comparison, activity-band lines |
| `h2_pass_ge5`, `h2_pass_any_usdt`, `h4_pass`, `h6_pass_all`, `h6_pass_out` | Categorical (Binary) | `{0, 1}` within explicit `elig_*` gate | Rule-pass indicators | Grouped pass-rate bars (Wilson 95% CIs), contingency heatmap + $\chi^2$/Cramér's $V$ |
| `block_timestamp` (`clean_transactions`) | Time-series | Monthly UTC (`93` months) | Temporal activity & token mix | Monthly line + 3-month MA, stacked area (`TRX` vs. `USDT`) |
