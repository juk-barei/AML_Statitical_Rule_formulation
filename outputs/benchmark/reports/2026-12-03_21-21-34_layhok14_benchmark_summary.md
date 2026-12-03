# Benchmark Report: `capped` vs. `full` Mode

**Recorded Units:** 9

## 1. Executive Overview

| Scope | Capped Time (s) | Full Time (s) | Time Ratio (Full/Capped) | Capped Peak RAM (MB) | Full Peak RAM (MB) | RAM Ratio (Full/Capped) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Total Pipeline** | 192.11 | — | — | 4410.18 | — | — |

## 2. Stage-Level Summary

| Stage | Capped Time (s) | Full Time (s) | Time Ratio | Capped Peak RAM (MB) | Full Peak RAM (MB) | RAM Ratio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| EDA | 83.89 | — | — | 4410.18 | — | — |
| Hypothesis Testing | 35.12 | — | — | 4257.25 | — | — |
| Statistical Learning | 73.09 | — | — | 3711.00 | — | — |

## 3. Subpart-Level Breakdown

| Stage | Subpart | n_jobs (C/F) | Capped Time (s) | Full Time (s) | Time Ratio | Capped Peak RAM (MB) | Full Peak RAM (MB) | Swap Delta (C/F MB) |
| --- | --- | :---: | ---: | ---: | ---: | ---: | ---: | :---: |
| EDA | `univariate` | 12 / — | 19.93 | — | — | 3753.55 | — | 0.00 / — |
| EDA | `bivariate` | 12 / — | 17.98 | — | — | 4410.18 | — | 0.00 / — |
| EDA | `multivariate` | 12 / — | 17.83 | — | — | 3719.08 | — | 0.00 / — |
| EDA | `additional` | 12 / — | 28.15 | — | — | 4305.14 | — | 0.00 / — |
| Hypothesis Testing | `h2` | 12 / — | 10.95 | — | — | 1765.14 | — | 0.00 / — |
| Hypothesis Testing | `h4` | 12 / — | 10.41 | — | — | 4257.25 | — | 0.00 / — |
| Hypothesis Testing | `h6` | 12 / — | 13.76 | — | — | 945.52 | — | 0.00 / — |
| Statistical Learning | `rule_based` | 12 / — | 15.26 | — | — | 2463.91 | — | -0.75 / — |
| Statistical Learning | `ml` | 12 / — | 57.83 | — | — | 3711.00 | — | -1.00 / — |

## 4. Hardware, OS, Swap & RAM Latency Context

| OS | CPU Cores | Total RAM (GB) | Swap Total (MB) | RAM Latency (ns/hop) |
| --- | ---: | ---: | ---: | ---: |
| Linux 6.12.118+deb13-amd64 | 12 | 23.30 | 9009.20 | 124.00 |

## 6. When to Use `full` vs. Fall Back to `capped`

* **Use `full` mode when:**
  * Producing final, publication-grade / audit-grade statistics, exact population quantiles, or full-frame ML training.
  * Available physical RAM comfortably exceeds `Full Peak RAM (MB)` without spilling into disk swap (`Swap Delta ≈ 0`).
* **Fall back to `capped` mode when:**
  * Iterating rapidly during development, debugging, or feature experimentation.
  * Running on memory-constrained machines where `full` mode spills into swap or risks OOM.
  * Horvitz-Thompson (HT) weighted stratified estimates are sufficient.
