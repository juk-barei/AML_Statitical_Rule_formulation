"""Orchestrate the available local profiling parts.

    python -m src.scripts.etl.transform.profile.run_profile --parts local,quality,overlap,features --stage raw
    python -m src.scripts.etl.transform.profile.run_profile --parts stage --stage raw
    python -m src.scripts.etl.transform.profile.run_profile --parts stage --stage transformed

Feature/benchmark runs against PostgreSQL are heavy; use --limit-wallets or
--benchmark-limit for a bounded smoke run. The ``stage`` part runs full-frame
exact DuckDB queries over frozen Parquet snapshots (raw or transformed) without
needing a live PostgreSQL instance.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from src.scripts.config import ETL_OUTPUT_DIR, PROFILING_OUTPUT_DIR
from src.scripts.etl.db import get_local_engine, validate_schema_name
from src.scripts.etl.transform.profile import (
    benchmark_queries,
    profile_features,
    profile_local,
    profile_quality,
    profile_stage,
)
from src.scripts.etl.transform.profile.adapters import PostgresDataset
from src.scripts.etl.transform.profile.profile_overlap_local import profile_overlap
from src.scripts.etl.transform.profile.schema import (
    VALID_STAGES,
    stage_output_dir,
    utc_snapshot_id,
)

AVAILABLE_PARTS = ("local", "quality", "overlap", "features", "benchmarks", "stage")


def _schemas(value: str) -> list[str]:
    return [validate_schema_name(item.strip()) for item in value.split(",") if item.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parts", default="local,quality,overlap", help="Comma-separated profiling parts to run (local, quality, overlap).")
    parser.add_argument("--schemas", default="illicit,licit", help="Comma-separated schemas to profile (e.g., illicit,licit).")
    parser.add_argument("--mode", choices=("quick", "full"), default="quick", help="Profiling mode: quick (sampled) or full (entire dataset).")
    parser.add_argument("--stage", choices=VALID_STAGES, default="raw", help="Data stage to profile (raw or transformed).")
    parser.add_argument("--sample-percent", type=float, default=2.0, help="Percentage of rows to sample in quick mode (default: 2.0).")
    parser.add_argument("--output-dir", default=str(PROFILING_OUTPUT_DIR), help='Base output directory for generated artifacts.')
    parser.add_argument("--snapshot-id", default="", help="Optional snapshot identifier to tag output files.")
    parser.add_argument("--limit-wallets", type=int, default=None, help="Maximum number of wallets to profile (default: no limit).")
    parser.add_argument("--benchmark-queries", default="all", help="Comma-separated benchmark query names or 'all'.")
    parser.add_argument("--benchmark-limit", type=int, default=None, help="Maximum rows per benchmark query (default: no limit).")
    parser.add_argument("--benchmark-repeat", type=int, default=1, help="Number of times to repeat each benchmark query (default: 1).")
    parser.add_argument("--load-dir", default=str(ETL_OUTPUT_DIR / "load"), help="Directory containing loaded ETL Parquet/DuckDB files.")
    parser.add_argument("--quiet", action="store_true", help="Suppress resolved-option output.")
    args = parser.parse_args(argv)
    if not args.quiet:
        print(f"[run_profile] Options: {vars(args)}")

    requested = AVAILABLE_PARTS if args.parts == "all" else tuple(
        part.strip() for part in args.parts.split(",") if part.strip()
    )
    unknown = sorted(set(requested) - set(AVAILABLE_PARTS))
    if unknown:
        raise ValueError(f"unknown parts: {', '.join(unknown)}; available: {', '.join(AVAILABLE_PARTS)}")

    output_dir = stage_output_dir(Path(args.output_dir), args.stage)
    if "stage" in requested:
        paths = profile_stage.run_stage_profile(
            load_dir=Path(args.load_dir),
            output_dir=output_dir,
            stage=args.stage,
        )
        print(f"[stage:{args.stage}] {', '.join(str(path) for path in paths.values())}")
        if requested == ("stage",):
            return 0

    snapshot_id = args.snapshot_id or utc_snapshot_id()
    schemas = _schemas(args.schemas)
    engine = get_local_engine()
    try:
        if "local" in requested:
            for schema in schemas:
                dataset = PostgresDataset(engine=engine, schema=schema, snapshot_id=snapshot_id)
                paths = profile_local.profile_schema(
                    dataset,
                    output_dir,
                    mode=args.mode,
                    sample_percent=args.sample_percent,
                    file_prefix=f"local_{schema}",
                )
                print(f"[local:{schema}] {', '.join(str(path) for path in paths.values())}")
        if "quality" in requested:
            rows = []
            for schema in schemas:
                dataset = PostgresDataset(engine=engine, schema=schema, snapshot_id=snapshot_id)
                rows.extend(profile_quality.collect_checks(dataset))
            path = profile_quality.write_checks(rows, output_dir)
            print(f"[quality] {path}")
        if "overlap" in requested:
            if "illicit" not in schemas or "licit" not in schemas:
                raise ValueError("overlap requires illicit and licit in --schemas")
            illicit = PostgresDataset(engine=engine, schema="illicit", snapshot_id=snapshot_id)
            licit = PostgresDataset(engine=engine, schema="licit", snapshot_id=snapshot_id)
            paths = profile_overlap(illicit, licit, output_dir)
            print(f"[overlap] {', '.join(str(path) for path in paths.values())}")
        if "features" in requested:
            datasets = [
                PostgresDataset(engine=engine, schema=schema, snapshot_id=snapshot_id)
                for schema in schemas
            ]
            paths = profile_features.profile_features(
                datasets,
                output_dir,
                limit_wallets=args.limit_wallets,
            )
            print(f"[features] {', '.join(str(path) for path in paths.values())}")
        if "benchmarks" in requested:
            benchmark_argv = [
                "--schema",
                ",".join(schemas),
                "--queries",
                args.benchmark_queries,
                "--output-dir",
                str(output_dir),
                "--stage",
                args.stage,
                "--snapshot-id",
                snapshot_id,
                "--repeat",
                str(args.benchmark_repeat),
            ]
            if args.benchmark_limit is not None:
                benchmark_argv.extend(["--limit", str(args.benchmark_limit)])
            benchmark_queries.main(benchmark_argv)
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
