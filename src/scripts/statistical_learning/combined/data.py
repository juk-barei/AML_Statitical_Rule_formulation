"""Data loader for the combined Phase-1 H1/H3/H2/H4/H6 rule score.

The combined score joins the same snapshot and H1 hold-time artifact used by the
Hong arm, then exposes the H2/H4/H6 inputs already present in ``wallet_features``.
It does not modify or replace any single-arm artifact.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from src.scripts.eda._shared.snapshot_io import (
    TransformedSnapshot,
    open_snapshot_duckdb,
    sample_wallets_for_mode,
)
from src.scripts.statistical_learning.hong.data import default_artifact_path
from src.scripts.statistical_learning.shared.preprocessing import (
    STL_METADATA_COLUMNS,
    derive_stl_stratification_columns,
)

COMBINED_COLUMNS: tuple[str, ...] = (
    "in_degree_usdt",
    "burst_ratio_usdt",
    "log1p_tx_lifetime_days",
    "jaccard_index",
    "log1p_cv_delta_t_all",
    "elig_h1",
    "elig_h2_ge5",
    "elig_h4",
    "elig_h6_all",
) + STL_METADATA_COLUMNS


def _assert_artifact_snapshot(artifact_path: Path, snapshot: TransformedSnapshot) -> None:
    manifest = artifact_path.parent / f"{artifact_path.stem}_manifest.json"
    if not manifest.exists():
        raise FileNotFoundError(f"Missing artifact manifest: {manifest}")
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    if payload.get("snapshot_id") != snapshot.snapshot_id:
        raise ValueError(
            f"Hold-time artifact snapshot {payload.get('snapshot_id')!r} does not match "
            f"snapshot {snapshot.snapshot_id!r}; regenerate or select the matching snapshot."
        )


def _artifact_frame(conn: duckdb.DuckDBPyConnection, artifact_path: Path) -> pd.DataFrame:
    escaped = str(artifact_path).replace("'", "''")
    return conn.execute(
        f"SELECT wallet_address, avg_hold_time_prop AS avg_hold FROM read_parquet('{escaped}')"
    ).fetchdf()


def load_combined_frame(
    snapshot: TransformedSnapshot,
    *,
    mode: str = "capped",
    max_per_cohort: int = 50_000,
    artifact_path: Path | None = None,
    seed: int = 42,
    verbose: bool = True,
) -> dict[str, Any]:
    """Load the illicit/licit frame, weights, and H1/H3/H2/H4/H6 inputs."""
    artifact = Path(artifact_path) if artifact_path is not None else default_artifact_path()
    _assert_artifact_snapshot(artifact, snapshot)

    sample = sample_wallets_for_mode(
        snapshot,
        COMBINED_COLUMNS,
        mode=mode,
        seed=seed,
        max_per_cohort=max_per_cohort,
        illicit_census=True,
        cohorts=("illicit", "licit"),
    )
    frame = derive_stl_stratification_columns(sample.wallets.reset_index(drop=True))
    y = (frame["wallet_class"] == "illicit").astype(int).to_numpy()
    weights = sample.row_weights(frame)

    conn = open_snapshot_duckdb(snapshot)
    try:
        conn.register("_combined_wallets", frame[["wallet_address"]])
        artifact_df = _artifact_frame(conn, artifact)
        frame = frame.merge(artifact_df, on="wallet_address", how="left")
    finally:
        conn.close()

    for col in (
        "in_degree_usdt",
        "burst_ratio_usdt",
        "log1p_tx_lifetime_days",
        "jaccard_index",
        "log1p_cv_delta_t_all",
        "avg_hold",
    ):
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    frame["avg_hold"] = frame["avg_hold"].where(frame["avg_hold"] > 0.0)

    if verbose:
        print(
            f"[combined] mode={mode} rows={len(frame):,} illicit={int(y.sum()):,} "
            f"licit={int((1 - y).sum()):,} artifact={artifact.name}"
        )
    return {
        "frame": frame,
        "y": y,
        "weights": weights,
        "sample": sample,
        "artifact": str(artifact),
    }
