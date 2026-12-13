# H5 — seed proximity (score + graph audit)

<!-- Created: 2026-12-13 | Edit count: 1 -->

**Scope.** How `src/scripts/hypothesis_testing/h5/` treats `S5`. The rule assigns
a decaying score from graph distance `d` to a known illicit seed:
`10·2^(1−d)` for `0 < d ≤ 4`, and `0` for `d > 4`. The score is normalized to
`2^(1−d)` so it lies in `[0,1]` (hop 1 = 1.0, 2 = 0.5, 3 = 0.25, 4 = 0.125,
hop 5 = 0; hop-0 seeds = 1.0 by convention).

## Why this is not a two-arm score test

`min_hop_level` is populated **only for `suspicious`** (3,959,525 wallets, hop
1–5). `clean_wallet_hops` contains hop 0 for **478 seeds** (all illicit). Licit
and unlabeled have **no hop, no seed, and no score** — priority removes
seed-reachable wallets from licit. Assigning licit a distance of infinity/score 0
would manufacture a perfect separation from the definition of the score, not from
the data. A literal "illicit vs licit S5 score" test is therefore circular and is
not reported.

There is also no post-crawl outcome: blacklist timestamps (8,946 illicit, max
2026-10-20) predate the crawl (2026-10-28 → 2026-11-22), so temporal validation
would need a later blacklist snapshot.

## Phase A — score + within-suspicious gradient

`data.py` computes the full suspicious score distribution and a deterministic
hop-stratified gradient sample (20,000/hop; `md5(wallet_address||seed)` ordering),
then joins:

- the local H1 hold-time artifact (`avg_hold_time_prop`, snapshot-id guarded);
- `wallet_features` `h1_pass_15m` and `h2_pass_ge5`;
- H3 windowed `s3_pass` on a hop-stratified **candidate** subsample (5,000/hop)
  via `h3.data.load_h3_window_frame(wallets=...)`.

`main.py` reports per-hop Wilson CIs (binary) or medians (continuous) and:
- **Cochran–Armitage** trend for binary responses (z, asymptotic p, and a
  seed-cluster bootstrap p from per-cluster per-hop counts);
- **Spearman ρ** for continuous responses, with a seed-cluster bootstrap.

**Result (snapshot 20261127).** Score coverage: hop 1 = 821,451; hop 2 =
1,068,982; hop 3 = 865,592; hop 4 = 654,468; hop 5 = 549,032; hop-0 seeds = 478.
Gradient hop 1→5: S1 MIN pass **increases** with distance (z = +6.18,
p ≈ 6e-10); S2 pass no significant trend; S3 windowed pass weakly decreases
(z = −1.16, p ≈ 0.25); `log1p(avg_hold)` and `total_tx_count` **decrease** with
distance (ρ ≈ −0.22, −0.21). Closer wallets are more active and hold longer; the
gradient does **not** show "closer = S1/S2/S3 riskier". Status is `descriptive`;
S1/S2/S3 are not validated risk labels, so this is ordering coherence only.

## Phase B — graph audit (next)

`graph.py` builds distinct undirected valid edges from `clean_transactions` and
runs an iterative BFS (depth ≤4) from a seed table:

1. **Specificity:** BFS from all illicit seeds; label a 100k licit sample and
   report `P(distance≤k)` for k=1..4.
2. **Seed-holdout:** deterministic 50/50 illicit split into A/B; BFS from **A
   only**; test `P(d≤4 | B)` vs `P(d≤4 | licit 100k)` (Fisher, Wilson RD/OR,
   nearest-A-seed cluster bootstrap). B is never used to build proximity, so the
   test is not circular for B.

Fallback: if 4-hop expansion exceeds the budget, report k≤2 and mark 3–4 not
evaluated explicitly.

## Limits

- Score exists only for suspicious; no licit score.
- The gradient uses other rules as risk proxies; they are themselves unvalidated.
- Suspicious is seed-clustered (bootstrap by `primary_seed_address`).
- Hop is crawl distance from all seeds, not a held-out proximity measure; Phase B
  addresses this.

## Verify

```bash
python -m unittest src.scripts.hypothesis_testing.h5.tests.test_h5
python -m src.scripts.hypothesis_testing.h5.main --overwrite
```

Outputs: `outputs/hypothesis_testing/before_resampling/h5/`.
