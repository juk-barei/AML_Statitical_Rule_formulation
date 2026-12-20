# Benchmark Report: `capped` vs. `full` Mode

**Recorded Units:** 9

## 1. Executive Overview

| Scope | Capped Time (s) | Full Time (s) | Time Ratio (Full/Capped) | Capped Peak RAM (MB) | Full Peak RAM (MB) | RAM Ratio (Full/Capped) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Total Pipeline** | 208.51 | — | — | 7226.51 | — | — |

## 2. Stage-Level Summary

| Stage | Capped Time (s) | Full Time (s) | Time Ratio | Capped Peak RAM (MB) | Full Peak RAM (MB) | RAM Ratio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| EDA | 109.57 | — | — | 7226.51 | — | — |
| Hypothesis Testing | 40.69 | — | — | 4215.97 | — | — |
| Statistical Learning | 58.25 | — | — | 4343.34 | — | — |

## 3. Subpart-Level Breakdown

| Stage | Subpart | n_jobs (C/F) | Capped Time (s) | Full Time (s) | Time Ratio | Capped Peak RAM (MB) | Full Peak RAM (MB) | Swap Delta (C/F MB) |
| --- | --- | :---: | ---: | ---: | ---: | ---: | ---: | :---: |
| EDA | `univariate` | 1 / — | 23.53 | — | — | 4011.03 | — | 0.00 / — |
| EDA | `bivariate` | 1 / — | 20.50 | — | — | 4389.21 | — | 0.00 / — |
| EDA | `multivariate` | 1 / — | 17.19 | — | — | 3789.50 | — | 0.00 / — |
| EDA | `additional` | 1 / — | 48.35 | — | — | 7226.51 | — | 0.00 / — |
| Hypothesis Testing | `h2` | 1 / — | 12.79 | — | — | 1714.27 | — | 0.00 / — |
| Hypothesis Testing | `h4` | 1 / — | 11.39 | — | — | 4215.97 | — | 0.00 / — |
| Hypothesis Testing | `h6` | 1 / — | 16.50 | — | — | 974.30 | — | 0.00 / — |
| Statistical Learning | `rule_based` | 1 / — | 8.51 | — | — | 4343.34 | — | 0.00 / — |
| Statistical Learning | `ml` | 1 / — | 49.75 | — | — | 4274.40 | — | 0.00 / — |

## 4. Hardware, OS, Swap & RAM Latency Context

| OS | CPU Cores | Total RAM (GB) | Swap Total (MB) | RAM Latency (ns/hop) |
| --- | ---: | ---: | ---: | ---: |
| Linux 6.12.122+deb13-amd64 | 12 | 23.30 | 9009.20 | 130.06 |

**Full Snapshot Wallets (`n_wallets`):** 9,876,867

| Dtype | Columns | Memory (MB) |
| --- | ---: | ---: |
| `VARCHAR` | 18 | 8138.29 |
| `DOUBLE` | 28 | 2109.93 |
| `BIGINT` | 10 | 753.55 |
| `BOOLEAN` | 13 | 122.45 |
| `INTEGER` | 2 | 75.35 |
| `SMALLINT` | 2 | 37.68 |

## 6. When to Use `full` vs. Fall Back to `capped`

* **Use `full` mode when:**
  * Producing final, publication-grade / audit-grade statistics, exact population quantiles, or full-frame ML training.
  * Available physical RAM comfortably exceeds `Full Peak RAM (MB)` without spilling into disk swap (`Swap Delta ≈ 0`).
* **Fall back to `capped` mode when:**
  * Iterating rapidly during development, debugging, or feature experimentation.
  * Running on memory-constrained machines where `full` mode spills into swap or risks OOM.
  * Horvitz-Thompson (HT) weighted stratified estimates are sufficient.
