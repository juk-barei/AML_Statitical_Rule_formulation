# S1 holding-time feature (`additional/10`)
<!-- Created: 2026-12-06 | Edit count: 8 -->

## Purpose

S1 (`docs/dev/hypothesis_testing/general/all_hypothesis.md`) says a wallet is
risky when its **average holding time** is under 15 minutes and its
out/in USDT volume ratio is at least 95%. The ETL materialises only a *minimum*
pass-through (`min_passthrough_sec_usdt`), which is far more permissive than an
average. This feature computes the rule-faithful average from the frozen
`clean_transactions.parquet` ledger and exposes it as a wallet-level artifact
plus figure 10.

Holding time of an outgoing transfer is the amount-weighted age of the incoming
funds that financed it: `hold(out) = out_ts − matched_in_ts`. It needs a
matching rule because an out-transfer can be funded by several in-transfers.

## Data path

```
frozen snapshot
  clean_transactions.parquet ──USDT, is_valid_for_features, amount>0, from<>to──┐
  wallet_features.parquet ────usdt_in_volume>0 AND usdt_out_volume>0────────────┤
                                                                               ▼
                       DuckDB: join eligible wallets, emit (wallet, IN/OUT, ts, amount),
                               ORDER BY wallet, ts, direction (IN before OUT)
                                                                               ▼
                       Python: one wallet's ordered events at a time
                                                                               ▼
          outputs/eda/additional/full/<ts>_<user>_s1_hold_time_wallet.parquet
          outputs/eda/additional/full/<ts>_<user>_10a_..._prop.{png,csv}
          outputs/eda/additional/full/<ts>_<user>_10b_..._fifo.{png,csv}
```

DuckDB does the 26M-row filter/join/sort; Python only holds one wallet's events
at a time, so memory is bounded by the largest single wallet, not the ledger.
The compute touches ~300.7k eligible wallets (USDT in and out) and runs in
~25 s on the 2026-11-27 snapshot.

## Attribution methods

- **Proportional (`prop`, primary)** attributes each outgoing amount to every
  prior incoming balance in proportion to its remaining share. The weighted
  average funding timestamp of a non-drained pool is invariant under partial
  consumption, so it is tracked as two running aggregates `(A = Σ remaining,
  S = Σ remaining·in_ts)` and updated in O(1) per event.
- **FIFO (`fifo`, sensitivity)** consumes the oldest prior incoming balance
  first, via a deque of `[in_ts, remaining]`.

Both collapse to the per-wallet **amount-weighted mean** `Σ(out_amount·hold) /
Σ(out_amount)` over outgoing transfers that have a valid hold, with the
**unweighted median** of per-out holds as a companion (`median_hold_time_*`) and
the **minimum** per-out hold (`min_hold_time_*`) used by the H1-prep spread view
(`s1-prep-for-h1.md`).

Proportional is primary because on TRON a wallet's balance is fungible — an
out-transfer is not physically tied to a specific prior transfer — and pro-rata
avoids FIFO's systematic bias toward the oldest inventory. FIFO is kept as a
sensitivity because it bounds the other extreme.

## Edge cases

| Case | Rule |
| --- | --- |
| No outgoing transfer | `no_out=1`, average/median `NaN` (not computed for eligible wallets, which require USDT out > 0). |
| Out before any in | Hold `NaN`, counted in `n_out_unmatched`. |
| Out exceeds prior in | Covered portion matched; excess is pre-funded, counted in `n_out_partial` and `excess_out_vol`; the per-out hold uses the matched portion. |
| In after out | Cannot fund it; pool only contains in-transfers already seen. |
| Same-second IN/OUT | Ordered IN before OUT, hold `0`; counted in `n_zero_hold`. |
| Negative hold | Hard `AssertionError` (floating slack `1e-6` s); should never occur because events are time-ordered. |
| Zero-amount / self-transfer | Excluded in SQL (`amount>0`, `from_address<>to_address`). |
| Unspent balance | `pct_vol_unspent_at_cutoff = (Σ in_vol − matched_vol)/Σ in_vol`, reported per wallet. |

## Figure 10a/10b — distribution (motivating shape)

Two separate 1×4 figures, one per attribution method: **10a proportional**
(primary) and **10b FIFO** (sensitivity). Each panel is one cohort. A **vertical
histogram** on a true log x-axis (no `log1p`): x = hold time in raw seconds; y =
**share of that cohort per bin (%)**, so panels share one y-scale and cohorts
with different `n` (illicit ≈13.9k vs suspicious ≈191.9k) are directly
comparable. The panel title carries `n`.

Ticks are log-spaced and decoupled from the bin edges: labeled ticks at
`1m, 6h, 1d, 7d, 30d, 90d, 1y` (rotated 45°), with unlabeled minor ticks at
`3m, 15m, 1h`; histogram bin edges snap to the tick grid so every bar starts and
ends on a tick. Vertical markers: 15 min solid black, 3 min dashed purple
(`#6A3D9A`), median dotted navy (`#0B3D91`), p95 dash-dot magenta (`#C2185B`).
A single bottom legend sits below the per-panel stats line (`median`, `p95`,
`%≤3m`, `%≤15m`). Zero-second holds cannot sit on a log axis, so they are
excluded from the bars and disclosed in the footer note.

## Figure 11 — ECDF (share below threshold)

2×4 grid of empirical CDFs: x = hold time (raw seconds, log axis), y =
cumulative share of wallets from 0–100%. Vertical markers at 3 min (dashed)
and 15 min (solid); the curve height at each marker is exactly the share of
wallets clearing within that threshold, which is the S1 question read
directly. A horizontal 50% line marks the median. ECDFs are normalised, so
cohorts are comparable despite different `n`; left-shifted curves are faster.

Thresholds come from `config.RULE_THRESHOLDS["h1_max_passthrough_sec"]` (900 s)
and `["h1_precision_passthrough_sec"]` (180 s, the bot-precision tier from the
rule note). The 3 min tier is not an ETL column; it is an EDA reference cut.

## Figure 12 — eligibility n-flow

Shows how each cohort's hold-time `n` is produced, because the figures above use
the **positive** (matched, non-zero) count, not the cohort total:

```
total cohort
  -> eligible   (usdt_in_volume > 0 AND usdt_out_volume > 0)
  -> matched    (avg_hold_time_prop not null: at least one out resolved to prior funding)
  -> positive   (avg_hold_time_prop > 0: zero-second holds removed)
```

Panel A is a per-cohort **linear** funnel of those four stages drawn as a share
of that cohort's own total (0–100%), so the wallets lost at each step are
visible and the four cohorts stay comparable despite 300× different absolute
sizes. Bar labels are `count (% of cohort total)`; each stage's left label
states the absolute loss (`-unmatched`, `-zero-hold`). Panel B replaces the old
donut with a **sorted two-bar chart** of `% eligible` vs `% positive` of total,
exposing how differently each cohort is selected. The large eligible→matched
drop (e.g. suspicious 225,970 → 191,862) is wallets whose outgoing USDT had no
prior incoming USDT to match (pre-funded / left-censored), reported as
`unmatched`.

The caption carries the analytic point: eligible rate is illicit 81.5%,
suspicious 5.7%, unlabeled 1.3%, licit 1.0%, so the four arms are selected by
very different filters and their hold-time distributions are **not comparable
samples**. Every percentage is of the cohort total, never "of the previous
step". A companion CSV
carries every stage and percentage.

Snapshot `phase1_transformed_transform_20261127T224625Z`:

| cohort | total | eligible | matched | positive |
| --- | --- | --- | --- | --- |
| illicit | 17,046 | 13,900 | 13,892 | 13,889 |
| suspicious | 3,959,525 | 225,970 | 191,862 | 191,837 |
| licit | 5,180,495 | 51,677 | 47,237 | 47,199 |
| unlabeled | 719,801 | 9,124 | 6,891 | 6,891 |

## Cache-first rendering

`hold_time_compute` writes the wallet-level Parquet artifact once. Figures 10–12
(and `additional/main.py --mode full`) then load the newest
`*_s1_hold_time_wallet.parquet` when its manifest `snapshot_id` matches the
current snapshot, so a notebook render is ~1–2 s instead of recomputing the
~300k-wallet match (~24 s). If the artifact is missing or stale, the plot
falls back to recomputing and logs which path ran. Force a rebuild with
`python -m src.scripts.eda.additional.hold_time_compute`; force an in-plot
recompute with `recompute=True`.

## Empirical caution (snapshot `phase1_transformed_transform_20261127T224625Z`)

Under both methods the *average* hold time is dominated by old, dormant
inflows: e.g. proportional median ≈ 1.6 days (illicit) vs ≈ 4.3 h (licit), and
only ≈ 8% (illicit) vs ≈ 28% (licit) of eligible wallets fall under 15 min.
This is the opposite direction from the MIN-based `h1_pass_15m` (≈ 81% illicit),
which is exactly why the rule's wording matters. The long tails are real
(a verified 1-IN→1-OUT illicit wallet held ≈ 4.46 years), not a units bug. Do
not read the MIN pass rate and this average as interchangeable.

## Limits

- Full wallet history is used; there is no observation-window truncation beyond
  the snapshot's transaction ledger.
- Pre-funded excess is dropped from the mean (spec choice); a wallet that only
  spends pre-snapshot funds can have `NaN`.
- The per-out loop is O(events) with a small constant; pathological hub wallets
  with millions of events still hold that wallet's event list in memory.
- The feature is an EDA artifact, not yet a `wallet_features` column. Promoting
  it into ETL L3 (all H1–H6 + web app) is a later phase.

## Verify

```bash
python -m unittest src.scripts.eda._shared.tests.test_hold_time \
  src.scripts.eda.additional.tests.test_hold_time_compute \
  src.scripts.eda.additional.tests.test_eda_additional
python -m src.scripts.eda.additional.hold_time_compute
python -m src.scripts.eda.additional.main --mode full
```
