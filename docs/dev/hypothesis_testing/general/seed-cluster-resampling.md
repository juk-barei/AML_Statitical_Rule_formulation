# Seed-Cluster Resampling (`before_resampling` vs. `after_resampling`)
<!-- Created: 2026-11-30 | Last updated: 2026-11-30 | Edit count: 1 -->

- **Scope:** Why resampling exists in this project, the two mechanisms already implemented in `src/scripts/hypothesis_testing/shared/`, the `before_resampling` / `after_resampling` output contract, and what is still missing.
- **Primary references:** `docs/context/assumptions.md`, `docs/dev/hypothesis_testing/shared/statistical-engine.md`, `docs/context/current_progress_and_gaps.md`, `docs/ask_teacher.md`.

---

## 1. The dependence problem resampling must solve

The `suspicious` cohort is not a sample — it is a graph neighborhood. Every suspicious
wallet exists in the data because it sits within hops 1–5 of a blacklisted seed, and
`primary_seed_address` records which seed produced it. Wallets that share a seed are
realizations of the *same* laundering operation, so treating them as independent
observations invents sample size that does not exist.

Analogy: auditing a ponzi scheme by interviewing 700,000 victims of one organizer does
not give you 700,000 independent data points about organizers — it gives you one data
point with 700,000 echoes. The measured fan-out makes this concrete: in the H2 run the
largest single seed cluster holds `766,661` wallets
(`outputs/hypothesis_testing/before_resampling/h2/verdict.md:13`). An i.i.d. F-test over
that arm would divide by ~4M degrees of freedom when the honest denominator is ~15k seeds.

The decision rule is recorded in `docs/context/assumptions.md:16`: confirmatory inference
uses the clean independent contrast **`illicit` vs. `licit`**; `suspicious` is evaluated
only through seed-cluster resampling and nested descriptive reporting — never naive
i.i.d. F-tests.

## 2. Implemented mechanisms

Both live in the shared engine and are exercised by every hypothesis entry point
(`h2/main.py:73,124`, `h4/main.py:51`, `h6/main.py:69,131`).

### A. Dependence audit — `audit_seed_cluster_dependence` (`shared/assumptions.py:27`)

Step 4 gate, run *before* any test. Computes an exact full-frame one-way random-effects
ICC over `primary_seed_address` clusters in a single DuckDB query (`assumptions.py:39-67`):
per-cluster `count` / `sum` / `sum_sq` aggregates are combined into between- and
within-cluster variance components, alongside fan-out diagnostics (`n_clusters`,
`max_cluster`, `n_multi_seed`). Output lands in `seed_dependence.csv` with an
`iid_valid` flag. Measured H2 result: `n_seeds = 15,293`, `ICC = 0.1048`,
`iid_valid = False` — modest per-wallet correlation, but lethal at cluster sizes
approaching 10⁶.

### B. Seed-cluster bootstrap — `seed_cluster_bootstrap_diff` (`shared/omnibus.py:94`)

Step 5/7 uncertainty quantification for the `illicit − suspicious` mean contrast:

1. **Pre-aggregate per-seed sufficient statistics** (`count`, `sum`) so each bootstrap
   draw is `O(n_clusters)` instead of `O(n_wallets)` (`omnibus.py:122-129`). This is what
   makes resampling a 4M-row arm feasible without OOM.
2. Each draw resamples the `illicit` reference wallets i.i.d. (that arm *is*
   independent) and resamples `suspicious` **at the seed level** — whole clusters in or
   out (`omnibus.py:136-140`).
3. Reports a percentile 95% CI and a centered two-sided bootstrap p-value with the
   `+1` correction (`omnibus.py:142-145`); defaults `n_boot = 400`, `seed = 42`.

H2 result: `illicit − suspicious = +0.445` on `log1p_tx_lifetime_days`, 95% CI
`[+0.200, +0.608]`, `p = 0.0033` — the direction holds under honest resampling.

Cliff's δ CIs (`shared/effects.py`) follow the same rule: bootstrap over seeds, not
wallets, with identical seeds across pairwise contrasts
(`tasks/_archive/hypothesis_testing/07_effect_size/03_bootstrap_ci.md`).

## 3. The `before_resampling` / `after_resampling` contract

`outputs/hypothesis_testing/` and `src/notebooks/` are split into two mirrored arms:

| Arm | Meaning | Status |
| --- | --- | --- |
| `before_resampling/` | Raw four-arm contrasts over the frozen census snapshot `phase1_transformed_transform_20261127T224625Z` (9,876,867 wallets) | **Populated** — H2/H4/H6 complete through Step 8; all three verdicts `contradict` (`docs/context/final_report.md`) |
| `after_resampling/` | Same skeleton (`{shared,h2,h4,h6}`), re-run over a resampled evaluation cohort | **Empty** — directory skeleton and `.gitkeep` only |

`before_resampling` answers "what does the full population say"; `after_resampling`
answers "does the verdict survive on a sampling frame where the arms are comparable".
The known frame distortions it must correct are documented in
`workflow-and-hypothesis-boundary.md` §1: 83.2% of licit wallets have 0–1 transactions
(H2 Simpson's paradox), and high-degree illicit hubs dilute H4's Jaccard denominator.

## 4. What is still missing (the `after_resampling` run)

- **Design directive:** `docs/ask_teacher.md:2` — "Resampling → Need to do. Use
  stratified sampling." Strata are the activity bands already validated in
  `before_resampling/h2/activity_stratified.csv` (`tx_2_4`, `tx_5_19`, `tx_20_99`,
  `tx_100_plus`).
- **Sampling rules to honor** (`AGENTS.md`): sample *wallets*, never transaction rows;
  census small/rare arms (`illicit` = 17,046 — keep all); record seed, strata, cluster,
  and weights in the run `manifest.json`; suspicious sampling stays clustered by
  `primary_seed_address` (draw seeds, keep every wallet of a drawn seed).
- **No code yet:** there is no stratified sampler under `src/scripts/hypothesis_testing/`;
  `src/notebooks/after_resampling/` holds only the empty `{h2,h4,h6,shared}` skeleton.
- **Acceptance:** every `after_resampling` artifact must state snapshot id, stratum
  counts, resampling seed, and weights beside each statistic, mirroring the
  `before_resampling` file set (`omnibus.csv`, `effects.csv`, `verdict.md`, …).

## 5. Verification

```bash
python -m unittest src.scripts.hypothesis_testing.shared.tests.test_shared_ht
```

Covers the ICC audit and the cluster bootstrap against synthetic clustered fixtures
(`shared/tests/test_shared_ht.py:115,144`).
