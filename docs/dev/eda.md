<!-- Created: 2026-12-20 | Last updated: 2026-12-20 | Edit count: 1 -->
# Exploratory Data Analysis (`src/scripts/eda/`)

Follows the Lecture 02 structure over frozen transformed Parquet snapshots (`wallet_features.parquet`, `clean_transactions.parquet`) via DuckDB (`src/scripts/eda/_shared/snapshot_io.py`).

---

## 1. Stage-Aware Profile Plots (`eda/profile/`)

`etl/transform/profile` writes compact full-frame CSVs (`<100 KB`) once per stage; `eda/profile` treats them as its sole read-only input (never scanning raw mirror tables in pandas).

- **Stage routing:** `--stage raw` / `--stage transformed` render Plots `01`–`11` into `outputs/eda/profile/<stage>/`; `--stage compare` renders Plot `12` (refusing mismatched snapshot phases unless `--allow-cross-snapshot`); `overview.py` renders `1 × 2` side-by-side raw vs. transformed panels.
- **Shared CLI & notebook API:** `plot_*(bundle, *, out_path=None, verbose=True) -> (fig, ax, df)`.
- **Graceful degradation:** `ProfileBundle` records missing optional tables under `manifest.json["skipped"]`.

### Colorblind-Safe Semantic Palette (`style.py`)

Split-complementary triad + achromatic neutral (never red/green traffic lights, never rainbow/jet):

| Cohort / Role | Hex | Visual Role |
| --- | --- | --- |
| `illicit` | `#C83E2B` | Warm vermilion threat anchor (`L* ≈ 46`) |
| `suspicious` | `#D9822B` | Warm amber-ochre (`L* ≈ 63`, separable from `illicit` under CVD/grayscale) |
| `licit` | `#1F6F8B` | Cool deep cerulean complement (~180° opposite) |
| `unlabeled` | `#7A8694` | Desaturated cool slate (suppresses visual pull so it is never read as `licit`) |
| `both` / `TRX` | `#5B4B8A` | Orthogonal plum (`USDT`: sage teal `#2A9D8F`) |
| Primary ink / muted / grid | `#1F2933` / `#52606D` / `#E5E9EF` | High-contrast text, quiet chrome |

- **Non-color redundancy:** Pair hues with linestyles (`illicit: "-"`, `suspicious: "--"`, `licit: "-."`, `unlabeled: ":"`) and markers (`o`, `s`, `D`, `^`). Use monotonic ramps (`ELIGIBILITY_CMAP`, `RISK_CMAP`) and symmetric zero-centered `DELTA_CMAP`.

---

## 2. Lecture 02 Analysis Stages

- **Univariate (`eda/univariate/`):** Full-frame DuckDB SQL for exact means, medians, IQR, skewness $g_1$, Tukey fences, and outlier counts; seeded stratified sample (`illicit` census + capped non-illicit arms) only for histogram/KDE rendering. `min_hop_level` frequencies filter strictly to `wallet_class = 'suspicious'`.
- **Bivariate (`eda/bivariate/`):** Preserves all 4 cohort levels (`unlabeled` never pooled into `licit`), highlights `illicit vs. licit`, nests `min_hop_level` strictly inside `suspicious`. On H4 (`jaccard_index` is `75.4%–98.6%` exact zeros), pairs `P(jaccard > 0)` (Wilson 95% CI) with conditional positive-only medians. Flags sparse crosstabs where `min_expected_cell < 5.0`.
- **Multivariate (`eda/multivariate/`):** Non-inferential visual preview over the stratified wallet sample. Excludes PCA, LDA, and clustering so Phase-1 inference stays anchored to H1–H6.

---

## 3. Additional Diagnostics & Sensitivities (`eda/additional/`)

Full-frame DuckDB diagnostics outside Lecture 02 Steps 1–7:
- **Rule threshold sweeps (`plots_sweeps.py`):** Evaluates candidate cutoffs around S2 (`tx_lifetime_days <= 7.0`, `burst_ratio_usdt >= 0.75`), S4 (`0.50`), and S6 (`0.15`).
- **S1 hold-time build (`hold_time.py`):** Local FIFO/proportional USDT hold-time replay producing the gitignored artifact joined by `hypothesis_testing/h1/` (pending L3 promotion into `wallet_features`).
- **Sessionized H6 sensitivity:** All-direction valid tx ordered by `(block_timestamp, tx_hash)`, matching L3 `cv_delta_t_all`.
- **Artifact & dust sensitivities:** Quantifies the `licit`-only `4444.444444` TRX artifact (`trx_volume_excl_4444`) and recomputes H4 Jaccard with `is_1sun_dust = FALSE`.
- **Activity-band stratification:** Compares `illicit` vs. `licit` inside matched tx-count strata (`2–4`, `5–19`, `20–99`, `100+`).

---

## Verification

```bash
python -m unittest src.scripts.eda.profile.tests.test_eda_profile
python -m unittest src.scripts.eda.univariate.tests.test_eda_univariate
python -m unittest src.scripts.eda.bivariate.tests.test_eda_bivariate
python -m unittest src.scripts.eda.multivariate.tests.test_eda_multivariate
python -m unittest src.scripts.eda.additional.tests.test_eda_additional
```
