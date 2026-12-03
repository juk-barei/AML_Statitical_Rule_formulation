# Benchmark Report: `capped` vs. `full` Mode

**Recorded Units:** 18

## 1. Executive Overview

| Scope | Capped Time (s) | Full Time (s) | Time Ratio (Full/Capped) | Capped Peak RAM (MB) | Full Peak RAM (MB) | RAM Ratio (Full/Capped) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Total Pipeline** | 186.84 | 2865.45 | 15.34x | 4372.54 | 7790.31 | 1.78x |

## 2. Stage-Level Summary

| Stage | Capped Time (s) | Full Time (s) | Time Ratio | Capped Peak RAM (MB) | Full Peak RAM (MB) | RAM Ratio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| EDA | 90.98 | 506.10 | 5.56x | 4372.54 | 6693.62 | 1.53x |
| Hypothesis Testing | 36.09 | 55.80 | 1.55x | 4235.99 | 4229.05 | 1.00x |
| Statistical Learning | 59.78 | 2303.55 | 38.54x | 3113.19 | 7790.31 | 2.50x |

## 3. Subpart-Level Breakdown

| Stage | Subpart | n_jobs (C/F) | Capped Time (s) | Full Time (s) | Time Ratio | Capped Peak RAM (MB) | Full Peak RAM (MB) | Swap Delta (C/F MB) |
| --- | --- | :---: | ---: | ---: | ---: | ---: | ---: | :---: |
| EDA | `univariate` | 12 / 10 | 23.89 | 84.66 | 3.54x | 4078.86 | 6031.40 | -2.00 / 0.00 |
| EDA | `bivariate` | 12 / 10 | 18.44 | 122.37 | 6.64x | 4372.54 | 6693.62 | 0.00 / 0.00 |
| EDA | `multivariate` | 12 / 10 | 18.93 | 252.35 | 13.33x | 3702.62 | 6071.76 | 0.00 / 0.00 |
| EDA | `additional` | 12 / 10 | 29.73 | 46.72 | 1.57x | 4280.87 | 6318.52 | 0.00 / 0.00 |
| Hypothesis Testing | `h2` | 12 / 10 | 11.04 | 26.22 | 2.37x | 1801.39 | 2709.49 | 0.00 / 0.00 |
| Hypothesis Testing | `h4` | 12 / 10 | 10.64 | 11.43 | 1.08x | 4235.99 | 4229.05 | 0.00 / 0.00 |
| Hypothesis Testing | `h6` | 12 / 10 | 14.41 | 18.15 | 1.26x | 949.90 | 1276.64 | -2.00 / 0.00 |
| Statistical Learning | `rule_based` | 12 / 10 | 15.47 | 994.14 | 64.27x | 2168.07 | 7176.33 | 0.00 / 0.00 |
| Statistical Learning | `ml` | 12 / 10 | 44.31 | 1309.41 | 29.55x | 3113.19 | 7790.31 | -18.50 / 3659.40 |

## 4. Hardware, OS, Swap & RAM Latency Context

| OS | CPU Cores | Total RAM (GB) | Swap Total (MB) | RAM Latency (ns/hop) |
| --- | ---: | ---: | ---: | ---: |
| Linux 6.12.118+deb13-amd64 | 12 | 23.30 | 9009.20 | 125.02 |

## 5. CPU Parallelism Comparison (`stl`)

| Subpart | Mode | `n_jobs` | Wall Time (s) | CPU Time (s) | Peak RSS (MB) | Child Peak RSS (MB) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `ml` | `capped` | 12 | 44.31 | 131.51 | 3113.19 | 0.00 |
| `ml` | `full` | 10 | 1309.41 | 1053.16 | 7790.31 | 0.00 |
| `rule_based` | `capped` | 12 | 15.47 | 55.30 | 2168.07 | 0.00 |
| `rule_based` | `full` | 10 | 994.14 | 1232.97 | 7176.33 | 0.00 |

## 6. When to Use `full` vs. Fall Back to `capped`

* **Use `full` mode when:**
  * Producing final, publication-grade / audit-grade statistics, exact population quantiles, or full-frame ML training.
  * Available physical RAM comfortably exceeds `Full Peak RAM (MB)` without spilling into disk swap (`Swap Delta ≈ 0`).
* **Fall back to `capped` mode when:**
  * Iterating rapidly during development, debugging, or feature experimentation.
  * Running on memory-constrained machines where `full` mode spills into swap or risks OOM.
  * Horvitz-Thompson (HT) weighted stratified estimates are sufficient.
