# Benchmark Report: `capped` vs. `full` Mode

**Recorded Units:** 8

## 1. Executive Overview

| Scope | Capped Time (s) | Full Time (s) | Time Ratio (Full/Capped) | Capped Peak RAM (MB) | Full Peak RAM (MB) | RAM Ratio (Full/Capped) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Total Pipeline** | 171.63 | — | — | 4353.36 | — | — |

## 2. Stage-Level Summary

| Stage | Capped Time (s) | Full Time (s) | Time Ratio | Capped Peak RAM (MB) | Full Peak RAM (MB) | RAM Ratio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| EDA | 91.63 | — | — | 4353.36 | — | — |
| Hypothesis Testing | 36.55 | — | — | 4233.26 | — | — |
| Statistical Learning | 43.45 | — | — | 3103.87 | — | — |

## 3. Subpart-Level Breakdown

| Stage | Subpart | n_jobs (C/F) | Capped Time (s) | Full Time (s) | Time Ratio | Capped Peak RAM (MB) | Full Peak RAM (MB) | Swap Delta (C/F MB) |
| --- | --- | :---: | ---: | ---: | ---: | ---: | ---: | :---: |
| EDA | `univariate` | 10 / — | 22.11 | — | — | 3929.46 | — | 0.00 / — |
| EDA | `bivariate` | 10 / — | 18.79 | — | — | 4353.36 | — | 0.00 / — |
| EDA | `multivariate` | 10 / — | 20.18 | — | — | 3770.32 | — | 0.00 / — |
| EDA | `additional` | 10 / — | 30.56 | — | — | 4277.94 | — | 0.00 / — |
| Hypothesis Testing | `h2` | 10 / — | 10.83 | — | — | 1817.38 | — | 0.00 / — |
| Hypothesis Testing | `h4` | 10 / — | 11.14 | — | — | 4233.26 | — | 0.00 / — |
| Hypothesis Testing | `h6` | 10 / — | 14.58 | — | — | 995.49 | — | 0.00 / — |
| Statistical Learning | `rule_based` | — / — | — | — | — | — | — | — / — |
| Statistical Learning | `ml` | 10 / — | 43.45 | — | — | 3103.87 | — | 0.00 / — |

## 4. Hardware, OS, Swap & RAM Latency Context

| OS | CPU Cores | Total RAM (GB) | Swap Total (MB) | RAM Latency (ns/hop) |
| --- | ---: | ---: | ---: | ---: |
| Linux 6.12.118+deb13-amd64 | 12 | 23.30 | 9009.20 | 100.35 |

## 6. When to Use `full` vs. Fall Back to `capped`

* **Use `full` mode when:**
  * Producing final, publication-grade / audit-grade statistics, exact population quantiles, or full-frame ML training.
  * Available physical RAM comfortably exceeds `Full Peak RAM (MB)` without spilling into disk swap (`Swap Delta ≈ 0`).
* **Fall back to `capped` mode when:**
  * Iterating rapidly during development, debugging, or feature experimentation.
  * Running on memory-constrained machines where `full` mode spills into swap or risks OOM.
  * Horvitz-Thompson (HT) weighted stratified estimates are sufficient.
