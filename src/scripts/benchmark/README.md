# Benchmark Suite (`capped` vs. `full` & CPU Parallelism)

Measures wall-clock time, CPU time (`user + sys`), peak RSS (RAM), child-process peak RSS, swap usage/delta (memory beyond physical RAM), RAM random-access latency, OS/hardware context, and snapshot memory by `dtype` across pipeline stages and subparts.

## Output Layout (Timestamped, Non-Overwriting)

Every run writes to `outputs/benchmark/` organized by artifact type with matching `<timestamp>` IDs (`YYYYMMDD_HHMMSS`):

* `records/benchmark_records_<timestamp>.json` — Raw per-subpart measurements (flushed after each subpart for resumability).
* `tables/benchmark_breakdown_<timestamp>.csv` — Flat overview, stage, and subpart comparison table.
* `reports/benchmark_summary_<timestamp>.md` — Executive overview, stage/subpart breakdown, OS/hardware/swap/RAM-latency/dtype tables, and `full` vs. `capped` decision guide.
* `plots/benchmark_overview_<timestamp>.png` — Stage-level Time & Peak RAM comparison.
* `plots/benchmark_breakdown_<timestamp>.png` — Subpart-level Time & Peak RAM comparison.
* `plots/benchmark_parallelism_<timestamp>.png` — Scaling plot across `n_jobs` values (generated when multiple `n_jobs` settings are present).

## Usage

Run from `dev/data_analysis/`:

```bash
# 1. Via root main.py (--benchmark_report defaults to True):
.venv/bin/python3 main.py --mode capped
.venv/bin/python3 main.py --mode full --n-jobs max

# 2. Standalone benchmark (both capped and full):
.venv/bin/python3 -m src.scripts.benchmark.main --n-jobs 1
.venv/bin/python3 -m src.scripts.benchmark.main --stages stl --stl-mode ml --n-jobs max
.venv/bin/python3 -m src.scripts.benchmark.main --stages stl --stl-mode ml --n-jobs max --no-cpu-margin

# 3. Resume an interrupted run:
.venv/bin/python3 -m src.scripts.benchmark.main --resume outputs/benchmark/records/benchmark_records_<ts>.json

# 4. Compare saved runs (defaults to latest capped vs latest full if no files are passed):
.venv/bin/python3 -m src.scripts.benchmark.main --compare

# Or pass specific record files (e.g. capped vs capped, full vs full, or different OS/devices):
.venv/bin/python3 -m src.scripts.benchmark.main --compare \
  outputs/benchmark/records/benchmark_records_<ts1>.json \
  outputs/benchmark/records/benchmark_records_<ts2>.json
```

## Key Flags

* `--n-jobs {1, N, max}` (default `1`): CPU worker count for parallelizable stages (`stl:ml` CV folds). Rejects `<= 0` or `> os.cpu_count()`. When `max` is used, reserves 2 cores (minimum 1) by default to prevent UI/laptop freezes.
* `--no-cpu-margin`: Disables the 2-core safety margin when `--n-jobs max` is set.
* `--compare [FILE ...]`: Compares benchmark record JSON files (defaults to the most recent `capped` and `full` record files in `outputs/benchmark/records/` if no files are passed).
* `--stl-mode {ml, rule_based, both}` (default `ml`): Selects which Statistical Learning sub-stages to run (`rule_based` raises `NotImplementedError` until `rule_based/main.py` is implemented).

## Future Roadmap: GPU Acceleration & Comparison

Currently `stl:ml` uses a custom NumPy/SciPy `WeightedLogisticRegression` + `WeightedGBDT` running on CPU. When GPU-accelerated solvers (e.g., PyTorch, XGBoost/LightGBM with `device="cuda"`) are added:
* Add a `--device {cpu, gpu}` flag to `ml/main.py`, `worker.py`, and `benchmark/main.py`.
* Record `device` and GPU VRAM peak (`torch.cuda.max_memory_allocated()` / `nvidia-smi`) alongside `peak_rss_mb` so `--compare` can plot CPU (`n_jobs=1` / `max`) vs. GPU side-by-side.
