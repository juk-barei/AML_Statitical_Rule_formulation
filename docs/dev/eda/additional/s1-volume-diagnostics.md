# S1 volume diagnostics (`additional/08`–`09`)
<!-- Created: 2026-12-06 | Edit count: 2 -->

## Purpose

Describe S1's USDT flow inputs per cohort before any rule test:

- `in_vol` = `wallet_features.usdt_in_volume`
- `out_vol` = `wallet_features.usdt_out_volume`

The outputs are descriptive diagnostics, not S1 pass/fail verdicts. They are
full-frame and therefore emitted only in `--mode full`.

## NULL semantics

`wallet_features.usdt_in_volume` and `usdt_out_volume` come from
`SUM(amount) FILTER (...)` over valid USDT events. SQL `SUM` over zero rows is
`NULL`, so:

- `NULL` = no valid USDT flow in that direction (no events, or only excluded
  zero/dust/sentinel/above-supply rows);
- `> 0` = positive USDT volume;
- `= 0` = zero rows in the frozen snapshot (verified: `0` for both features).

The ETL deliberately does not coalesce `NULL` to `0`. The diagnostics preserve
that distinction:

- composition reports `n_null`, `n_zero`, `n_positive` separately;
- the positive distribution uses only `> 0` values.

## Figure 08 — composition

`08_s1_volume_composition` is a 1×2 panel of vertical 100% stacked bars:

- x-axis: `illicit`, `suspicious`, `licit`, `unlabeled`;
- bottom segment: `NULL`/no valid USDT flow, grey;
- top segment: positive volume, cohort colour.

This is a within-cohort share: each bar sums to 100%. It answers “how many
wallets have any valid USDT flow?” not “what is the typical volume?”.

## Figure 09 — per-wallet volume by cohort

`09_s1_volume_wallet_rank_curve` is a 2×4 grid: two features × four cohorts.
Only `value > 0` wallets are included. Within each panel the positive wallets
are sorted from smallest to largest volume, so:

- x-axis = wallet percentile within the cohort (`0` = smallest positive volume,
  `100` = largest);
- y-axis = per-wallet USDT volume on a `log10` scale.

This answers “what volume does a wallet in this cohort carry, and how does its
top tail compare?” Zero/no-flow wallets are excluded and represented in
figure 08.

## Lie factor

`_shared/lie_factor.py` implements Tufte's ratio:

```text
Lie Factor = graphic effect / data effect
```

The composition footer and CSV record `lie_factor_bar = 1.00`: vertical bars use
a zero baseline and a linear scale, so bar height is proportional to the data.
The module also exposes geometric-bin and truncated-axis helpers; it is kept for
future diagnostics even though figure 09 now uses a percentile curve.

The helpers are tested with geometric bins, zero-baseline bars, a truncated
axis (`LF > 1`), and linear bins on a log axis (`LF != 1`).

## Outputs

```text
outputs/eda/additional/full/<ts>_<user>_08_s1_volume_composition.png
outputs/eda/additional/full/<user>_08_s1_volume_composition.csv
outputs/eda/additional/full/<ts>_<user>_09_s1_volume_wallet_rank_curve.png
outputs/eda/additional/full/<user>_09_s1_volume_wallet_rank_curve.csv
```

No `capped/` copies: these diagnostics are full-frame.

## Reproduce

```bash
python -m src.scripts.eda.additional.main --mode full
```

The snapshot defaults to `outputs/etl/load/`; pass `--snapshot-dir` to override.

## Limits

- Do not interpret the composition median as a typical volume; more than 50% of
  most cohorts have no valid USDT flow, so the full-cohort median is zero.
- The percentile curve uses positive wallets only, so each cohort is ranked on
  its own positive denominator (`n_pos` in the panel); compare shapes, not raw
  wallet counts, against the composition in figure 08.
- `n_in`/`n_out` count diagnostics are not included: integer counts need a
  discrete binning rule, not the 10% geometric rule.
