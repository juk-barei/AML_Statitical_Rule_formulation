# `hypothesis_testing/h4` — H4 TRX Gas Co-Occurrence Pipeline
<!-- Last updated: 2026-12-01 | Edit count: 2 -->

Executes the proportion/hurdle path for `H4` (`S4: Jaccard >= 0.50`, no
continuous mean ANOVA due to `75%–99%` exact zeros), including full-frame
no-dust TRX sensitivity over `clean_transactions.parquet`.

Full-frame binary contrasts (`proportions.csv`, `nodust_sensitivity.csv`) and ICC
come from `TransformedSnapshot`; the conditional positive-Jaccard Cliff's
$\delta$ (`effects_conditional_positive.csv`) draws via `Sampler`
(`H4_POS_JACCARD_REQUEST`) and routes outputs by `sampler.output_stage`.

```bash
.venv/bin/python3 -m unittest src.scripts.hypothesis_testing.h4.tests.test_h4
.venv/bin/python3 -m src.scripts.hypothesis_testing.h4.main --sampler capped
```
