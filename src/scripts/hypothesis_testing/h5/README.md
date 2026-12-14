# `hypothesis_testing/h5` — Seed Proximity (S5)

<!-- Created: 2026-12-13 | Edit count: 2 -->

Tests `H5` (`S5`): risk decays with graph distance `d` to a known illicit seed.
The rule is `10·2^(1−d)` for `0 < d ≤ 4`, and `0` for `d > 4`. It is normalized
here to **`2^(1−d)`** so the score is in `[0, 1]`: hop 1 = 1.0, 2 = 0.5,
3 = 0.25, 4 = 0.125, hop 5 = 0. Hop-0 seeds are set to 1.0 by convention.

## Why there is no illicit-vs-licit score test

`min_hop_level` is populated **only for `suspicious`** (hop 1–5). `clean_wallet_hops`
has hop 0 for 478 seeds. Licit and unlabeled have **no hop and no score** by
construction (priority removes seed-reachable wallets from licit). Assigning them
score 0 would manufacture a perfect separation from the definition, not the data.
So H5 is reported as a **scoring rule** plus a within-`suspicious` gradient; the
licit contrast is the transaction-graph audit in `graph.py` (Phase B).

## Phase A — score + gradient

`data.py`:
- `s5_score(hop)` normalized mapping.
- score distribution over suspicious (full frame) + hop-0 seeds.
- hop-stratified gradient sample (`20,000`/hop): joins the H1 hold-time artifact
  (`avg_hold_time_prop`, snapshot-guarded) and reads `h1_pass_15m`, `h2_pass_ge5`.
- H3 windowed `s3_pass` on candidate wallets (`5,000`/hop) via
  `h3.data.load_h3_window_frame(wallets=...)`.

`main.py` (Steps 4–8, descriptive + trend):
- per-hop rates (Wilson CI) for binary responses; per-hop medians for continuous.
- **Cochran–Armitage** trend for binary, **Spearman ρ** for continuous, with
  **seed-cluster bootstrap** over `primary_seed_address`.
- Verdict status `descriptive`: S1/H2/H3 are not validated risk labels, so the
  gradient is ordering coherence, not ground truth.

## Run

```bash
# score + gradient (Phase A)
python -m src.scripts.hypothesis_testing.h5.main

# Phase A + transaction-graph audit (Phase B)
python -m src.scripts.hypothesis_testing.h5.main --graph

# reruns
python -m src.scripts.hypothesis_testing.h5.main --overwrite
```

Outputs: `outputs/hypothesis_testing/before_resampling/h5/`
(`score_distribution.csv`, `gradient.csv`, `gradient_trend.csv`, `verdict.md`,
`manifest.json`).

## Expected Phase A result (snapshot 20261127)

- Score coverage: hop 1 821,451; hop 2 1,068,982; hop 3 865,592; hop 4 654,468;
  hop 5 549,032; hop 0 seeds 478.
- Gradient (hop 1→5): S1 MIN pass **increases** with distance (z ≈ +6.2,
  p ≈ 6e-10); S2 pass no significant trend; S3 windowed pass weakly **decreases**
  (p ≈ 0.25); `log1p(avg_hold)` and `total_tx_count` **decrease** with distance
  (ρ ≈ −0.22, −0.21). Closer wallets are more active and hold longer; there is no
  coherent "closer = S1/S2/S3 riskier" gradient.

## Limits

- Score exists only for suspicious; no licit score.
- The gradient uses other rule flags as risk proxies, which are themselves
  unvalidated (S1/S2/S3 all contradicted their own premises).
- Suspicious is seed-clustered; bootstrap resamples `primary_seed_address`.
- Hop is the crawl distance from *all* seeds, not a held-out proximity measure.

## Tests

```bash
python -m unittest src.scripts.hypothesis_testing.h5.tests.test_h5
```

## Phase B — transaction-graph audit

`graph.py` builds distinct undirected valid edges from `clean_transactions` and
runs an iterative first-reach BFS (depth ≤4, keeping the nearest seed as `root`).
Illicit seeds are split deterministically into A/B; the holdout test uses **A
only** to build proximity.

Result (snapshot 20261127; 19,313,582 edges; A=8,654 / B=8,392 seeds):

| k | licit specificity | suspicious specificity | held-out B | B vs licit RD (Newcombe) |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 0.154% | 22.766% | 36.535% | **+36.447pp** [35.423, 37.483] |
| 2 | 21.829% | 68.837% | 94.685% | **+81.173pp** [80.629, 81.679] |
| 3 | 92.164% | 99.071% | 95.257% | +9.648pp [9.126, 10.135] |
| 4 | 99.535% | 99.120% | 95.531% | **−3.917pp** [−4.382, −3.492] |

**Reading:** proximity is highly specific at **1–2 hops** (held-out illicit 94.7%
vs licit 13.5% at k=2), but the graph **saturates by 4 hops** (licit 99.5%), so
the rule's `d ≤ 4` cap is **non-specific**; `d ≤ 2` is the usable band. The k=4
bootstrap RD is ~0 (p ≈ 0.19). This is a graph audit of proximity, not a licit
score validation (licit remains unscored).

