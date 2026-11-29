# Exploratory Multivariate Preview Mechanism (`eda/multivariate`)
<!-- Last updated: 2026-11-29 | Edit count: 1 -->

Implements Lecture 02 Step 7 strictly as a non-inferential visual preview over
the deterministic stratified wallet sample (`illicit` census + capped non-illicit
arms). Excludes PCA, LDA, and clustering so Phase-1 inference stays anchored to
the pre-registered H2, H4, and H6 tests.

## Verification

```bash
python -m unittest src.scripts.eda.multivariate.tests.test_eda_multivariate
python -m src.scripts.eda.multivariate.main
```
