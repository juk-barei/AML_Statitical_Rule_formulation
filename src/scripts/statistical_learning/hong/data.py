"""Hong H1/H3/H5 scoring data loader (isolated from the H2/H4/H6 STL track).

The Hong score uses:
- H1: the local average hold-time artifact (snapshot-guarded), as a signed
  long-hold indicator;
- H3: **lifetime topology proxy** columns from ``wallet_features``
  (``in_degree_usdt`` primary), band-conditioned, NOT the 1.5 h S3 rule;
- H5: a separate graph rule, never a model feature.

No raw mirror reads and no H2/H4/H6 code paths are touched.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

from src.scripts.config import OUTPUT
from src.scripts.eda._shared.snapshot_io import (
    TransformedSnapshot,
    open_snapshot_duckdb,
    sample_wallets_for_mode,
)
from src.scripts.statistical_learning.shared.preprocessing import (
    STL_METADATA_COLUMNS,
    derive_stl_stratification_columns,
)

ARTIFACT_SUBDIR = Path("eda") / "additional" / "full"
HONG_COLUMNS: tuple[str, ...] = (
    "in_degree_usdt",
    "out_degree_usdt",
    "amount_cv_usdt",
    "fan_out_in_ratio_usdt",
    "in_out_vol_ratio_usdt",
    "elig_h1",
    "elig_h3",
) + STL_METADATA_COLUMNS


def default_artifact_path() -> Path:
    """Newest local average hold-time wallet artifact (same producer as H1)."""
    base = OUTPUT / ARTIFACT_SUBDIR
    candidates = sorted(base.glob("*_s1_hold_time_wallet.parquet"))
    if not candidates:
        raise FileNotFoundError(f"No hold-time artifact under {base}; run the EDA hold-time build once.")
    return candidates[-1]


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


def _artifact_frame(
    conn: duckdb.DuckDBPyConnection,
    artifact_path: Path,
) -> pd.DataFrame:
    escaped = str(artifact_path).replace("'", "''")
    return conn.execute(
        f"SELECT wallet_address, avg_hold_time_prop AS avg_hold FROM read_parquet('{escaped}')"
    ).fetchdf()


def load_hong_frame(
    snapshot: TransformedSnapshot,
    *,
    mode: str = "capped",
    max_per_cohort: int = 50_000,
    artifact_path: Path | None = None,
    seed: int = 42,
    verbose: bool = True,
) -> dict[str, Any]:
    """Load the Hong illicit/licit frame, weights, folds inputs, and artifact join."""
    artifact = Path(artifact_path) if artifact_path is not None else default_artifact_path()
    _assert_artifact_snapshot(artifact, snapshot)

    sample = sample_wallets_for_mode(
        snapshot,
        HONG_COLUMNS,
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
        conn.register("_hong_wallets", frame[["wallet_address"]])
        artifact_df = _artifact_frame(conn, artifact)
        frame = frame.merge(artifact_df, on="wallet_address", how="left")
    finally:
        conn.close()

    for col in (
        "in_degree_usdt",
        "out_degree_usdt",
        "amount_cv_usdt",
        "fan_out_in_ratio_usdt",
        "in_out_vol_ratio_usdt",
        "avg_hold",
    ):
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    frame["avg_hold"] = frame["avg_hold"].where(frame["avg_hold"] > 0.0)

    if verbose:
        print(
            f"[hong] mode={mode} rows={len(frame):,} illicit={int(y.sum()):,} "
            f"licit={int((1 - y).sum()):,} artifact={artifact.name}"
        )
    return {
        "frame": frame,
        "y": y,
        "weights": weights,
        "sample": sample,
        "artifact": str(artifact),
    }
