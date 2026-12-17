# H5 Graph Audit — Seed Holdout & Licit Specificity
<!-- Created: 2026-12-13 | Edit count: 1 -->

- **Snapshot:** `phase1_transformed_transform_20261127T224625Z`; edges from `clean_transactions` (`is_valid_for_features`, no self-loops; no_dust=False).
- **Graph:** `19,313,582` distinct directed edges; undirected BFS depth <= `4`.
- **Seed split:** illicit seeds A `8,654` / B `8,392` (deterministic hash, seed=42); BFS from **A only** for the holdout test.
- **Specificity (all seeds = A ∪ B), reachable within k hops:**

| k | licit | suspicious |
| ---: | ---: | ---: |
| 1 | 0.154% | 22.766% |
| 2 | 21.829% | 68.837% |
| 3 | 92.164% | 99.071% |
| 4 | 99.535% | 99.120% |

- **Seed-holdout (BFS from A only):** held-out illicit B vs licit sample, RD = `P(d<=k|B) - P(d<=k|licit)`:

| k | B rate | licit rate | RD (Newcombe 95% CI) | Fisher p |
| ---: | ---: | ---: | --- | ---: |
| 1 | 36.535% | 0.088% | +36.447pp [+35.423, +37.483] | 0.00e+00 |
| 2 | 94.685% | 13.512% | +81.173pp [+80.629, +81.679] | 0.00e+00 |
| 3 | 95.257% | 85.609% | +9.648pp [+9.126, +10.135] | 4.96e-170 |
| 4 | 95.531% | 99.448% | -3.917pp [-4.382, -3.492] | 3.45e-169 |

- **Seed-holdout at k=4 (primary), cluster bootstrap by nearest A seed:** RD = `-3.917pp` (bootstrap 95% CI `[-12.512, +0.000]`, `p_boot = 0.1856`).
- **Reading:** proximity is highly specific at **1–2 hops** (held-out illicit ≈94.7% vs licit ≈13.5% at k=2), but the graph **saturates by 4 hops** (licit ≈99.5%), so the rule's `d<=4` cap is **non-specific**; `d<=2` is the usable band.
- **Status:** **`descriptive`** — a graph audit of proximity, not a validation of the S5 score on licit (licit remains unscored).
