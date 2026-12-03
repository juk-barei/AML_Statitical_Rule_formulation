# Benchmark Report: `capped` vs. `full` Mode

**Recorded Units:** 9

## 1. Executive Overview

| Scope | Capped Time (s) | Full Time (s) | Time Ratio (Full/Capped) | Capped Peak RAM (MB) | Full Peak RAM (MB) | RAM Ratio (Full/Capped) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Total Pipeline** | 186.84 | — | — | 4372.54 | — | — |

## 2. Stage-Level Summary

| Stage | Capped Time (s) | Full Time (s) | Time Ratio | Capped Peak RAM (MB) | Full Peak RAM (MB) | RAM Ratio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| EDA | 90.98 | — | — | 4372.54 | — | — |
| Hypothesis Testing | 36.09 | — | — | 4235.99 | — | — |
| Statistical Learning | 59.78 | — | — | 3113.19 | — | — |

## 3. Subpart-Level Breakdown

| Stage | Subpart | n_jobs (C/F) | Capped Time (s) | Full Time (s) | Time Ratio | Capped Peak RAM (MB) | Full Peak RAM (MB) | Swap Delta (C/F MB) |
| --- | --- | :---: | ---: | ---: | ---: | ---: | ---: | :---: |
| EDA | `univariate` | 12 / — | 23.89 | — | — | 4078.86 | — | -2.00 / — |
| EDA | `bivariate` | 12 / — | 18.44 | — | — | 4372.54 | — | 0.00 / — |
| EDA | `multivariate` | 12 / — | 18.93 | — | — | 3702.62 | — | 0.00 / — |
| EDA | `additional` | 12 / — | 29.73 | — | — | 4280.87 | — | 0.00 / — |
| Hypothesis Testing | `h2` | 12 / — | 11.04 | — | — | 1801.39 | — | 0.00 / — |
| Hypothesis Testing | `h4` | 12 / — | 10.64 | — | — | 4235.99 | — | 0.00 / — |
| Hypothesis Testing | `h6` | 12 / — | 14.41 | — | — | 949.90 | — | -2.00 / — |
| Statistical Learning | `rule_based` | 12 / — | 15.47 | — | — | 2168.07 | — | 0.00 / — |
| Statistical Learning | `ml` | 12 / — | 44.31 | — | — | 3113.19 | — | -18.50 / — |

## 4. Hardware, OS, Swap & RAM Latency Context

| OS | CPU Cores | Total RAM (GB) | Swap Total (MB) | RAM Latency (ns/hop) |
| --- | ---: | ---: | ---: | ---: |
| Linux 6.12.118+deb13-amd64 | 12 | 23.30 | 9009.20 | 178.50 |

## 6. When to Use `full` vs. Fall Back to `capped`

* **Use `full` mode when:**
  * Producing final, publication-grade / audit-grade statistics, exact population quantiles, or full-frame ML training.
  * Available physical RAM comfortably exceeds `Full Peak RAM (MB)` without spilling into disk swap (`Swap Delta ≈ 0`).
* **Fall back to `capped` mode when:**
  * Iterating rapidly during development, debugging, or feature experimentation.
  * Running on memory-constrained machines where `full` mode spills into swap or risks OOM.
  * Horvitz-Thompson (HT) weighted stratified estimates are sufficient.
