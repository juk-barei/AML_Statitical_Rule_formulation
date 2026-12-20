"""Read-only DuckDB loader and deterministic wallet sampler for frozen transformed Parquet snapshots.

Enforces the repository data access contract:
- Analytical EDA reads frozen transformed Parquet snapshots via DuckDB, never L0 mirror tables.
- Required manifest fields (``snapshot``, ``directory``, ``phase``, ``stage``, ``schema``) are validated.
- Full-frame aggregations run in DuckDB SQL and return bounded results (<= 100,000 rows).
- Row-level visuals draw deterministic seeded wallet-stratified samples with census on ``illicit``.
- Banned columns (``fee_trx``, ``hex_address``) and unconstrained ``*_exact`` strings are blocked by default.
"""
from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

from src.scripts.config import (
    BANNED_ANALYSIS_COLUMNS,
    COHORT_ORDER,
    DEFAULT_WALLET_SAMPLE_ROWS,  # noqa: F401 — re-exported for _shared callers
    LOAD_EXPORT_DIR,
    MAX_WALLET_SAMPLE_ROWS,
)

REQUIRED_MANIFEST_FIELDS: tuple[str, ...] = (
    "snapshot",
    "directory",
    "phase",
    "stage",
    "schema",
)
TRANSFORMED_TABLES: tuple[str, ...] = (
    "wallet_features",
    "cohort_wallet",
    "clean_transactions",
    "clean_wallet_hops",
    "clean_tx_conflicts",
)

_SAFE_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass(frozen=True)
class TransformedSnapshot:
    """Validated frozen transformed Parquet snapshot ready for DuckDB querying."""

    snapshot_id: str
    directory: Path
    phase: int
    stage: str
    schema: str
    is_partial: bool
    created_at: str
    table_paths: Mapping[str, Path]
    table_rows: Mapping[str, int]
    table_columns: Mapping[str, tuple[str, ...]]

    def table_path(self, table_name: str) -> Path:
        """Return verified Parquet path for ``table_name``."""
        if table_name not in self.table_paths:
            available = ", ".join(sorted(self.table_paths))
            raise KeyError(
                f"Table {table_name!r} not present in snapshot {self.snapshot_id!r}. "
                f"Available: {available}"
            )
        return self.table_paths[table_name]

    def validate_columns(
        self,
        table_name: str,
        columns: Sequence[str],
        *,
        allow_exact: bool = False,
    ) -> tuple[str, ...]:
        """Validate requested columns against schema, hygiene rules, and SQL identifier safety."""
        if not columns:
            raise ValueError("columns must be non-empty; SELECT * is disallowed in EDA loaders.")
        known_columns = set(self.table_columns.get(table_name, ()))
        if not known_columns:
            self.table_path(table_name)
        validated: list[str] = []
        seen: set[str] = set()
        for raw_name in columns:
            col_name = str(raw_name).strip()
            if not _SAFE_IDENTIFIER_RE.match(col_name):
                raise ValueError(f"Unsafe SQL column identifier: {raw_name!r}")
            if col_name in BANNED_ANALYSIS_COLUMNS:
                raise ValueError(
                    f"Column {col_name!r} is banned from analytical EDA views "
                    "(schema-origin leakage or hex address hygiene rule)."
                )
            if not allow_exact and col_name.endswith("_exact"):
                raise ValueError(
                    f"Column {col_name!r} is an unconstrained VARCHAR *_exact column; "
                    "select its numeric DOUBLE companion or pass allow_exact=True explicitly."
                )
            if known_columns and col_name not in known_columns:
                raise ValueError(
                    f"Column {col_name!r} does not exist in {table_name!r} "
                    f"for snapshot {self.snapshot_id!r}."
                )
            if col_name not in seen:
                validated.append(col_name)
                seen.add(col_name)
        return tuple(validated)


VALID_RUN_MODES: tuple[str, ...] = ("capped", "full")


@dataclass(frozen=True)
class WalletSample:
    """Bounded deterministic wallet-stratified sample (or full-frame census) plus exact weights."""

    wallets: pd.DataFrame
    snapshot_id: str
    seed: int
    strata_column: str
    illicit_census: bool
    max_per_stratum: int
    full_counts_by_stratum: Mapping[str, int]
    sample_counts_by_stratum: Mapping[str, int]
    sampling_weights_by_stratum: Mapping[str, float]
    where_sql: str | None = None
    mode: str = "capped"

    @property
    def full_total(self) -> int:
        return sum(self.full_counts_by_stratum.values())

    @property
    def sample_total(self) -> int:
        return sum(self.sample_counts_by_stratum.values())

    def row_weights(self, frame: pd.DataFrame | None = None) -> np.ndarray:
        """Return per-row Horvitz-Thompson inverse-probability weights (N_h / n_h)."""
        target = self.wallets if frame is None else frame
        if target.empty:
            return np.empty(0, dtype=float)
        weight_map = {str(k): float(v) for k, v in self.sampling_weights_by_stratum.items()}
        return (
            target[self.strata_column]
            .astype(str)
            .map(weight_map)
            .fillna(1.0)
            .to_numpy(dtype=float)
        )

    def provenance_text(self) -> str:
        """Format reproducible sampling provenance for figure footers and captions."""
        if self.mode == "matched":
            return (
                f"Mode: matched | Sample: {self.sample_total:,} / {self.full_total:,} wallets "
                f"(seed={self.seed}, 2D-CEM + seed-cluster draw)"
            )
        if self.mode == "full" or (self.sample_total == self.full_total and self.max_per_stratum == 0):
            return f"Mode: full | Full-frame: {self.sample_total:,} / {self.full_total:,} wallets (100% census)"
        census_note = "illicit=census" if self.illicit_census else f"cap={self.max_per_stratum:,}/arm"
        return (
            f"Mode: capped | Sample: {self.sample_total:,} / {self.full_total:,} wallets "
            f"(seed={self.seed}, strata={self.strata_column}, {census_note}, HT-weighted)"
        )


def resolve_latest_transformed_snapshot_dir(
    load_base_dir: Path | None = None,
) -> Path:
    """Locate the newest frozen transformed snapshot directory under ``outputs/etl/load/``."""
    base = Path(load_base_dir) if load_base_dir is not None else LOAD_EXPORT_DIR
    if not base.exists():
        raise FileNotFoundError(f"Load export directory does not exist: {base}")
    candidates = sorted(
        path
        for path in base.iterdir()
        if path.is_dir() and "_transformed_" in path.name and (path / "manifest.json").exists()
    )
    if not candidates:
        raise FileNotFoundError(
            f"No frozen transformed snapshot (phase*_transformed_*) with manifest.json found in {base}"
        )
    return candidates[-1]


def load_transformed_snapshot(
    snapshot_dir: Path | None = None,
    *,
    load_base_dir: Path | None = None,
) -> TransformedSnapshot:
    """Validate ``manifest.json`` and return a read-only ``TransformedSnapshot`` descriptor."""
    resolved_dir = (
        Path(snapshot_dir)
        if snapshot_dir is not None
        else resolve_latest_transformed_snapshot_dir(load_base_dir=load_base_dir)
    )
    manifest_path = resolved_dir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Missing snapshot manifest.json: {manifest_path}")

    manifest: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
    missing_fields = [field for field in REQUIRED_MANIFEST_FIELDS if not manifest.get(field)]
    if missing_fields:
        raise ValueError(
            f"Snapshot manifest {manifest_path} missing required fields: {missing_fields}"
        )
    if str(manifest["stage"]) != "transformed":
        raise ValueError(
            f"Expected a transformed snapshot (stage='transformed'), got stage={manifest['stage']!r}"
        )

    tables_raw = manifest.get("tables")
    if not isinstance(tables_raw, Mapping) or not tables_raw:
        raise ValueError(f"Snapshot manifest {manifest_path} contains no tables mapping.")

    table_paths: dict[str, Path] = {}
    table_rows: dict[str, int] = {}
    table_columns: dict[str, tuple[str, ...]] = {}
    for table_name, entry in tables_raw.items():
        if not isinstance(entry, Mapping) or not entry.get("file"):
            raise ValueError(f"Malformed table entry for {table_name!r} in {manifest_path}")
        parquet_path = resolved_dir / str(entry["file"])
        if not parquet_path.exists():
            raise FileNotFoundError(f"Declared Parquet file does not exist: {parquet_path}")
        table_paths[str(table_name)] = parquet_path.resolve()
        table_rows[str(table_name)] = int(entry.get("rows") or 0)
        raw_cols = entry.get("columns")
        if isinstance(raw_cols, Sequence) and not isinstance(raw_cols, (str, bytes)):
            table_columns[str(table_name)] = tuple(str(col) for col in raw_cols)
        else:
            table_columns[str(table_name)] = ()

    return TransformedSnapshot(
        snapshot_id=str(manifest["snapshot"]),
        directory=resolved_dir.resolve(),
        phase=int(manifest["phase"]),
        stage=str(manifest["stage"]),
        schema=str(manifest["schema"]),
        is_partial=bool(manifest.get("partial", False)),
        created_at=str(manifest.get("created_at", "unknown")),
        table_paths=table_paths,
        table_rows=table_rows,
        table_columns=table_columns,
    )


def open_snapshot_duckdb(
    snapshot: TransformedSnapshot,
    *,
    threads: int | None = None,
) -> duckdb.DuckDBPyConnection:
    """Open an in-memory DuckDB connection with read-only views over snapshot Parquet files."""
    conn = duckdb.connect(database=":memory:")
    conn.execute("SET preserve_insertion_order = false")
    if threads is not None:
        conn.execute(f"SET threads = {int(threads)}")
    for table_name, parquet_path in snapshot.table_paths.items():
        if not _SAFE_IDENTIFIER_RE.match(table_name):
            continue
        escaped_path = str(parquet_path).replace("'", "''")
        conn.execute(
            f"CREATE TEMP VIEW {table_name} AS SELECT * FROM read_parquet('{escaped_path}')"
        )
    return conn


def query_full_frame(
    snapshot: TransformedSnapshot,
    sql: str,
    *,
    max_rows: int = MAX_WALLET_SAMPLE_ROWS,
    threads: int | None = None,
) -> pd.DataFrame:
    """Run a bounded DuckDB SQL aggregation over frozen snapshot Parquet views.

    Raises
    ------
    ValueError
        If ``max_rows`` exceeds ``MAX_WALLET_SAMPLE_ROWS`` or the query returns
        more than ``max_rows`` rows (preventing accidental full-table loads).
    """
    if max_rows <= 0 or max_rows > MAX_WALLET_SAMPLE_ROWS:
        raise ValueError(
            f"max_rows must be in 1..{MAX_WALLET_SAMPLE_ROWS}, got {max_rows}"
        )
    conn = open_snapshot_duckdb(snapshot, threads=threads)
    try:
        # Fetch one row past max_rows so we detect overflows without loading millions of rows.
        wrapped_sql = f"SELECT * FROM ({sql.rstrip(' ;')}) AS _bounded_query LIMIT {int(max_rows) + 1}"
        result_frame = conn.execute(wrapped_sql).fetch_df()
    finally:
        conn.close()
    if len(result_frame) > max_rows:
        raise ValueError(
            f"Query exceeded bounded row limit ({max_rows:,} rows). "
            "Aggregate in DuckDB SQL or use sample_wallets_stratified()."
        )
    return result_frame


def sample_wallets_stratified(
    snapshot: TransformedSnapshot,
    columns: Sequence[str],
    *,
    seed: int = 42,
    max_per_cohort: int = 15_000,
    illicit_census: bool = True,
    where_sql: str | None = None,
    cohorts: Sequence[str] = COHORT_ORDER,
    table_name: str = "wallet_features",
    threads: int | None = None,
) -> WalletSample:
    """Draw a deterministic seeded wallet-stratified sample from a frozen Parquet table.

    Uses ``md5(wallet_address || ':' || seed)`` ordering inside DuckDB SQL so
    results are identical regardless of thread scheduling. Censuses the rare
    ``illicit`` arm by default and records exact full-frame denominators and
    inverse-probability sampling weights (``N_h / n_h``) for every cohort.

    Raises
    ------
    ValueError
        If columns are invalid/banned, cohorts are invalid, or the requested
        upper bound exceeds ``MAX_WALLET_SAMPLE_ROWS`` (100,000).
    """
    if max_per_cohort <= 0:
        raise ValueError(f"max_per_cohort must be positive, got {max_per_cohort}")
    invalid_cohorts = [cohort for cohort in cohorts if cohort not in COHORT_ORDER]
    if invalid_cohorts:
        raise ValueError(
            f"Unknown wallet_class cohorts {invalid_cohorts}. Choose from {COHORT_ORDER}."
        )
    requested_cohorts = tuple(dict.fromkeys(cohorts))
    if not requested_cohorts:
        raise ValueError("cohorts must be non-empty.")

    requested_columns = list(columns)
    for required_col in ("wallet_address", "wallet_class"):
        if required_col not in requested_columns:
            requested_columns.insert(0, required_col)
    validated_columns = snapshot.validate_columns(table_name, requested_columns)

    cohort_literals = ", ".join(f"'{cohort}'" for cohort in requested_cohorts)
    filter_clauses = [f"wallet_class IN ({cohort_literals})"]
    if where_sql and where_sql.strip():
        filter_clauses.append(f"({where_sql.strip()})")
    combined_where = " AND ".join(filter_clauses)

    conn = open_snapshot_duckdb(snapshot, threads=threads)
    try:
        counts_frame = conn.execute(
            f"""
            SELECT wallet_class, COUNT(*)::BIGINT AS full_count
            FROM {table_name}
            WHERE {combined_where}
            GROUP BY wallet_class
            """
        ).fetch_df()
        full_counts: dict[str, int] = {cohort: 0 for cohort in requested_cohorts}
        for row in counts_frame.itertuples(index=False):
            full_counts[str(row.wallet_class)] = int(row.full_count)

        expected_upper_bound = sum(
            full_counts[cohort]
            if (illicit_census and cohort == "illicit")
            else min(full_counts[cohort], max_per_cohort)
            for cohort in requested_cohorts
        )
        if expected_upper_bound > MAX_WALLET_SAMPLE_ROWS:
            raise ValueError(
                f"Stratified sample size ({expected_upper_bound:,}) exceeds "
                f"MAX_WALLET_SAMPLE_ROWS ({MAX_WALLET_SAMPLE_ROWS:,}). "
                "Reduce max_per_cohort."
            )

        select_list = ", ".join(validated_columns)
        if illicit_census:
            row_cap_expr = (
                f"CASE WHEN wallet_class = 'illicit' THEN {MAX_WALLET_SAMPLE_ROWS} "
                f"ELSE {int(max_per_cohort)} END"
            )
        else:
            row_cap_expr = str(int(max_per_cohort))

        sampled_frame = conn.execute(
            f"""
            WITH ranked AS (
                SELECT
                    {select_list},
                    ROW_NUMBER() OVER (
                        PARTITION BY wallet_class
                        ORDER BY md5(wallet_address || ':{int(seed)}')
                    ) AS _sample_rank
                FROM {table_name}
                WHERE {combined_where}
            )
            SELECT {select_list}
            FROM ranked
            WHERE _sample_rank <= ({row_cap_expr})
            ORDER BY wallet_class, wallet_address
            """
        ).fetch_df()
    finally:
        conn.close()

    sample_counts: dict[str, int] = {cohort: 0 for cohort in requested_cohorts}
    if not sampled_frame.empty:
        observed = sampled_frame["wallet_class"].value_counts()
        for cohort in requested_cohorts:
            sample_counts[cohort] = int(observed.get(cohort, 0))

    sampling_weights: dict[str, float] = {
        cohort: (full_counts[cohort] / sample_counts[cohort]) if sample_counts[cohort] > 0 else 0.0
        for cohort in requested_cohorts
    }

    return WalletSample(
        wallets=sampled_frame,
        snapshot_id=snapshot.snapshot_id,
        seed=int(seed),
        strata_column="wallet_class",
        illicit_census=illicit_census,
        max_per_stratum=int(max_per_cohort),
        full_counts_by_stratum=full_counts,
        sample_counts_by_stratum=sample_counts,
        sampling_weights_by_stratum=sampling_weights,
        where_sql=where_sql,
        mode="capped",
    )


def load_wallets_full_frame(
    snapshot: TransformedSnapshot,
    columns: Sequence[str],
    *,
    where_sql: str | None = None,
    cohorts: Sequence[str] = COHORT_ORDER,
    table_name: str = "wallet_features",
    threads: int | None = None,
) -> WalletSample:
    """Load all matching wallets (no row cap) for 23 GB RAM full-frame execution."""
    invalid_cohorts = [cohort for cohort in cohorts if cohort not in COHORT_ORDER]
    if invalid_cohorts:
        raise ValueError(
            f"Unknown wallet_class cohorts {invalid_cohorts}. Choose from {COHORT_ORDER}."
        )
    requested_cohorts = tuple(dict.fromkeys(cohorts))
    if not requested_cohorts:
        raise ValueError("cohorts must be non-empty.")

    requested_columns = list(columns)
    for required_col in ("wallet_address", "wallet_class"):
        if required_col not in requested_columns:
            requested_columns.insert(0, required_col)
    validated_columns = snapshot.validate_columns(table_name, requested_columns)

    cohort_literals = ", ".join(f"'{cohort}'" for cohort in requested_cohorts)
    filter_clauses = [f"wallet_class IN ({cohort_literals})"]
    if where_sql and where_sql.strip():
        filter_clauses.append(f"({where_sql.strip()})")
    combined_where = " AND ".join(filter_clauses)

    select_list = ", ".join(validated_columns)
    conn = open_snapshot_duckdb(snapshot, threads=threads)
    try:
        full_frame = conn.execute(
            f"""
            SELECT {select_list}
            FROM {table_name}
            WHERE {combined_where}
            """
        ).fetch_df()
    finally:
        conn.close()

    counts: dict[str, int] = {cohort: 0 for cohort in requested_cohorts}
    if not full_frame.empty:
        observed = full_frame["wallet_class"].value_counts()
        for cohort in requested_cohorts:
            counts[cohort] = int(observed.get(cohort, 0))
    weights: dict[str, float] = {cohort: (1.0 if counts[cohort] > 0 else 0.0) for cohort in requested_cohorts}

    return WalletSample(
        wallets=full_frame,
        snapshot_id=snapshot.snapshot_id,
        seed=0,
        strata_column="wallet_class",
        illicit_census=True,
        max_per_stratum=0,
        full_counts_by_stratum=counts,
        sample_counts_by_stratum=counts,
        sampling_weights_by_stratum=weights,
        where_sql=where_sql,
        mode="full",
    )


def sample_wallets_for_mode(
    snapshot: TransformedSnapshot,
    columns: Sequence[str],
    *,
    mode: str = "capped",
    seed: int = 42,
    max_per_cohort: int = 15_000,
    illicit_census: bool = True,
    where_sql: str | None = None,
    cohorts: Sequence[str] = COHORT_ORDER,
    table_name: str = "wallet_features",
    threads: int | None = None,
) -> WalletSample:
    """Dispatch between ``capped`` (HT-weighted stratified sample) and ``full`` (census)."""
    if mode not in VALID_RUN_MODES:
        raise ValueError(f"mode must be one of {VALID_RUN_MODES}, got {mode!r}")
    if mode == "full":
        return load_wallets_full_frame(
            snapshot,
            columns,
            where_sql=where_sql,
            cohorts=cohorts,
            table_name=table_name,
            threads=threads,
        )
    return sample_wallets_stratified(
        snapshot,
        columns,
        seed=seed,
        max_per_cohort=max_per_cohort,
        illicit_census=illicit_census,
        where_sql=where_sql,
        cohorts=cohorts,
        table_name=table_name,
        threads=threads,
    )


def _clean_weighted_pair(
    x: Sequence[float] | np.ndarray | pd.Series,
    y: Sequence[float] | np.ndarray | pd.Series,
    weights: Sequence[float] | np.ndarray | pd.Series | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    x_arr = np.asarray(x, dtype=float)
    y_arr = np.asarray(y, dtype=float)
    w_arr = np.ones_like(x_arr, dtype=float) if weights is None else np.asarray(weights, dtype=float)
    mask = np.isfinite(x_arr) & np.isfinite(y_arr) & np.isfinite(w_arr) & (w_arr > 0)
    return x_arr[mask], y_arr[mask], w_arr[mask]


def weighted_pearsonr(
    x: Sequence[float] | np.ndarray | pd.Series,
    y: Sequence[float] | np.ndarray | pd.Series,
    weights: Sequence[float] | np.ndarray | pd.Series | None = None,
) -> float:
    """Compute Horvitz-Thompson survey-weighted Pearson correlation."""
    xv, yv, wv = _clean_weighted_pair(x, y, weights)
    if xv.size < 3:
        return float("nan")
    w_sum = float(np.sum(wv))
    if w_sum <= 0:
        return float("nan")
    mx = float(np.sum(wv * xv) / w_sum)
    my = float(np.sum(wv * yv) / w_sum)
    dx = xv - mx
    dy = yv - my
    vx = float(np.sum(wv * dx * dx))
    vy = float(np.sum(wv * dy * dy))
    if vx <= 1e-18 or vy <= 1e-18:
        return float("nan")
    return float(np.clip(np.sum(wv * dx * dy) / np.sqrt(vx * vy), -1.0, 1.0))


def _weighted_midranks(values: np.ndarray, weights: np.ndarray) -> np.ndarray:
    """Compute survey-weighted fractional midranks for Spearman correlation."""
    n = values.size
    if n == 0:
        return np.empty(0, dtype=float)
    order = np.argsort(values, kind="mergesort")
    sorted_vals = values[order]
    sorted_w = weights[order]
    starts = np.r_[0, np.flatnonzero(np.diff(sorted_vals) != 0) + 1]
    ends = np.r_[starts[1:], n]
    w_cum = np.concatenate(([0.0], np.cumsum(sorted_w)))
    cum_before = w_cum[starts]
    tie_w = w_cum[ends] - cum_before
    group_mid_ranks = cum_before + 0.5 * tie_w
    group_ids = np.repeat(np.arange(starts.size), ends - starts)
    out = np.empty(n, dtype=float)
    out[order] = group_mid_ranks[group_ids]
    return out


def weighted_spearmanr(
    x: Sequence[float] | np.ndarray | pd.Series,
    y: Sequence[float] | np.ndarray | pd.Series,
    weights: Sequence[float] | np.ndarray | pd.Series | None = None,
) -> float:
    """Compute Horvitz-Thompson survey-weighted Spearman rank correlation."""
    xv, yv, wv = _clean_weighted_pair(x, y, weights)
    if xv.size < 3:
        return float("nan")
    rx = _weighted_midranks(xv, wv)
    ry = _weighted_midranks(yv, wv)
    return weighted_pearsonr(rx, ry, wv)


def weighted_ols(
    x: Sequence[float] | np.ndarray | pd.Series,
    y: Sequence[float] | np.ndarray | pd.Series,
    weights: Sequence[float] | np.ndarray | pd.Series | None = None,
) -> tuple[float, float]:
    """Compute survey-weighted OLS (slope, intercept)."""
    xv, yv, wv = _clean_weighted_pair(x, y, weights)
    if xv.size < 2:
        return float("nan"), float("nan")
    w_sum = float(np.sum(wv))
    mx = float(np.sum(wv * xv) / w_sum)
    my = float(np.sum(wv * yv) / w_sum)
    dx = xv - mx
    denom = float(np.sum(wv * dx * dx))
    if denom <= 1e-18:
        return 0.0, my
    slope = float(np.sum(wv * dx * (yv - my)) / denom)
    intercept = float(my - slope * mx)
    return slope, intercept


def weighted_corr_matrix(
    frame: pd.DataFrame,
    columns: Sequence[str],
    weights: Sequence[float] | np.ndarray | pd.Series | None = None,
) -> pd.DataFrame:
    """Compute pairwise survey-weighted Pearson correlation matrix."""
    cols = list(columns)
    mat = np.eye(len(cols), dtype=float)
    w_arr = None if weights is None else np.asarray(weights, dtype=float)
    for i in range(len(cols)):
        for j in range(i + 1, len(cols)):
            r_val = weighted_pearsonr(frame[cols[i]], frame[cols[j]], w_arr)
            val = 0.0 if np.isnan(r_val) else float(r_val)
            mat[i, j] = val
            mat[j, i] = val
    return pd.DataFrame(mat, index=cols, columns=cols)
