# Benchmark Report: `capped` vs. `full` Mode

**Recorded Units:** 18

## 1. Executive Overview

| Scope | Capped Time (s) | Full Time (s) | Time Ratio (Full/Capped) | Capped Peak RAM (MB) | Full Peak RAM (MB) | RAM Ratio (Full/Capped) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Total Pipeline** | 159.03 | 2865.45 | 18.02x | 7143.17 | 7790.31 | 1.09x |

## 2. Stage-Level Summary

| Stage | Capped Time (s) | Full Time (s) | Time Ratio | Capped Peak RAM (MB) | Full Peak RAM (MB) | RAM Ratio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| EDA | 85.82 | 506.10 | 5.90x | 7143.17 | 6693.62 | 0.94x |
| Hypothesis Testing | 34.39 | 55.80 | 1.62x | 4249.55 | 4229.05 | 1.00x |
| Statistical Learning | 38.81 | 2303.55 | 59.35x | 4300.93 | 7790.31 | 1.81x |

## 3. Subpart-Level Breakdown

| Stage | Subpart | n_jobs (C/F) | Capped Time (s) | Full Time (s) | Time Ratio | Capped Peak RAM (MB) | Full Peak RAM (MB) | Swap Delta (C/F MB) |
| --- | --- | :---: | ---: | ---: | ---: | ---: | ---: | :---: |
| EDA | `univariate` | 10 / 10 | 18.80 | 84.66 | 4.50x | 3783.47 | 6031.40 | 0.00 / 0.00 |
| EDA | `bivariate` | 10 / 10 | 16.66 | 122.37 | 7.35x | 4282.35 | 6693.62 | 0.00 / 0.00 |
| EDA | `multivariate` | 10 / 10 | 12.70 | 252.35 | 19.87x | 3605.56 | 6071.76 | 0.00 / 0.00 |
| EDA | `additional` | 10 / 10 | 37.66 | 46.72 | 1.24x | 7143.17 | 6318.52 | 0.00 / 0.00 |
| Hypothesis Testing | `h2` | 10 / 10 | 10.48 | 26.22 | 2.50x | 1776.00 | 2709.49 | 0.00 / 0.00 |
| Hypothesis Testing | `h4` | 10 / 10 | 10.24 | 11.43 | 1.12x | 4249.55 | 4229.05 | 0.00 / 0.00 |
| Hypothesis Testing | `h6` | 10 / 10 | 13.67 | 18.15 | 1.33x | 1008.06 | 1276.64 | 0.00 / 0.00 |
| Statistical Learning | `rule_based` | 10 / 10 | 7.20 | 994.14 | 138.15x | 4300.93 | 7176.33 | 0.00 / 0.00 |
| Statistical Learning | `ml` | 10 / 10 | 31.62 | 1309.41 | 41.42x | 4253.71 | 7790.31 | 0.00 / 3659.40 |

## 4. Hardware, OS, Swap & RAM Latency Context

| OS | CPU Cores | Total RAM (GB) | Swap Total (MB) | RAM Latency (ns/hop) |
| --- | ---: | ---: | ---: | ---: |
| Linux 6.12.118+deb13-amd64 | 12 | 23.30 | 9009.20 | 101.23 |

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
