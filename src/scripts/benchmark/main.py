"""Resumable, timestamped benchmark orchestrator comparing ``capped`` vs. ``full`` & parallelism."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.scripts.benchmark.report import STAGE_SUBPARTS, generate_reports, record_key
from src.scripts.benchmark.system_metrics import RESULT_PREFIX, collect_environment_metadata, resolve_n_jobs
from src.scripts.output_utils import get_artifact_output_path, get_timestamp_str

DEFAULT_BENCHMARK_DIR = Path(__file__).resolve().parents[3] / "outputs" / "benchmark"
VALID_STL_MODES: tuple[str, ...] = ("ml", "rule_based", "both")


def _new_run_id() -> str:
    return get_timestamp_str()


def load_records(records_path: Path) -> dict[str, dict[str, Any]]:
    if not records_path.exists():
        return {}
    data = json.loads(records_path.read_text(encoding="utf-8"))
    return dict(data)


def save_records(records_path: Path, records: dict[str, dict[str, Any]]) -> None:
    records_path.parent.mkdir(parents=True, exist_ok=True)
    records_path.write_text(json.dumps(records, indent=2, sort_keys=True), encoding="utf-8")


def _subparts_for_stage(stage: str, stl_mode: str) -> tuple[str, ...]:
    if stage != "stl":
        return STAGE_SUBPARTS[stage]
    if stl_mode == "ml":
        return ("ml",)
    if stl_mode == "rule_based":
        return ("rule_based",)
    if stl_mode == "both":
        return ("rule_based", "ml")
    raise ValueError(f"stl_mode must be one of {VALID_STL_MODES}, got {stl_mode!r}")


def _run_worker_subprocess(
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
) -> dict[str, Any]:
    cmd = [
        sys.executable,
        "-m",
        "src.scripts.benchmark.worker",
        "--stage",
        stage,
        "--subpart",
        subpart,
        "--mode",
        mode,
        "--seed",
        str(seed),
        "--n-boot",
        str(n_boot),
        "--n-jobs",
        str(n_jobs),
    ]
    if overwrite:
        cmd.extend(["--overwrite", "True"])
    if snapshot_dir is not None:
        cmd.extend(["--snapshot-dir", str(snapshot_dir)])
    if pipeline_output_dir is not None:
        cmd.extend(["--output-dir", str(pipeline_output_dir)])
    if quiet:
        cmd.append("--quiet")

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    captured_lines: list[str] = []
    result_payload: dict[str, Any] | None = None
    assert proc.stdout is not None
    for line in proc.stdout:
        stripped = line.rstrip("\n")
        if stripped.startswith(RESULT_PREFIX):
            result_payload = json.loads(stripped[len(RESULT_PREFIX) :])
        else:
            captured_lines.append(stripped)
            if not quiet:
                print(f"  {stripped}", flush=True)

    returncode = proc.wait()
    if returncode != 0:
        return {
            "stage": stage,
            "subpart": subpart,
            "mode": mode,
            "n_jobs": n_jobs,
            "status": "failed",
            "returncode": returncode,
            "error": "\n".join(captured_lines[-20:]),
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        }

    if result_payload is not None:
        result_payload["status"] = "ok"
        result_payload["recorded_at"] = datetime.now(timezone.utc).isoformat()
        return result_payload

    return {
        "stage": stage,
        "subpart": subpart,
        "mode": mode,
        "n_jobs": n_jobs,
        "status": "failed",
        "error": "Worker exited 0 without emitting benchmark result.",
        "recorded_at": datetime.now(timezone.utc).isoformat(),
    }


def run_benchmark(
    *,
    stages: Sequence[str] = ("eda", "ht", "stl"),
    modes: Sequence[str] = ("capped", "full"),
    stl_mode: str = "both",
    n_jobs: str | int = 1,
    no_cpu_margin: bool = False,
    benchmark_dir: Path | None = None,
    snapshot_dir: Path | None = None,
    pipeline_output_dir: Path | None = None,
    seed: int = 42,
    n_boot: int = 1_000,
    resume_path: Path | None = None,
    compare_paths: Sequence[Path] | None = None,
    overwrite: bool = False,
    report_only: bool = False,
    quiet: bool = False,
) -> dict[str, dict[str, Any]]:
    out_dir = benchmark_dir or DEFAULT_BENCHMARK_DIR
    resolved_jobs = resolve_n_jobs(n_jobs, no_cpu_margin=no_cpu_margin)
    run_id = _new_run_id()
    env_meta = collect_environment_metadata(include_latency=not report_only)

    if not report_only and "stl" in stages and stl_mode in ("rule_based", "both"):
        try:
            from src.scripts.statistical_learning.rule_based.main import run_rule_based  # type: ignore # noqa: F401
        except ImportError as exc:
            raise NotImplementedError(
                "rule_based statistical learning is not implemented yet. Use --stl-mode ml."
            ) from exc

    if not quiet:
        avail_cores = env_meta.get("cpu_count", 1)
        is_max = isinstance(n_jobs, str) and n_jobs.strip().lower() == "max"
        margin_note = (
            f"max={avail_cores}, margin=0 (--no-cpu-margin)"
            if (is_max and no_cpu_margin)
            else f"max={avail_cores}, margin=-{max(0, avail_cores - resolved_jobs)}"
            if is_max
            else f"max={avail_cores}"
        )
        print(
            f"[benchmark] env: os={env_meta.get('os')} {env_meta.get('os_release')} | "
            f"cpu_cores={avail_cores} | n_jobs={resolved_jobs} ({margin_note}) | "
            f"ram={env_meta.get('total_ram_gb')} GB | ram_latency={env_meta.get('ram_latency_ns')} ns",
            flush=True,
        )

    if compare_paths is not None:
        resolved_paths = list(compare_paths)
        if not resolved_paths:
            records_dir = out_dir / "records"
            latest_by_mode: dict[str, Path] = {}
            for p in sorted(records_dir.glob("*benchmark_records*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
                recs = load_records(p)
                for rec in recs.values():
                    m = rec.get("mode")
                    if m in ("capped", "full") and m not in latest_by_mode:
                        latest_by_mode[m] = p
                if "capped" in latest_by_mode and "full" in latest_by_mode:
                    break
            resolved_paths = list(dict.fromkeys(latest_by_mode.values()))
            if len(latest_by_mode) < 2:
                missing = [m for m in ("capped", "full") if m not in latest_by_mode]
                raise ValueError(f"Auto-compare requires latest capped and full record files in {records_dir}; missing: {missing}")

        records: dict[str, dict[str, Any]] = {}
        for p in resolved_paths:
            if not p.exists():
                raise FileNotFoundError(f"Benchmark records file not found: {p}")
            records.update(load_records(p))
        if not any(r.get("status") == "ok" for r in records.values()):
            raise ValueError(
                f"No completed ('ok') benchmark records found in: {[str(p) for p in resolved_paths]}"
            )
        report_paths = generate_reports(
            out_dir,
            records,
            run_id=run_id,
            compare=True,
            snapshot_dir=snapshot_dir,
            env_meta=env_meta,
            overwrite=overwrite,
        )
        if not quiet:
            print(f"[benchmark] comparison report written: {report_paths['md']}")
        return records

    records_path = (
        resume_path
        if resume_path is not None
        else get_artifact_output_path(
            out_dir / "records",
            "benchmark_records",
            "json",
            timestamp=run_id,
            overwrite=overwrite,
        )
    )
    records = load_records(records_path)

    if not report_only:
        for stage in stages:
            for subpart in _subparts_for_stage(stage, stl_mode):
                for mode in modes:
                    key = record_key(stage, subpart, mode, resolved_jobs)
                    existing = records.get(key)
                    if not overwrite and existing is not None and existing.get("status") == "ok":
                        if not quiet:
                            print(f"[benchmark] skipping already-recorded {key}")
                        continue
                    if not quiet:
                        print(f"[benchmark] running {key} (n_jobs={resolved_jobs}) ...")
                    rec = _run_worker_subprocess(
                        stage=stage,
                        subpart=subpart,
                        mode=mode,
                        snapshot_dir=snapshot_dir,
                        pipeline_output_dir=pipeline_output_dir,
                        seed=seed,
                        n_boot=n_boot,
                        n_jobs=resolved_jobs,
                        overwrite=overwrite,
                        quiet=quiet,
                    )
                    records[key] = rec
                    save_records(records_path, records)
                    if rec["status"] == "ok":
                        if not quiet:
                            print(
                                f"[benchmark] {key}: {rec['wall_time_s']}s, "
                                f"peak_rss={rec['peak_rss_mb']} MB, swap_delta={rec.get('swap_delta_mb')} MB"
                            )
                    else:
                        if not quiet:
                            print(f"[benchmark] {key} FAILED:\n{rec.get('error', '')}")
                        raise RuntimeError(f"Benchmark unit {key} failed.")

    report_paths = generate_reports(
        out_dir,
        records,
        run_id=run_id,
        snapshot_dir=snapshot_dir,
        env_meta=env_meta,
        overwrite=overwrite,
    )
    if not quiet:
        print(f"[benchmark] records={records_path}")
        print(f"[benchmark] summary={report_paths['md']}")
    return records


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stages", nargs="+", choices=("eda", "ht", "stl"), default=["eda", "ht", "stl"], help="Pipeline stages to benchmark (default: eda ht stl).")
    parser.add_argument("--modes", nargs="+", choices=("capped", "full"), default=["capped", "full"], help="Sampling modes to benchmark (default: capped full).")
    parser.add_argument("--stl-mode", choices=VALID_STL_MODES, default="both", help="Statistical learning sub-stage (ml, rule_based, or both; default: both).")
    parser.add_argument(
        "--n-jobs",
        default="1",
        help="CPU workers for parallel stages ('1', integer N, or 'max'). Default: 1.",
    )
    parser.add_argument(
        "--no-cpu-margin",
        action="store_true",
        help="Disable the 2-core safety margin when --n-jobs max is used.",
    )
    parser.add_argument("--benchmark-dir", type=Path, default=None, help="Override benchmark output root directory.")
    parser.add_argument("--snapshot-dir", type=Path, default=None, help="Override transformed snapshot directory.")
    parser.add_argument("--pipeline-output-dir", type=Path, default=None, help="Override pipeline stage output directory.")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for sampling and CV splits (default: 42).")
    parser.add_argument("--n-boot", type=int, default=1_000, help="Bootstrap iterations for hypothesis testing (default: 1000).")
    parser.add_argument("--resume", type=Path, default=None, help="Existing records JSON to resume.")
    parser.add_argument("--compare", nargs="*", type=Path, default=None, help="Compare records JSON files (defaults to latest capped vs latest full if no files are passed).")
    def _str_to_bool(v: str) -> bool:
        if v.lower() in ("true", "1", "yes", "y"):
            return True
        if v.lower() in ("false", "0", "no", "n"):
            return False
        raise argparse.ArgumentTypeError(f"Boolean value expected, got {v!r}")

    parser.add_argument("--overwrite", type=_str_to_bool, default=False, help="Re-run even if already recorded (True/False, default: False).")
    parser.add_argument("--report-only", action="store_true", help="Regenerate tables/plots from --resume records.")
    parser.add_argument("--quiet", action="store_true", help="Suppress verbose benchmark progress output.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.quiet:
        opts = ", ".join(f"{k}={v}" for k, v in vars(args).items())
        print(f"[benchmark] Options: {opts}")
    run_benchmark(
        stages=args.stages,
        modes=args.modes,
        stl_mode=args.stl_mode,
        n_jobs=args.n_jobs,
        no_cpu_margin=args.no_cpu_margin,
        benchmark_dir=args.benchmark_dir,
        snapshot_dir=args.snapshot_dir,
        pipeline_output_dir=args.pipeline_output_dir,
        seed=args.seed,
        n_boot=args.n_boot,
        resume_path=args.resume,
        compare_paths=args.compare,
        overwrite=args.overwrite,
        report_only=args.report_only,
        quiet=args.quiet,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
