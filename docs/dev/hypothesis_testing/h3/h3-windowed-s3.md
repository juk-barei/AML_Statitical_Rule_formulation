# H3 — windowed S3 (spraying / funneling)

<!-- Created: 2026-12-13 | Edit count: 1 -->

**Scope.** How `src/scripts/hypothesis_testing/h3/` builds and tests the H3
response. `S3` is a *window* rule: fan-out (`out-degree > 7`) **or** fan-in
(`in-degree >= 7`) inside one 1.5 h window where the transaction-amount
`CV < 0.05`. The snapshot only stores **lifetime** degree and CV, so the
windowed response must be computed from `clean_transactions`.

## Why not use `wallet_features`

`out_degree_usdt`, `in_degree_usdt`, and `amount_cv_usdt` are lifetime
aggregates. They answer "did this wallet ever touch many counterparties with
equal amounts", not "did it do so quickly". A long-lived merchant can have a
high lifetime degree with an unremarkable one-day window. The EDA figure 07
already showed lifetime smurfing is ≈0.01–0.06% for both arms, so the lifetime
version cannot separate; the window is the actual hypothesis.

## Mechanism

1. **Candidate filter** (in `wallet_features`, pushed into the sampler):
   `out_degree_usdt >= 8 OR in_degree_usdt >= 7`. This is the set of wallets
   that *could* satisfy the degree gate on lifetime activity, so the
   denominator is not inflated by wallets that cannot pass.
2. **Event scan** (`data._events_frame`): USDT rows with
   `is_valid_for_features`, split into out (`wallet -> counterparty`) and in
   (`counterparty -> wallet`) for the sampled wallets only. The wallet list is
   registered in DuckDB, so the 26 M-row table is filtered by an address join,
   not scanned into pandas wholesale.
3. **Per-wallet two-pointer** (`data.window_pass`): events are sorted by
   timestamp. For each anchor event at `t`, the window is `[t, t + 5400s)`; a
   sliding multiset maintains the distinct-counterparty count, event count, sum,
   and sum of squares. Each window is O(1): degree = multiset size, sample CV =
   `sd/mean` from the running moments.
4. **Same-window conjunction:** `s3_pass_out` is true only if a window has
   `degree >= 8` **and** `CV < 0.05`; `s3_pass_in` uses `degree >= 7`. The two
   are OR-ed into `s3_pass`.

The last point is the correctness fix over the EDA. Figure 07 used
`MAX(window_degree)` and `MIN(window_amount_cv)` **independently**, so the
degree and the CV could come from different windows. That overstates the
trigger and can invent a pass that no single window satisfies. The test and
`data.window_pass` enforce same-window.

## Design choices

- **USDT only.** TRON smurfing of equal amounts is a USDT pattern; native TRX is
  largely gas and would add noise.
- **Strict vs inclusive.** The rule text says fan-out `> 7` (so 8 distinct) and
  fan-in `>= 7`. The EDA used `>= 7` for both; the test follows the text.
- **All transactions in the window.** CV uses every USDT amount in the window,
  not one amount per counterparty. A deduped-CV sensitivity is a documented
  follow-up, not the default.
- **Window anchor.** Every event is an anchor; the window looks forward 1.5 h.
  This finds the maximum-degree forward window without assuming fixed clock
  buckets. The end is exclusive (`< t + 5400`).

## Result and limits

The matched and capped runs both return **`contradict`**: windowed `s3_pass`
is ~0.6% for illicit vs ~1.7–1.9% for licit (RD ≈ −1.1 to −1.3 pp). Illicit has
a slightly higher `max_window_out_degree` (Cliff's δ ≈ +0.18) but does not meet
the CV conjunction more often. The EDA's "illicit above licit" was an artifact
of the independent max/min windows.

Limits: candidate-filtered denominator; sampled-wallet computation (not a
full-frame windowed denominator); suspicious is seed-clustered
(ICC ≈ 0.12–0.28, cluster bootstrap only); no per-counterparty CV dedupe yet.

## Verify

```bash
python -m unittest src.scripts.hypothesis_testing.h3.tests.test_h3
python -m src.scripts.hypothesis_testing.h3.main --sampler capped --overwrite
python -m src.scripts.hypothesis_testing.h3.main --sampler matched --overwrite
```

Outputs: `outputs/hypothesis_testing/{before_resampling/capped,after_resampling}/h3/`.
