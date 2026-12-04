# Benchmark Report: `capped` vs. `full` Mode

**Recorded Units:** 9

## 1. Executive Overview

| Scope | Capped Time (s) | Full Time (s) | Time Ratio (Full/Capped) | Capped Peak RAM (MB) | Full Peak RAM (MB) | RAM Ratio (Full/Capped) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Total Pipeline** | 159.03 | — | — | 7143.17 | — | — |

## 2. Stage-Level Summary

| Stage | Capped Time (s) | Full Time (s) | Time Ratio | Capped Peak RAM (MB) | Full Peak RAM (MB) | RAM Ratio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| EDA | 85.82 | — | — | 7143.17 | — | — |
| Hypothesis Testing | 34.39 | — | — | 4249.55 | — | — |
| Statistical Learning | 38.81 | — | — | 4300.93 | — | — |

## 3. Subpart-Level Breakdown

| Stage | Subpart | n_jobs (C/F) | Capped Time (s) | Full Time (s) | Time Ratio | Capped Peak RAM (MB) | Full Peak RAM (MB) | Swap Delta (C/F MB) |
| --- | --- | :---: | ---: | ---: | ---: | ---: | ---: | :---: |
| EDA | `univariate` | 10 / — | 18.80 | — | — | 3783.47 | — | 0.00 / — |
| EDA | `bivariate` | 10 / — | 16.66 | — | — | 4282.35 | — | 0.00 / — |
| EDA | `multivariate` | 10 / — | 12.70 | — | — | 3605.56 | — | 0.00 / — |
| EDA | `additional` | 10 / — | 37.66 | — | — | 7143.17 | — | 0.00 / — |
| Hypothesis Testing | `h2` | 10 / — | 10.48 | — | — | 1776.00 | — | 0.00 / — |
| Hypothesis Testing | `h4` | 10 / — | 10.24 | — | — | 4249.55 | — | 0.00 / — |
| Hypothesis Testing | `h6` | 10 / — | 13.67 | — | — | 1008.06 | — | 0.00 / — |
| Statistical Learning | `rule_based` | 10 / — | 7.20 | — | — | 4300.93 | — | 0.00 / — |
| Statistical Learning | `ml` | 10 / — | 31.62 | — | — | 4253.71 | — | 0.00 / — |

## 4. Hardware, OS, Swap & RAM Latency Context

| OS | CPU Cores | Total RAM (GB) | Swap Total (MB) | RAM Latency (ns/hop) |
| --- | ---: | ---: | ---: | ---: |
| Linux 6.12.118+deb13-amd64 | 12 | 23.30 | 9009.20 | 99.08 |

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
