"""H1 data loaders: join frozen ``wallet_features`` to the local hold-time artifact.

H1's response (average holding time) is not a ``wallet_features`` column yet, so
these loaders join the EDA wallet-level artifact
(``*_s1_hold_time_wallet.parquet``) to either the full eligible frame
(``before_resampling``) or the tripartite matched cohort
(``after_resampling``) on ``wallet_address``. The artifact manifest
``snapshot_id`` is asserted against the snapshot so counts never mix. No raw
transactions are read and nothing is recomputed.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from src.scripts.config import OUTPUT, RULE_THRESHOLDS
from src.scripts.eda._shared.snapshot_io import (
    TransformedSnapshot,
    open_snapshot_duckdb,
)
from src.scripts.hypothesis_testing.resampling import SamplingDesign, matched_sampler
from src.scripts.hypothesis_testing.shared.sampling import SampleRequest

ARTIFACT_SUBDIR = Path("eda") / "additional" / "full"
MATCHED_ARMS: tuple[str, ...] = ("illicit", "suspicious", "licit")

H1_MATCHED_REQUEST = SampleRequest(
    columns=(
        "wallet_address",
        "wallet_class",
        "in_out_vol_ratio_usdt",
        "h1_pass_15m",
        "primary_seed_address",
    ),
    where_sql="usdt_in_volume > 0 AND usdt_out_volume > 0",
    cohorts=MATCHED_ARMS,
)


def default_artifact_path() -> Path:
    """Return the newest local hold-time wallet artifact."""
    base = OUTPUT / ARTIFACT_SUBDIR
    candidates = sorted(base.glob("*_s1_hold_time_wallet.parquet"))
    if not candidates:
        raise FileNotFoundError(
            f"No hold-time artifact under {base}. Run "
            "`python -m src.scripts.eda.additional.hold_time_compute` once."
        )
    return candidates[-1]


def _artifact_manifest(artifact_path: Path) -> dict:
    manifest = artifact_path.parent / f"{artifact_path.stem}_manifest.json"
    if not manifest.exists():
        raise FileNotFoundError(f"Missing artifact manifest: {manifest}")
    return json.loads(manifest.read_text(encoding="utf-8"))


def _artifact_frame(artifact_path: Path, snapshot: TransformedSnapshot) -> pd.DataFrame:
    manifest = _artifact_manifest(artifact_path)
    if manifest.get("snapshot_id") != snapshot.snapshot_id:
        raise ValueError(
            f"Hold-time artifact snapshot {manifest.get('snapshot_id')!r} does not match "
            f"snapshot {snapshot.snapshot_id!r}; regenerate it or pick the matching snapshot."
        )
    escaped = str(artifact_path).replace("'", "''")
    conn = duckdb.connect(database=":memory:")
    try:
        return conn.execute(
            f"SELECT wallet_address, avg_hold_time_prop AS avg_hold, "
            f"min_hold_time_prop AS min_hold FROM read_parquet('{escaped}')"
        ).fetchdf()
    finally:
        conn.close()


def _derive(frame: pd.DataFrame) -> pd.DataFrame:
    """Add H1 responses/flags to a frame carrying ratio, minp, seed, avg_hold, min_hold."""
    ratio_gate = float(RULE_THRESHOLDS["h1_min_out_in_ratio"])
    hold_gate = float(RULE_THRESHOLDS["h1_max_passthrough_sec"])
    avg = frame["avg_hold"].to_numpy(dtype=float)
    min_hold = pd.to_numeric(frame["min_hold"], errors="coerce").to_numpy(dtype=float)
    ratio = pd.to_numeric(frame["ratio"], errors="coerce").to_numpy(dtype=float)
    minp = pd.to_numeric(frame["minp"], errors="coerce").to_numpy(dtype=float)
    matched = np.isfinite(avg)
    ratio_ok = np.isfinite(ratio) & (ratio >= ratio_gate)
    frame["min_hold"] = min_hold
    frame["ratio_ok"] = ratio_ok
    frame["log_hold"] = np.where(matched & (avg > 0.0), np.log1p(np.where(matched, avg, 0.0)), np.nan)
    frame["s1_pass_avg"] = (matched & (avg <= hold_gate) & ratio_ok).astype(int)
    frame["s1_pass_min"] = (np.isfinite(minp) & (minp == 1.0) & ratio_ok).astype(int)
    frame["eligible"] = 1
    frame["matched"] = matched.astype(int)
    return frame


def load_h1_frame(
    snapshot: TransformedSnapshot,
    *,
    artifact_path: Path | None = None,
) -> pd.DataFrame:
    """Full eligible frame: ``wallet_features`` (both directions > 0) join artifact."""
    artifact = Path(artifact_path) if artifact_path is not None else default_artifact_path()
    artifact_df = _artifact_frame(artifact, snapshot)
    conn = open_snapshot_duckdb(snapshot)
    try:
        base = conn.execute(
            """
            SELECT
                w.wallet_class,
                w.wallet_address,
                w.in_out_vol_ratio_usdt AS ratio,
                w.h1_pass_15m AS minp,
                w.primary_seed_address AS seed
            FROM wallet_features w
            WHERE w.usdt_in_volume > 0 AND w.usdt_out_volume > 0
            """
        ).fetchdf()
    finally:
        conn.close()
    frame = base.merge(artifact_df, on="wallet_address", how="left")
    return _derive(frame)


def load_h1_matched_frame(
    snapshot: TransformedSnapshot,
    *,
    sampler=None,
    cohort_dir: Path | None = None,
    artifact_path: Path | None = None,
    wallets: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Matched cohort (``before`` CEM + seed draw) ∩ eligible, join artifact."""
    artifact = Path(artifact_path) if artifact_path is not None else default_artifact_path()
    artifact_df = _artifact_frame(artifact, snapshot)
    if wallets is None:
        active_sampler = sampler or matched_sampler(design=SamplingDesign(), cohort_dir=cohort_dir)
        sample = active_sampler.draw(snapshot, H1_MATCHED_REQUEST)
        wallets = sample.wallets
    wallets = wallets.rename(
        columns={
            key: val
            for key, val in (
                ("in_out_vol_ratio_usdt", "ratio"),
                ("h1_pass_15m", "minp"),
                ("primary_seed_address", "seed"),
            )
            if key in wallets.columns
        }
    )
    frame = wallets.merge(artifact_df, on="wallet_address", how="left")
    return _derive(frame)


def oneway_icc(cluster_n: np.ndarray, cluster_mean: np.ndarray, cluster_var: np.ndarray) -> float:
    """Unbalanced one-way random-effects ICC from per-cluster summaries."""
    n = cluster_n.astype(float)
    k = int(n.size)
    total = float(n.sum())
    if k < 2 or total <= k:
        return math.nan
    grand = float(np.sum(n * cluster_mean) / total)
    ss_between = float(np.sum(n * (cluster_mean - grand) ** 2))
    ss_within = float(np.sum((n - 1.0) * np.nan_to_num(cluster_var, nan=0.0)))
    ms_between = ss_between / (k - 1)
    ms_within = ss_within / (total - k)
    n0 = (total - float(np.sum(n**2)) / total) / (k - 1)
    denom = ms_between + (n0 - 1.0) * ms_within
    if denom <= 0 or ms_within <= 0:
        return math.nan
    return (ms_between - ms_within) / denom


def seed_dependence_from_frame(frame: pd.DataFrame) -> dict[str, float]:
    """ICC of ``log_hold`` across suspicious seed clusters (joined frame)."""
    sub = frame[
        (frame["wallet_class"] == "suspicious")
        & frame["seed"].notna()
        & frame["log_hold"].notna()
    ]
    if sub.empty:
        return {"n_seeds": 0, "n_wallets": 0, "icc_oneway": math.nan, "cluster_n_max": 0}
    grouped = sub.groupby("seed")["log_hold"]
    sizes = grouped.size().to_numpy(dtype=float)
    means = grouped.mean().to_numpy(dtype=float)
    variances = grouped.var(ddof=1).to_numpy(dtype=float)
    return {
        "n_seeds": len(sizes),
        "n_wallets": int(sizes.sum()),
        "icc_oneway": oneway_icc(sizes, means, variances),
        "cluster_n_max": int(sizes.max()),
    }
