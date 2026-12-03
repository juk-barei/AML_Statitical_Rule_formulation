# Shared Hypothesis Testing Engine (`hypothesis_testing/shared`)
<!-- Last updated: 2026-12-03 | Edit count: 2 -->

Implements Steps 4–7 of the Lecture 05 ANOVA workflow cleanly across `H2`, `H4`,
and `H6`:
- **Dependence first (`assumptions.py`):** Computes exact full-frame one-way
  random-effects ICC across `primary_seed_address` clusters in DuckDB SQL before
  any i.i.d. test is run, paired with Brown–Forsythe equal-variance tests (conditional
  Welch recommendation label) and Shapiro–Wilk/Anderson–Darling normality checks.
- **Unequal-variance & non-independence discipline (`omnibus.py`, `posthoc.py`):**
  Welch's ANOVA + Games–Howell are primary for continuous mean contrasts (`illicit`
  vs. `licit`); Kruskal–Wallis + Dunn are distributional sensitivities; seed-cluster
  bootstrap (`O(n_clusters)` per draw via per-seed sufficient statistics) handles
  `suspicious` dependence without OOM.
- **Scalable effect sizes (`effects.py`, `proportions.py`):** Cliff's $\delta$
  is computed in $O((n_x + n_y)\log(n_x + n_y))$ via `mannwhitneyu` (recording
  `boot_cap` / `boot_capped` for CI transparency), and rare binary rule passes
  (`H2`, `H4`, `H6`) use exact Fisher + Wilson/Newcombe CIs via `two_proportion_contrast`
  and `frame_proportion_contrast` (`scope="matched"` vs. `scope="full_frame"`).

## Verification

```bash
python -m unittest src.scripts.hypothesis_testing.shared.tests.test_shared_ht
```
