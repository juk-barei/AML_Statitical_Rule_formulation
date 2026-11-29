# `hypothesis_testing/h4` — H4 TRX Gas Co-Occurrence Pipeline
<!-- Last updated: 2026-11-29 | Edit count: 1 -->

Executes the proportion/hurdle path for `H4` (`S4: Jaccard >= 0.50`, no
continuous mean ANOVA due to `75%–99%` exact zeros), including full-frame
no-dust TRX sensitivity over `clean_transactions.parquet`.

```bash
python -m unittest src.scripts.hypothesis_testing.h4.tests.test_h4
python -m src.scripts.hypothesis_testing.h4.main
```
