"""L3 step 06: wallet-level S1 holding time (proportional + FIFO) for H1.

This is a **streaming Python writer step**, not a set-based SQL step. Holding
time is a sequential per-wallet fold (each OUT reads and mutates the running
funding pool), which is impractical as a set-based query over 26M events.
The ETL README permits a dedicated writer script under ``src/scripts/etl/``;
this is that script. It is not pandas: events stream from PostgreSQL one
wallet at a time and the pure matcher is reused from the EDA module until the
shared matcher is relocated (follow-up after the EDA branch merges).

Reads ``transform.clean_transactions`` (USDT, valid, positive, non-self),
joined to eligible wallets (``_stg_feat_scalar.usdt_in_volume>0 AND
usdt_out_volume>0``), and writes ``transform._stg_feat_hold_time`` for
``05_wallet_features.sql`` to join.
"""
from __future__ import annotations

import argparse
import math
from collections.abc import Iterator, Sequence
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.scripts.eda._shared.hold_time import HoldEvent, compute_wallet_hold_time
from src.scripts.etl.db import get_local_engine, validate_schema_name

STAGING_TABLE = "_stg_feat_hold_time"

STAGING_COLUMNS: tuple[str, ...] = (
    "wallet_address",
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


def _events_sql(schema: str) -> str:
    return f"""
        WITH eligible AS (
            SELECT wallet_address
            FROM {schema}._stg_feat_scalar
            WHERE usdt_in_volume > 0 AND usdt_out_volume > 0
        ),
        usdt AS (
            SELECT from_address, to_address,
                   extract(epoch FROM block_timestamp) AS ts,
                   amount
            FROM {schema}.clean_transactions
            WHERE is_valid_for_features
              AND token_symbol = 'USDT'
              AND amount > 0
              AND from_address <> to_address
        )
        SELECT e.wallet_address, u.ts, 'IN' AS direction, u.amount
        FROM usdt u JOIN eligible e ON u.to_address = e.wallet_address
        UNION ALL
        SELECT e.wallet_address, u.ts, 'OUT' AS direction, u.amount
        FROM usdt u JOIN eligible e ON u.from_address = e.wallet_address
        ORDER BY wallet_address, ts, direction
    """


def _iter_wallets(rows: Iterator[Any]) -> Iterator[tuple[str, list[HoldEvent]]]:
    current: str | None = None
    events: list[HoldEvent] = []
    for wallet, ts, direction, amount in rows:
        wallet = str(wallet)
        if wallet != current:
            if current is not None:
                yield current, events
            current = wallet
            events = []
        events.append((float(ts), str(direction), float(amount)))
    if current is not None:
        yield current, events


def _num(value: float) -> float | None:
    """Map NaN to SQL NULL so ``IS NOT NULL`` means 'matched' downstream."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    return float(value)


def _wallet_row(wallet: str, events: list[HoldEvent]) -> tuple[object, ...]:
    prop = compute_wallet_hold_time(events, method="prop")
    fifo = compute_wallet_hold_time(events, method="fifo")
    return (
        wallet,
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
        _num(prop.pct_vol_unspent_at_cutoff),
        prop.no_out,
        _num(prop.avg_hold_time),
        _num(prop.median_hold_time),
        _num(prop.min_hold_time),
        _num(fifo.avg_hold_time),
        _num(fifo.median_hold_time),
        _num(fifo.min_hold_time),
    )


def compute_hold_time_rows(engine: Engine, *, schema: str, batch_size: int = 50_000) -> list[tuple[object, ...]]:
    """Stream events per wallet and return all staging rows (bounded by eligible wallets)."""
    rows: list[tuple[object, ...]] = []
    with engine.connect() as conn:
        result = conn.execution_options(stream_results=True).execute(text(_events_sql(schema)))
        for wallet, events in _iter_wallets(iter(result)):
            rows.append(_wallet_row(wallet, events))
    return rows


def write_hold_time_staging(
    engine: Engine,
    rows: Sequence[tuple[object, ...]],
    *,
    schema: str,
) -> None:
    """Replace ``transform._stg_feat_hold_time`` and bulk-load the wallet rows."""
    ddl = f"""
        DROP TABLE IF EXISTS {schema}.{STAGING_TABLE};
        CREATE TABLE {schema}.{STAGING_TABLE} (
            wallet_address TEXT PRIMARY KEY,
            n_in INTEGER, n_out INTEGER,
            in_vol DOUBLE PRECISION, out_vol DOUBLE PRECISION, matched_vol DOUBLE PRECISION,
            n_out_matched INTEGER, n_out_unmatched INTEGER, n_out_partial INTEGER, n_zero_hold INTEGER,
            excess_out_vol DOUBLE PRECISION, pct_vol_unspent_at_cutoff DOUBLE PRECISION,
            no_out BOOLEAN,
            avg_hold_time_prop DOUBLE PRECISION, median_hold_time_prop DOUBLE PRECISION, min_hold_time_prop DOUBLE PRECISION,
            avg_hold_time_fifo DOUBLE PRECISION, median_hold_time_fifo DOUBLE PRECISION, min_hold_time_fifo DOUBLE PRECISION
        );
    """
    raw = engine.raw_connection()
    try:
        cur = raw.cursor()
        cur.execute(ddl)
        placeholders = ", ".join(["%s"] * len(STAGING_COLUMNS))
        insert_sql = (
            f"INSERT INTO {schema}.{STAGING_TABLE} ("
            + ", ".join(STAGING_COLUMNS)
            + f") VALUES ({placeholders})"
        )
        cur.executemany(insert_sql, rows)
        raw.commit()
    finally:
        raw.close()


def run_hold_time_step(
    engine: Engine,
    *,
    schema: str = "transform",
    verbose: bool = True,
) -> int:
    """Compute and write the hold-time staging table; return wallet row count."""
    schema = validate_schema_name(schema)
    if verbose:
        print("[features] computing hold-time (streaming clean_transactions)...", flush=True)
    rows = compute_hold_time_rows(engine, schema=schema)
    write_hold_time_staging(engine, rows, schema=schema)
    if verbose:
        print(f"[features:06_feat_hold_time] wallets={len(rows):,} -> {schema}.{STAGING_TABLE}")
    return len(rows)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compute L3 hold-time staging table.")
    parser.add_argument("--schema", default="transform", help="Derived transform schema name.")
    parser.add_argument("--quiet", action="store_true", help="Suppress progress output.")
    args = parser.parse_args(argv)
    engine = get_local_engine()
    try:
        run_hold_time_step(engine, schema=args.schema, verbose=not args.quiet)
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
