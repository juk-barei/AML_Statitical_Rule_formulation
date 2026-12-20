"""Compute wallet-level S1 holding time from a frozen transformed snapshot.

Reads ``clean_transactions`` (USDT, valid positives, no self-transfers) and
matches each outgoing transfer to the incoming funds that financed it, using
both proportional and FIFO attribution. Writes one Parquet row per eligible
wallet (``usdt_in_volume > 0 AND usdt_out_volume > 0``) under
``outputs/eda/additional/full/``.

The heavy lifting stays in DuckDB (filter, join, order); Python only receives
one wallet's ordered events at a time, so the 26M-row ledger never materialises
in pandas.
"""
from __future__ import annotations

import argparse
import json
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from src.scripts.config import (
    COHORT_ORDER,
    S1_HOLD_TIME_METHODS,
    S1_PRIMARY_HOLD_TIME_METHOD,
)
from src.scripts.eda._shared.export import resolve_eda_section_output_dir
from src.scripts.eda._shared.hold_time import HoldEvent, compute_wallet_hold_time
from src.scripts.eda._shared.snapshot_io import (
    TransformedSnapshot,
    load_transformed_snapshot,
    open_snapshot_duckdb,
    query_full_frame,
)
from src.scripts.output_utils import get_artifact_output_path, with_user_metadata

HOLD_TIME_COLUMNS: tuple[str, ...] = (
    "wallet_address",
    "wallet_class",
    "n_in",
    "n_out",
    "in_vol",
    "out_vol",
    "matched_vol",
    "n_out_matched",
    "n_out_unmatched",
    "n_out_partial",
    "n_zero_hold",
    "excess_out_vol",
    "pct_vol_unspent_at_cutoff",
    "no_out",
    "avg_hold_time_prop",
    "median_hold_time_prop",
    "min_hold_time_prop",
    "avg_hold_time_fifo",
    "median_hold_time_fifo",
    "min_hold_time_fifo",
)

_EVENTS_SQL = """
WITH eligible AS (
    SELECT wallet_address, wallet_class
    FROM wallet_features
    WHERE usdt_in_volume > 0 AND usdt_out_volume > 0
),
usdt AS (
    SELECT from_address, to_address, epoch(block_timestamp) AS ts, amount
    FROM clean_transactions
    WHERE is_valid_for_features
      AND token_symbol = 'USDT'
      AND amount > 0
      AND from_address <> to_address
),
events AS (
    SELECT e.wallet_address, e.wallet_class, u.ts, 'IN' AS direction, u.amount
    FROM usdt u
    JOIN eligible e ON u.to_address = e.wallet_address
    UNION ALL
    SELECT e.wallet_address, e.wallet_class, u.ts, 'OUT' AS direction, u.amount
    FROM usdt u
    JOIN eligible e ON u.from_address = e.wallet_address
)
SELECT wallet_address, wallet_class, ts, direction, amount
FROM events
ORDER BY wallet_address, ts, direction
"""


def _iter_wallet_events(
    conn: duckdb.DuckDBPyConnection,
    *,
    chunk_size: int = 50_000,
) -> Iterator[tuple[str, str, list[HoldEvent]]]:
    """Yield ``(wallet, wallet_class, ordered_events)`` one wallet at a time."""
    cursor = conn.execute(_EVENTS_SQL)
    current_wallet: str | None = None
    current_class = ""
    events: list[HoldEvent] = []
    while True:
        batch = cursor.fetchmany(chunk_size)
        if not batch:
            break
        for wallet, wallet_class, ts, direction, amount in batch:
            wallet = str(wallet)
            if wallet != current_wallet:
                if current_wallet is not None:
                    yield current_wallet, current_class, events
                current_wallet = wallet
                current_class = str(wallet_class)
                events = []
            events.append((float(ts), str(direction), float(amount)))
    if current_wallet is not None:
        yield current_wallet, current_class, events


def compute_hold_time_table(
    snapshot: TransformedSnapshot,
    *,
    chunk_size: int = 50_000,
) -> pd.DataFrame:
    """Return one row per eligible wallet with proportional and FIFO hold times."""
    snapshot.validate_columns(
        "clean_transactions",
        ["block_timestamp", "from_address", "to_address", "token_symbol", "amount", "is_valid_for_features"],
    )
    snapshot.validate_columns(
        "wallet_features",
        ["wallet_address", "wallet_class", "usdt_in_volume", "usdt_out_volume"],
    )

    rows: list[tuple[object, ...]] = []
    conn = open_snapshot_duckdb(snapshot)
    try:
        for wallet, wallet_class, events in _iter_wallet_events(conn, chunk_size=chunk_size):
            prop = compute_wallet_hold_time(events, method="prop")
            fifo = compute_wallet_hold_time(events, method="fifo")
            rows.append(
                (
                    wallet,
                    wallet_class,
                    prop.n_in,
                    prop.n_out,
                    prop.in_vol,
                    prop.out_vol,
                    prop.matched_vol,
                    prop.n_out_matched,
                    prop.n_out_unmatched,
                    prop.n_out_partial,
                    prop.n_zero_hold,
                    prop.excess_out_vol,
                    prop.pct_vol_unspent_at_cutoff,
                    prop.no_out,
                    prop.avg_hold_time,
                    prop.median_hold_time,
                    prop.min_hold_time,
                    fifo.avg_hold_time,
                    fifo.median_hold_time,
                    fifo.min_hold_time,
                )
            )
    finally:
        conn.close()
    return pd.DataFrame(rows, columns=list(HOLD_TIME_COLUMNS))


def load_latest_hold_time_frame(
    snapshot: TransformedSnapshot,
    *,
    output_dir: Path | None = None,
    verbose: bool = False,
) -> pd.DataFrame | None:
    """Load the newest wallet-level hold-time artifact if it matches ``snapshot``.

    Returns ``None`` when no artifact exists or its manifest records a different
    snapshot id, so callers can fall back to a fresh computation.
    """
    out_dir = resolve_eda_section_output_dir("additional", base_dir=output_dir, subdir="full")
    candidates = sorted(out_dir.glob("*_s1_hold_time_wallet.parquet"))
    if not candidates:
        return None
    artifact_path = candidates[-1]
    manifest_path = artifact_path.parent / f"{artifact_path.stem}_manifest.json"
    if not manifest_path.exists():
        return None
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if manifest.get("snapshot_id") != snapshot.snapshot_id:
        return None

    reader = duckdb.connect(database=":memory:")
    try:
        escaped = str(artifact_path).replace("'", "''")
        frame = reader.execute(f"SELECT * FROM read_parquet('{escaped}')").fetchdf()
    finally:
        reader.close()
    if verbose:
        print(f"[hold_time] loaded cached artifact {artifact_path.name} rows={len(frame):,}")
    return frame


ELIGIBILITY_COLUMNS: tuple[str, ...] = (
    "wallet_class",
    "total",
    "eligible",
    "matched",
    "positive",
    "unmatched",
    "zero_hold",
    "pct_eligible",
    "pct_matched_of_eligible",
    "pct_positive_of_total",
)


def compute_hold_time_eligibility(
    snapshot: TransformedSnapshot,
    hold_time_frame: pd.DataFrame,
) -> pd.DataFrame:
    """Return the per-cohort hold-time eligibility funnel.

    Stages: ``total`` (all cohort wallets) → ``eligible`` (USDT in and out > 0)
    → ``matched`` (average hold computed, all outs resolved) → ``positive``
    (non-zero hold, i.e. the wallets shown in Figures 10–11).
    """
    totals = query_full_frame(
        snapshot,
        """
        SELECT wallet_class,
               COUNT(*)::BIGINT AS total,
               COUNT(*) FILTER (
                   WHERE usdt_in_volume > 0 AND usdt_out_volume > 0
               )::BIGINT AS eligible
        FROM wallet_features
        GROUP BY wallet_class
        """,
    )
    totals_by_cohort = {
        str(row.wallet_class): (int(row.total), int(row.eligible))
        for row in totals.itertuples(index=False)
    }

    rows: list[dict[str, object]] = []
    for cohort in COHORT_ORDER:
        total, eligible = totals_by_cohort.get(str(cohort), (0, 0))
        subset = hold_time_frame.loc[hold_time_frame["wallet_class"] == cohort, "avg_hold_time_prop"]
        matched = int(subset.notna().sum())
        positive = int((subset > 0.0).sum())
        rows.append(
            {
                "wallet_class": str(cohort),
                "total": total,
                "eligible": eligible,
                "matched": matched,
                "positive": positive,
                "unmatched": max(eligible - matched, 0),
                "zero_hold": max(matched - positive, 0),
                "pct_eligible": eligible / total if total else 0.0,
                "pct_matched_of_eligible": matched / eligible if eligible else 0.0,
                "pct_positive_of_total": positive / total if total else 0.0,
            }
        )
    return pd.DataFrame(rows, columns=list(ELIGIBILITY_COLUMNS))


def write_hold_time_artifact(
    frame: pd.DataFrame,
    snapshot: TransformedSnapshot,
    *,
    output_dir: Path | None = None,
    verbose: bool = True,
) -> dict[str, Any]:
    """Write the wallet-level Parquet artifact and its sidecar manifest."""
    out_dir = resolve_eda_section_output_dir("additional", base_dir=output_dir, subdir="full")
    out_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = get_artifact_output_path(out_dir, "s1_hold_time_wallet", "parquet")

    writer = duckdb.connect(database=":memory:")
    try:
        writer.register("hold_time_df", frame)
        escaped = str(artifact_path).replace("'", "''")
        writer.execute(
            f"COPY (SELECT * FROM hold_time_df) TO '{escaped}' (FORMAT parquet, COMPRESSION zstd)"
        )
    finally:
        writer.close()

    cohort_counts = {
        str(cohort): int(count)
        for cohort, count in frame["wallet_class"].value_counts().sort_index().items()
    }
    manifest = with_user_metadata(
        {
            "artifact": artifact_path.name,
            "snapshot_id": snapshot.snapshot_id,
            "stage": snapshot.stage,
            "phase": snapshot.phase,
            "methods": list(S1_HOLD_TIME_METHODS),
            "primary_method": S1_PRIMARY_HOLD_TIME_METHOD,
            "n_wallets": len(frame),
            "cohort_counts": cohort_counts,
            "columns": list(HOLD_TIME_COLUMNS),
            "note": "Eligible wallets only (usdt_in_volume>0 AND usdt_out_volume>0); USDT events; same-second IN/OUT = hold 0.",
        }
    )
    manifest_path = artifact_path.parent / f"{artifact_path.stem}_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    if verbose:
        print(
            f"[hold_time] wallets={len(frame):,} artifact={artifact_path.name} "
            f"manifest={manifest_path.name} cohorts={cohort_counts}"
        )
    return {
        "artifact_path": str(artifact_path),
        "manifest_path": str(manifest_path),
        "n_wallets": len(frame),
        "snapshot_id": snapshot.snapshot_id,
    }


def run_hold_time_compute(
    *,
    snapshot_dir: Path | None = None,
    output_dir: Path | None = None,
    chunk_size: int = 50_000,
    verbose: bool = True,
) -> dict[str, Any]:
    """Load the snapshot, compute both methods, and write the Parquet artifact."""
    snapshot = load_transformed_snapshot(snapshot_dir)
    frame = compute_hold_time_table(snapshot, chunk_size=chunk_size)
    return write_hold_time_artifact(frame, snapshot, output_dir=output_dir, verbose=verbose)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compute wallet-level S1 holding time (FIFO + proportional).")
    parser.add_argument("--snapshot-dir", type=Path, default=None, help="Frozen transformed snapshot directory (default: latest).")
    parser.add_argument("--output-dir", type=Path, default=None, help="Base EDA output directory (default: outputs/eda).")
    parser.add_argument("--chunk-size", type=int, default=50_000, help="DuckDB fetch batch size in event rows (default: 50000).")
    parser.add_argument("--quiet", action="store_true", help="Suppress progress output and the resolved options line.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.quiet:
        opts = ", ".join(f"{k}={v}" for k, v in vars(args).items())
        print(f"[hold_time] Options: {opts}")
    run_hold_time_compute(
        snapshot_dir=args.snapshot_dir,
        output_dir=args.output_dir,
        chunk_size=args.chunk_size,
        verbose=not args.quiet,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
