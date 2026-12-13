# H1 — artifact-join and matched testing

<!-- Created: 2026-12-13 | Edit count: 1 -->

**Scope.** How `src/scripts/hypothesis_testing/h1/` tests H1 (`S1` pass-through speed) before the hold-time feature exists in `wallet_features`. It reads the local EDA hold-time artifact and joins it to the frozen snapshot, then runs the same eight-step engine as H2/H4/H6 under both the `capped` and `matched` samplers. This note explains the mechanism, why the interim path exists, the result, and its limits.

## The problem the interim solves

H1 needs an **average** holding time per wallet. The snapshot ships `min_passthrough_sec_usdt` (`h1_pass_15m`), which is the **minimum** single pass-through — a different estimand. Computing the faithful average requires replaying FIFO/proportional inventory from `clean_transactions`, which today lives in the EDA producer (`src/scripts/eda/_shared/hold_time.py`) and is materialized as a local, gitignored parquet by `eda/additional`. The clean long-term home is an ETL L3 column. Until that promotion ships, H1 must not block: it joins the artifact.

The trade-off is explicit. The artifact is **local-only** (`outputs/eda/additional/full/*_s1_hold_time_wallet.parquet`, gitignored) and carries a `manifest.json` with the source `snapshot_id`. `h1/data.py` refuses to run if the artifact's snapshot id does not match the frozen `wallet_features` snapshot, so a stale cache cannot silently mix snapshots. The cost is reproducibility: another machine must first run the EDA hold-time build. The ETL promotion removes that dependency.

## Data path

```
wallet_features.parquet (snapshot, read-only via DuckDB)
        │  wallet_address, cohort, activity_band, has_usdt
        ▼
load_h1_frame() ── inner join on wallet_address ──► hold-time artifact
        │                                  avg_hold_time_prop, min_hold_time_prop
        ▼
h1_pass_avg = avg_hold_time_prop <= 900s
h1_pass_min = min_hold_time_prop <= 900s
        ▼
Sampler (capped | matched) → shared engine (assumptions, omnibus, posthoc, effects, proportions)
```

The join is done with DuckDB over registered frames, not pandas, because the eligible frame is ~300k wallets and `query_full_frame` caps at 100k rows. Only wallet-grain aggregates cross into pandas.

## Design: capped vs matched

- `--sampler capped` (`before_resampling`): raw four-arm contrast on all eligible wallets. Eligible = both USDT directions > 0 (`in_out_vol_ratio_usdt` defined). Eligible frame 300,671 wallets; the primary two-arm contrast uses illicit 13,892 and licit 47,237, and the 3-arm nested-caveat omnibus adds `suspicious` (unlabeled kept separate).
- `--sampler matched` (`after_resampling`): the tripartite matched cohort built by `hypothesis_testing/resampling/` (illicit census + licit 2D CEM on `activity_band × has_usdt` + suspicious whole-seed cluster draw). Analytic frame 29,496 wallets (matched 28,814); illicit 13,892, licit 11,765.

Both use the same runner (`_run_analysis`) and the same injected `Sampler`, matching the H2/H4/H6 pattern. The matched path is **unweighted** for parity with the other hypotheses; CEM weights are recorded in the balance artifacts but not applied to the test. A survey-weighted sensitivity is a documented follow-up, not the default.

## Result (both paths: `contradict`)

The premise is that illicit wallets pass funds through faster. The faithful average says the opposite, and matching does not rescue the MIN proxy.

| Quantity | capped (before) | matched (after) |
| --- | --- | --- |
| Welch F (df2) | 3,129.22 (28,223.4) | 675.84 (22,694.8) |
| p | < 1e-300 | 7.545e-147 |
| ω² | 0.0382 (small) | 0.0265 (small) |
| Cliff's δ [95% CI] | +0.267 [+0.255, +0.284] | +0.164 [+0.146, +0.177] |
| Welch d | +0.505 | +0.329 |
| S1 avg: illicit vs licit | 1,009/13,892 (7.26%) vs 12,528/47,237 (26.52%), RD −19.26pp | 1,009/13,892 (7.26%) vs 2,132/11,765 (18.12%), RD −10.86pp |
| S1 MIN: illicit vs licit | 7,915/13,900 (56.94%) vs 24,565/51,677 (47.54%), RD **+9.41pp** | 7,915/13,900 (56.94%) vs 8,684/11,891 (73.03%), RD **−16.09pp** |
| suspicious ICC (seeds, max cluster) | 0.1014 (10,443; 40,984) | 0.0889 (323; 235) |
| bootstrap illicit − suspicious [95% CI] | −1.024 [−1.194, −0.899] | −1.429 [−1.699, −1.203] |

The sign of Cliff's δ is the tell: **positive δ means illicit holds longer** in the response's natural direction, and the faithful-average pass rate puts licit above illicit on both paths.

## Why the MIN proxy flips on the full frame

The `before_resampling` MIN row is the only cell where illicit "passes" more than licit (+9.41pp). That is an **activity-selection artifact**, not evidence for H1:

- `min_hold_time` is the *best single pass-through* a wallet ever achieved; with more outflows a wallet has more chances to record one ≤15m. Illicit wallets are more active, so MIN is biased toward passing for them.
- Per-wallet `median/min` is ≈12.2 (proportional) for illicit vs 1.0 for licit, and illicit has 45% of wallets with 10–49 outflows vs licit's 5% — the MIN gap is an activity/frequency gap.
- Once activity is matched (`after_resampling`), the MIN row **also** favors licit (RD −16.09pp). The flip disappears; both estimands agree.

Report the average as primary and the MIN as sensitivity; do not let the full-frame MIN flip stand as an H1 result.

## Limits

- The artifact is not yet in `wallet_features`; H1 is not reproducible from the snapshot alone until the ETL L3 promotion + re-export.
- The matched path is unweighted (no CEM/design weights); the balance plot shows the matching quality, but the test itself is a parity-preserving unweighted contrast.
- `avg_hold_time_prop` is equity-weighted proportional inventory; FIFO is retained only as an EDA sensitivity, not a second primary response.
- `suspicious` is seed-clustered and not i.i.d.; it is reported with cluster bootstrap and is descriptive/nested, never pooled with `licit`.

## Verify

```bash
# before_resampling (capped) — needs the local artifact + frozen snapshot
python -m src.scripts.hypothesis_testing.h1.main

# after_resampling (matched) — needs matched_cohort.parquet first
python -m src.scripts.hypothesis_testing.resampling.main
python -m src.scripts.hypothesis_testing.h1.main --matched

# tests
python -m pytest src/scripts/hypothesis_testing/h1/tests/test_h1.py
```

Outputs land in `outputs/hypothesis_testing/{before_resampling,after_resampling}/h1/`; the timestamped `*_verdict.md` is the human-readable summary and the CSV tables hold the exact denominators.
