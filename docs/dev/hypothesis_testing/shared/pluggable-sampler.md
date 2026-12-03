# Pluggable Sampler (`hypothesis_testing/shared/sampling.py`)
<!-- Created: 2026-12-01 | Last updated: 2026-12-01 | Edit count: 1 -->

## Problem

Before this change each runner (`h2/`, `h4/`, `h6/main.py`) called
`sample_wallets_stratified(...)` inside `run_hX_pipeline`. The draw (illicit
census + `max_per_cohort` hashed wallets per other arm) was fused with the
Steps 4–8 test code. A matched evaluation cohort (`after_resampling`) could
only be tested by copying the runner — two copies of the same Welch / Cliff's
δ / verdict knowledge that must change together (Change Acid Test, doc 04).

## Mechanism

```text
CLI (--sampler capped|matched)
        │  builds
        ▼
Sampler(name, output_stage, draw_fn, config)          ← strategy, chosen once
        │  .draw(snapshot, SampleRequest(columns, where_sql, cohorts))
        ▼
WalletSample(wallets, snapshot_id, counts, weights)    ← the only hand-off type
        │
        ▼
run_hX_pipeline(snapshot=..., sampler=..., out_dir)    ← tests whatever it is given
```

- **`SampleRequest`** is what the *runner* knows: response columns, the
  eligibility filter (`elig_h6_all = TRUE AND ...`), and the arms. H6 issues two
  requests (all-tx and OUT-only); H4 issues one (positive Jaccard only). A
  sampler that ignored the request could not serve these, which is why the
  contract is `(snapshot, request) -> WalletSample` and not `snapshot -> sample`.
- **`Sampler`** is what the *CLI* knows: strategy name, the output stage its
  results belong to, and a `config` dict merged into each hypothesis
  `manifest.json` (`sampler`, `output_stage`, `seed`, `max_per_cohort`, ...).
- **Snapshot guard.** `Sampler.draw` raises when `sample.snapshot_id !=
  snapshot.snapshot_id`. Full-frame denominators (pass rates, ICC) are always
  computed on the snapshot; test statistics are computed on the sample. The
  guard is what keeps those two numbers from different frozen exports.
- **Stage routing.** `resolve_sampler_output_dir("h2", sampler)` →
  `outputs/hypothesis_testing/<sampler.output_stage>/h2`. `resolve_ht_output_dir`
  now defaults to `before_resampling`; previously its default was
  `outputs/hypothesis_testing/h2`, outside both stage folders.

## Scenario

```python
snapshot = load_transformed_snapshot(None)                      # phase1_transformed_transform_20261127T224625Z
req = SampleRequest(columns=("log1p_tx_lifetime_days", "primary_seed_address"),
                    where_sql="log1p_tx_lifetime_days IS NOT NULL")
before = capped_sampler(seed=42, max_per_cohort=20_000).draw(snapshot, req)
groups = arm_values(before, "log1p_tx_lifetime_days", ("illicit", "suspicious", "licit"))
# Swap one line for the matched cohort; every line after it is unchanged.
```

## Rejected alternatives

- **`BaseHypothesisRunner` with `use_matched=True`.** A flag that disables
  branches per caller is the wrong abstraction (doc 04 rule 9).
- **Plugin registry / entry points.** Two strategies exist; a dict in each CLI
  is enough (doc 04 rule 6).
- **Sampler returns a pandas frame only.** Loses denominators, weights and the
  snapshot id the guard needs; `WalletSample` already carries them.

## Limits

- `WalletSample.strata_column` is one name. 2D designs encode a composite key
  (`tx_5_19__usdt_true`) rather than widening the type.
- Shared tests are unweighted. Post-stratification weights travel with the
  sample but no weighted Welch / Cliff's δ exists yet.
- Samples stay under `MAX_WALLET_SAMPLE_ROWS = 100_000` (`src/scripts/config.py`).

## Verify

```bash
.venv/bin/python3 -m unittest src.scripts.hypothesis_testing.shared.tests.test_sampling
```
