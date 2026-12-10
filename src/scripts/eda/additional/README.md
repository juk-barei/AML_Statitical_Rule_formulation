# `eda/additional` — Threshold Sweeps, Sensitivities, n-Flow & Critic Empirical Updates
<!-- Last updated: 2026-12-09 | Edit count: 13 -->

Analytics outside Lecture 02 Steps 1–7 required to audit Phase-1 rules (`S2`,
`S4`, `S6`), data-frame asymmetries, and empirical feedback from critics/reflection
(`outputs/reflection/problem_with_initial_hypothesis_and_real_data.txt`).

## Commands

```bash
python -m src.scripts.eda.additional.main
python -m src.scripts.eda.additional.main --mode full   # includes S1 08/09/10 (full-frame only)
python -m src.scripts.eda.additional.hold_time_compute  # S1 wait: wallet-level hold-time artifact
```

## Outputs (`outputs/eda/additional/`)

1. `01_rule_threshold_sweeps.{png,csv}` — Full-frame pass-rate curves across candidate cutoffs for S2 lifetime/burst, S4 Jaccard, and S6 CV.
2. `02_artifact_and_dust_sensitivities.{png,csv}` — TRX `4444.444444` & 1-SUN dust eligibility sensitivity + H4 baseline vs. no-dust TRX Jaccard comparison.
3. `03_activity_band_stratification.{png,csv}` — H2 lifetime and H6 CV medians within matched total-tx activity bands.
4. `04_phase1_nflow_reconciliation.{png,csv}` — Exact `wallet_class × filter` n-flow retention matrix reconciled against `wallet_features.parquet`.
5. `05_h2_simpson_paradox.{png,csv}` — **[Critic Update 1: Simpson's Paradox for H2]** Activity-stratified interaction lines with IQR shading and Num–Num volume vs. lifetime lower boundary ephemerality scatter.
6. `06_h6_sessionization.{png,csv}` — **[Critic Update 2: Sessionization for H6]** Univariate bimodal $\log_{10}(\Delta t)$ inter-arrival gap distribution (micro-gap bursts vs. macro-dormancy), operational session break $\tau$ sensitivity curve, and session-level vs. lifetime CV migration scatter.
7. `07_h3_rolling_windowing.{png,csv}` — **[Critic Update 3: Rolling Windowing for H3]** Degree velocity (lifetime degree vs. max 90-min rolling degree), bivariate smurfing motif scatter ($\text{degree} \ge 7 \land \text{CV} < 0.05$), and 90-min event sequence timeline of real illicit peeling hub vs. licit merchant.
8. `08_s1_volume_composition.{png,csv}` — **[Full mode only]** Vertical 100% stacked bars for S1 `in_vol`/`out_vol` by cohort. Grey = `NULL`/no valid USDT flow; positive segment uses the cohort colour. Lie-factor footer reports zero-baseline bar LF = 1.00.
9. `09_s1_volume_wallet_rank_curve.{png,csv}` — **[Full mode only]** Per-wallet USDT volume by cohort: positive-volume wallets sorted smallest→largest, x = wallet percentile within the cohort, y = volume on a `log10` scale. Zero/no-flow wallets are excluded (figure 08); CSV carries positive-only summary stats and the `lie_factor_bar=1.00` audit field.
10. `10a_s1_hold_time_distribution_prop.{png,csv}` and `10b_s1_hold_time_distribution_fifo.{png,csv}` — **[Full mode only]** Two 1×4 vertical histograms (one per attribution method: 10a proportional primary, 10b FIFO sensitivity) of per-wallet average USDT holding time by cohort. x = log hold time with labeled ticks `1m/6h/1d/7d/30d/90d/1y` (minors `3m/15m/1h`) and bins snapped to that grid; y = share of each cohort per bin (%) on a shared scale, with `n` in the panel title. Markers: 15 min (solid black), 3 min (dashed purple), median (dotted navy), p95 (dash-dot magenta); stats (`median`, `p95`, `%≤3m`, `%≤15m`) below the axis, one bottom legend, and a footer note that zero-hold wallets are excluded.
11. `11_s1_hold_time_ecdf.{png,csv}` — **[Full mode only]** Empirical CDF of the same hold time: x = log hold time, y = cumulative share of wallets; markers at 3 min / 15 min read off the share clearing within each threshold (plus a 50% median line). ECDFs are normalised, so cohorts are comparable. All hold-time figures load the cached `<ts>_<user>_s1_hold_time_wallet.parquet`; run `hold_time_compute` to refresh it.
12. `12_s1_hold_time_eligibility.{png,csv}` — **[Full mode only]** Eligibility n-flow. Left: per-cohort **linear funnel** (`total → both USDT directions → matched out → positive hold`) drawn as `% of cohort total` (shared 0–100% range), with bar labels `count (% of total)` and stage labels carrying the wallets lost (`-unmatched`, `-zero-hold`). Right: a **sorted two-bar chart** of `% eligible` vs `% positive` of total, replacing the old donut. A caption states that the cohorts are differently selected (eligible rate illicit 81.5% vs licit 1.0%) so their distributions are not comparable samples.
13. `13_s1_out_in_ratio.{png,csv}` — **[Full mode only]** Per-cohort S1 out/in USDT volume ratio (`usdt_out_volume / usdt_in_volume`, eligible = both directions > 0). 2×4 grid: histogram (top, share of eligible per log bin, %) + ECDF (bottom, cumulative share); x clipped to `[0.01, 100]`; markers at the 0.95 gate and 1.0 break-even. CSV reports per-cohort quantiles, `%≥0.95`, `%==1.0` (pass-through atom), and tail shares. Caption notes the ratio alone is non-discriminative (licit ≥ illicit).
14. `14_s1_hold_time_variants.{png,csv}` — **[Full mode only]** H1-prep: hold-time variants (prop/fifo × mean/median/min; boxplot + short-hold shares), `n_out` distribution, and unspent-inflow censoring proxy per cohort. CSV is long-format across all six variants + n_out + unspent.
15. `15_s1_frames_conjunction.{png,csv}` — **[Full mode only]** H1-prep: three analytic frames (`continuous`, `S1-pass avg`, `S1-pass MIN`) as % of eligible, plus the `{hold≤15m}×{ratio≥0.95}` 2×2 observed-vs-independent joint rate with lift and χ².
16. `16_s1_design_preview.{png,csv}` — **[Full mode only]** H1-prep: suspicious seed-cluster sizes + log-hold ICC, minimum detectable effect at actual n (Cohen's d, risk difference), and median days since last active per cohort (censoring risk).

## Tests

```bash
python -m unittest src.scripts.eda.additional.tests.test_eda_additional
python -m unittest src.scripts.eda.additional.tests.test_hold_time_compute
python -m unittest src.scripts.eda._shared.tests.test_hold_time
```
