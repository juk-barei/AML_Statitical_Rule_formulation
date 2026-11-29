# Step 6 — Post-hoc comparisons

- **Status:** done
- **Blocked by:** [Step 5](../05_omnibus_test/main.md)
- **Blocks:** [Step 7](../07_effect_size/main.md), [Step 8](../08_conclusion/main.md)
- **Updated:** 2026-11-29

## Objective

Identify which group means or distributions differ, with family-wise error control.

**Test path:** Games–Howell follows Welch; Dunn follows Kruskal–Wallis. Only the declared branch runs; see [`../test_paths.md`](../test_paths.md).

## Resources / context

- `outputs/hypothesis_testing/shared/omnibus.csv`
- `docs/context/test_plan.md`
- statsmodels/SciPy post-hoc docs

## Files

| Action | Path | Purpose |
| --- | --- | --- |
| create | `outputs/hypothesis_testing/shared/posthoc.csv` | pairwise results |
| update | `docs/context/test_plan.md` | post-hoc record |

## Implementation points

- Control family-wise error.
- Report each pair with CI.
- Separate Welch and KW paths.

## Hypothesis trackers

| Hypothesis | Tracker | Status | Focus |
| --- | --- | --- | --- |
| H2 | [`H2.md`](../H2.md) | todo | lifetime + burst |
| H4 | [`H4.md`](../H4.md) | blocked | Jaccard + coverage |
| H6 | [`H6.md`](../H6.md) | todo | CV + direction |

`H1`, `H3`, `H5` are deferred and have no tracker; see [`../DEFERRED.md`](../DEFERRED.md).

## Shared tasks

| File | Status | Blocked by | Output |
| --- | --- | --- | --- |
| [`../../_archive/hypothesis_testing/06_posthoc/01_games_howell.md`](../../_archive/hypothesis_testing/06_posthoc/01_games_howell.md) | done | Step 5 Welch | pairwise table |
| [`../../_archive/hypothesis_testing/06_posthoc/02_dunn.md`](../../_archive/hypothesis_testing/06_posthoc/02_dunn.md) | done | Step 5 KW | pairwise table |
| [`../../_archive/hypothesis_testing/06_posthoc/03_pairwise_effect_cis.md`](../../_archive/hypothesis_testing/06_posthoc/03_pairwise_effect_cis.md) | done | Step 5 | effect + CI table |
| [`../../_archive/hypothesis_testing/06_posthoc/04_multiplicity_control.md`](../../_archive/hypothesis_testing/06_posthoc/04_multiplicity_control.md) | done | — | correction policy |
