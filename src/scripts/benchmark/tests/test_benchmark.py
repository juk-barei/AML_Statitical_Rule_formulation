"""Unit tests for the resumable, timestamped benchmark suite."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.scripts.benchmark.main import load_records, run_benchmark
from src.scripts.benchmark.system_metrics import resolve_n_jobs


def _fake_worker(
    *,
    stage: str,
    subpart: str,
    mode: str,
    snapshot_dir: Path | None,
    pipeline_output_dir: Path | None,
    seed: int,
    n_boot: int,
    n_jobs: int,
    overwrite: bool = False,
    quiet: bool,
) -> dict[str, object]:
    mult = 3.0 if mode == "full" else 1.0
    speedup = 1.0 / max(1, n_jobs)
    return {
        "stage": stage,
        "subpart": subpart,
        "mode": mode,
        "n_jobs": n_jobs,
        "wall_time_s": round(1.5 * mult * speedup, 4),
        "cpu_time_s": round(1.4 * mult, 4),
        "peak_rss_mb": 120.0 * mult,
        "child_peak_rss_mb": 80.0 * n_jobs if n_jobs > 1 else 0.0,
        "peak_heap_mb": 40.0 * mult,
        "swap_used_mb": 0.0,
        "swap_delta_mb": 0.0,
        "os": "Linux",
        "os_release": "6.x",
        "cpu_count": 8,
        "total_ram_gb": 16.0,
        "status": "ok",
        "recorded_at": "2026-12-03T00:00:00+00:00",
    }


class TestBenchmark(unittest.TestCase):
    def test_resolve_n_jobs_validation_and_margin(self) -> None:
        avail = os.cpu_count() or 1
        self.assertEqual(resolve_n_jobs("1"), 1)
        self.assertEqual(resolve_n_jobs(1), 1)
        expected_margin = max(1, avail - 2)
        self.assertEqual(resolve_n_jobs("max", no_cpu_margin=False), expected_margin)
        self.assertEqual(resolve_n_jobs("max", no_cpu_margin=True), avail)
        with self.assertRaises(ValueError):
            resolve_n_jobs("0")
        with self.assertRaises(ValueError):
            resolve_n_jobs("-2")
        with self.assertRaises(ValueError):
            resolve_n_jobs(str(avail + 1))

    def test_timestamped_organized_outputs_resume_and_compare(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bench_dir = Path(tmp) / "benchmark"

            # 1. Partial run: EDA capped with n_jobs=1
            with patch("src.scripts.benchmark.main._run_worker_subprocess", side_effect=_fake_worker) as mock_w:
                with patch("src.scripts.benchmark.main._new_run_id", return_value="2026-12-03_00-00-01"):
                    run_benchmark(
                        stages=("eda",),
                        modes=("capped",),
                        n_jobs=1,
                        benchmark_dir=bench_dir,
                        quiet=True,
                    )
                    self.assertEqual(mock_w.call_count, 4)

            from src.scripts.output_utils import get_username

            user = get_username()
            record_files = sorted((bench_dir / "records").glob(f"*_{user}_benchmark_records.json"))
            self.assertEqual(len(record_files), 1)
            self.assertTrue((bench_dir / "tables" / f"{user}_benchmark_breakdown.csv").exists())
            self.assertEqual(len(list((bench_dir / "reports").glob(f"*_{user}_benchmark_summary.md"))), 1)
            # Standalone single-mode runs do not emit paired overview/breakdown plots
            self.assertEqual(len(list((bench_dir / "plots").glob(f"*_{user}_benchmark_overview.png"))), 0)
            self.assertEqual(len(list((bench_dir / "plots").glob(f"*_{user}_benchmark_breakdown.png"))), 0)

            # 2. Resume that record file with all stages & modes
            with patch("src.scripts.benchmark.main._run_worker_subprocess", side_effect=_fake_worker) as mock_w:
                run_benchmark(
                    stages=("eda", "ht", "stl"),
                    modes=("capped", "full"),
                    stl_mode="ml",
                    n_jobs=1,
                    benchmark_dir=bench_dir,
                    resume_path=record_files[0],
                    quiet=True,
                )
                # (4 + 3 + 1) * 2 = 16; 4 already done -> 12 new
                self.assertEqual(mock_w.call_count, 12)

            self.assertEqual(len(load_records(record_files[0])), 16)

            # 3. Second run with n_jobs=2 on stl (if >=2 cores available, else 1)
            jobs_2 = 2 if (os.cpu_count() or 1) >= 2 else 1
            with patch("src.scripts.benchmark.main._run_worker_subprocess", side_effect=_fake_worker):
                with patch("src.scripts.benchmark.main._new_run_id", return_value="2026-12-03_00-00-02"):
                    run_benchmark(
                        stages=("stl",),
                        modes=("capped", "full"),
                        stl_mode="ml",
                        n_jobs=jobs_2,
                        benchmark_dir=bench_dir,
                        quiet=True,
                    )

            all_records = sorted((bench_dir / "records").glob(f"*_{user}_benchmark_records.json"))
            self.assertEqual(len(all_records), 2)

            # 4. Compare both record files -> should produce comparison report + parallelism plot if jobs_2 > 1
            with patch("src.scripts.benchmark.main._new_run_id", return_value="2026-12-03_00-00-03"):
                run_benchmark(
                    benchmark_dir=bench_dir,
                    compare_paths=all_records,
                    quiet=True,
                )
            cmp_md = bench_dir / "reports" / f"2026-12-03_00-00-03_{user}_benchmark_summary_compare.md"
            self.assertTrue(cmp_md.exists())
            if jobs_2 > 1:
                self.assertIn("CPU Parallelism Comparison", cmp_md.read_text(encoding="utf-8"))
                self.assertTrue(
                    (bench_dir / "plots" / f"2026-12-03_00-00-03_{user}_benchmark_parallelism_compare.png").exists()
                )

            # 5. Auto-compare (empty compare_paths) finds *_benchmark_records.json files
            with patch("src.scripts.benchmark.main._new_run_id", return_value="2026-12-03_00-00-04"):
                auto_recs = run_benchmark(
                    benchmark_dir=bench_dir,
                    compare_paths=[],
                    quiet=True,
                )
            self.assertTrue(len(auto_recs) > 0)
            self.assertTrue(
                (bench_dir / "reports" / f"2026-12-03_00-00-04_{user}_benchmark_summary_compare.md").exists()
            )

            # 6. Missing explicit compare path raises FileNotFoundError instead of empty plot
            with self.assertRaises(FileNotFoundError):
                run_benchmark(
                    benchmark_dir=bench_dir,
                    compare_paths=[bench_dir / "records" / "does_not_exist.json"],
                    quiet=True,
                )

    def test_quiet_raises_on_worker_failure_and_preserves_skipped_plots(self) -> None:
        from src.scripts.benchmark import worker as bench_worker
        from src.scripts.output_utils import get_username

        with tempfile.TemporaryDirectory() as tmp:
            bench_dir = Path(tmp) / "benchmark"
            user = get_username()
            # Pre-seed an overview plot; single-mode run with overwrite=True must NOT delete it
            plots_dir = bench_dir / "plots"
            plots_dir.mkdir(parents=True, exist_ok=True)
            keep_png = plots_dir / f"2026-12-03_00-00-00_{user}_benchmark_overview.png"
            keep_png.write_bytes(b"png")

            with patch("src.scripts.benchmark.main._run_worker_subprocess", side_effect=_fake_worker) as mock_w:
                run_benchmark(
                    stages=("stl",),
                    modes=("capped",),
                    stl_mode="ml",
                    n_jobs=1,
                    benchmark_dir=bench_dir,
                    overwrite=True,
                    quiet=True,
                )
            self.assertEqual(mock_w.call_args.kwargs["overwrite"], True)
            self.assertTrue(keep_png.exists())

            # Failed worker must raise even when quiet=True
            failed_payload = {
                "stage": "stl",
                "subpart": "ml",
                "mode": "capped",
                "n_jobs": 1,
                "status": "failed",
                "returncode": 1,
                "error": "boom",
            }
            with patch("src.scripts.benchmark.main._run_worker_subprocess", return_value=failed_payload):
                with self.assertRaises(RuntimeError):
                    run_benchmark(
                        stages=("stl",),
                        modes=("capped",),
                        stl_mode="ml",
                        n_jobs=1,
                        benchmark_dir=Path(tmp) / "benchmark_fail",
                        quiet=True,
                    )

            # Worker STL routing separates ml and rule_based subdirs
            out_root = Path(tmp) / "pipe_out"
            with (
                patch.object(bench_worker, "run_statistical_learning", return_value={}) as m_ml,
                patch("src.scripts.statistical_learning.rule_based.main.run_rule_based", return_value={}) as m_rb,
            ):
                bench_worker._run_unit(
                    stage="stl", subpart="ml", mode="capped", snapshot_dir=None, output_dir=out_root, seed=42, n_boot=10, n_jobs=1, verbose=False
                )
                bench_worker._run_unit(
                    stage="stl", subpart="rule_based", mode="capped", snapshot_dir=None, output_dir=out_root, seed=42, n_boot=10, n_jobs=1, verbose=False
                )
            self.assertEqual(m_ml.call_args.kwargs["output_base_dir"], out_root / "statistical_learning" / "ml")
            self.assertEqual(m_rb.call_args.kwargs["output_base_dir"], out_root / "statistical_learning" / "rule_based")


if __name__ == "__main__":
    unittest.main()
