# Benchmark Report: `capped` vs. `full` Mode

**Recorded Units:** 8

## 1. Executive Overview

| Scope | Capped Time (s) | Full Time (s) | Time Ratio (Full/Capped) | Capped Peak RAM (MB) | Full Peak RAM (MB) | RAM Ratio (Full/Capped) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Total Pipeline** | — | 2252.21 | — | — | 10605.06 | — |

## 2. Stage-Level Summary

| Stage | Capped Time (s) | Full Time (s) | Time Ratio | Capped Peak RAM (MB) | Full Peak RAM (MB) | RAM Ratio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| EDA | — | 502.41 | — | — | 6679.39 | — |
| Hypothesis Testing | — | 53.75 | — | — | 4259.58 | — |
| Statistical Learning | — | 1696.05 | — | — | 10605.06 | — |

## 3. Subpart-Level Breakdown

| Stage | Subpart | n_jobs (C/F) | Capped Time (s) | Full Time (s) | Time Ratio | Capped Peak RAM (MB) | Full Peak RAM (MB) | Swap Delta (C/F MB) |
| --- | --- | :---: | ---: | ---: | ---: | ---: | ---: | :---: |
| EDA | `univariate` | — / 1 | — | 86.05 | — | — | 6067.51 | — / 0.00 |
| EDA | `bivariate` | — / 1 | — | 120.61 | — | — | 6679.39 | — / -0.25 |
| EDA | `multivariate` | — / 1 | — | 256.08 | — | — | 6074.25 | — / -0.50 |
| EDA | `additional` | — / 1 | — | 39.68 | — | — | 6230.71 | — / -24.53 |
| Hypothesis Testing | `h2` | — / 1 | — | 25.28 | — | — | 2728.58 | — / -0.25 |
| Hypothesis Testing | `h4` | — / 1 | — | 10.40 | — | — | 4259.58 | — / 0.00 |
| Hypothesis Testing | `h6` | — / 1 | — | 18.08 | — | — | 1150.12 | — / -0.25 |
| Statistical Learning | `rule_based` | — / — | — | — | — | — | — | — / — |
| Statistical Learning | `ml` | — / 1 | — | 1696.05 | — | — | 10605.06 | — / -45.78 |

## 4. Hardware, OS, Swap & RAM Latency Context

| OS | CPU Cores | Total RAM (GB) | Swap Total (MB) | RAM Latency (ns/hop) |
| --- | ---: | ---: | ---: | ---: |
| Linux 6.12.118+deb13-amd64 | 12 | 23.30 | 9009.20 | 214.79 |

## 6. When to Use `full` vs. Fall Back to `capped`

* **Use `full` mode when:**
  * Producing final, publication-grade / audit-grade statistics, exact population quantiles, or full-frame ML training.
  * Available physical RAM comfortably exceeds `Full Peak RAM (MB)` without spilling into disk swap (`Swap Delta ≈ 0`).
* **Fall back to `capped` mode when:**
  * Iterating rapidly during development, debugging, or feature experimentation.
  * Running on memory-constrained machines where `full` mode spills into swap or risks OOM.
  * Horvitz-Thompson (HT) weighted stratified estimates are sufficient.
