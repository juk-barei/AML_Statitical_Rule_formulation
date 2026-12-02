# Statistical learning
<!-- Created: 2026-11-30 | Last updated: 2026-12-02 | Edit count: 2 -->

**Status:** Architecture & implementation plan drafted (`layhok/STL-general`); infrastructure phases (`split/`, `features/`) are ready for separate feature branches, while final production `calibration/` remains gated on redesigned `H2`/`H4`/`H6` and teammate `H1`/`H3`/`H5` hypothesis verdicts.

- **Architecture & Plan:** [`docs/dev/statistical_learning/architecture-and-model-plan.md`](../../docs/dev/statistical_learning/architecture-and-model-plan.md)
- **Scaling & Gate Boundary:** [`docs/dev/statistical_learning/train-fold-scaling-and-model-gate.md`](../../docs/dev/statistical_learning/train-fold-scaling-and-model-gate.md)
- **Task Table:** [`main.md`](main.md)
- **Code:** [`src/scripts/statistical_learning/README.md`](../../src/scripts/statistical_learning/README.md)
- **Data:** `outputs/etl/load/phase1_transformed_transform_20261127T224625Z/*__wallet_features.parquet`
- **Upstream tracker:** [`tasks/hypothesis_testing/README.md`](../hypothesis_testing/README.md)
- **Outputs:** `outputs/statistical_learning/`
