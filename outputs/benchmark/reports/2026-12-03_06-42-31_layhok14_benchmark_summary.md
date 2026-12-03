# Benchmark Report: `capped` vs. `full` Mode

**Recorded Units:** 8

## 1. Executive Overview

| Scope | Capped Time (s) | Full Time (s) | Time Ratio (Full/Capped) | Capped Peak RAM (MB) | Full Peak RAM (MB) | RAM Ratio (Full/Capped) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Total Pipeline** | — | 2397.73 | — | — | 12325.29 | — |

## 2. Stage-Level Summary

| Stage | Capped Time (s) | Full Time (s) | Time Ratio | Capped Peak RAM (MB) | Full Peak RAM (MB) | RAM Ratio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| EDA | — | 531.36 | — | — | 6683.04 | — |
| Hypothesis Testing | — | 54.15 | — | — | 4266.08 | — |
| Statistical Learning | — | 1812.21 | — | — | 12325.29 | — |

## 3. Subpart-Level Breakdown

| Stage | Subpart | n_jobs (C/F) | Capped Time (s) | Full Time (s) | Time Ratio | Capped Peak RAM (MB) | Full Peak RAM (MB) | Swap Delta (C/F MB) |
| --- | --- | :---: | ---: | ---: | ---: | ---: | ---: | :---: |
| EDA | `univariate` | — / 1 | — | 87.82 | — | — | 6055.59 | — / 0.00 |
| EDA | `bivariate` | — / 1 | — | 133.72 | — | — | 6683.04 | — / 0.00 |
| EDA | `multivariate` | — / 1 | — | 267.53 | — | — | 6071.11 | — / 0.00 |
| EDA | `additional` | — / 1 | — | 42.30 | — | — | 6320.07 | — / 0.00 |
| Hypothesis Testing | `h2` | — / 1 | — | 25.32 | — | — | 2776.63 | — / 0.00 |
| Hypothesis Testing | `h4` | — / 1 | — | 11.08 | — | — | 4266.08 | — / 0.00 |
| Hypothesis Testing | `h6` | — / 1 | — | 17.75 | — | — | 1204.95 | — / 0.00 |
| Statistical Learning | `rule_based` | — / — | — | — | — | — | — | — / — |
| Statistical Learning | `ml` | — / 1 | — | 1812.21 | — | — | 12325.29 | — / 0.00 |

## 4. Hardware, OS, Swap & RAM Latency Context

| OS | CPU Cores | Total RAM (GB) | Swap Total (MB) | RAM Latency (ns/hop) |
| --- | ---: | ---: | ---: | ---: |
| Linux 6.12.118+deb13-amd64 | 12 | 23.30 | 9009.20 | 100.46 |

## 6. When to Use `full` vs. Fall Back to `capped`

* **Use `full` mode when:**
  * Producing final, publication-grade / audit-grade statistics, exact population quantiles, or full-frame ML training.
  * Available physical RAM comfortably exceeds `Full Peak RAM (MB)` without spilling into disk swap (`Swap Delta ≈ 0`).
* **Fall back to `capped` mode when:**
  * Iterating rapidly during development, debugging, or feature experimentation.
  * Running on memory-constrained machines where `full` mode spills into swap or risks OOM.
  * Horvitz-Thompson (HT) weighted stratified estimates are sufficient.
