"""H5 (seed proximity) loaders: proximity score, gradient sample, graph helpers.

S5 assigns a decaying score from graph distance ``d`` to a known illicit seed.
The snapshot encodes distance as ``min_hop_level`` **only for ``suspicious``**
(hop 1–5); hop-0 seeds exist in ``clean_wallet_hops``; licit/unlabeled are
unscored by construction. The rule's ``10 * 2^(1-d)`` is normalized to
``2^(1-d)`` so the score lies in ``[0, 1]``: hop 1 = 1.0, 2 = 0.5, 3 = 0.25,
4 = 0.125, hop 5 = 0 (rule: 0 if d > 4). Hop-0 seeds are set to 1.0 by
convention.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

from src.scripts.config import (
    H5_GRADIENT_SAMPLE_PER_HOP,
    H5_H3_SAMPLE_PER_HOP,
    H5_MAX_HOP,
    H5_SCORE_BASE,
    OUTPUT,
)
from src.scripts.eda._shared.snapshot_io import (
    TransformedSnapshot,
    open_snapshot_duckdb,
)

ARTIFACT_SUBDIR = Path("eda") / "additional" / "full"
GRADIENT_COLUMNS: tuple[str, ...] = (
    "wallet_address",
    "wallet_class",
    "primary_seed_address",
    "min_hop_level",
    "h1_pass_15m",
    "h2_pass_ge5",
    "out_degree_usdt",
    "in_degree_usdt",
    "total_tx_count",
    "usdt_tx_count",
)


def default_artifact_path() -> Path:
    """Newest local hold-time wallet artifact (same one H1 uses)."""
    base = OUTPUT / ARTIFACT_SUBDIR
    candidates = sorted(base.glob("*_s1_hold_time_wallet.parquet"))
    if not candidates:
        raise FileNotFoundError(f"No hold-time artifact under {base}; run the EDA hold-time build once.")
    return candidates[-1]


def _assert_artifact_snapshot(artifact_path: Path, snapshot: TransformedSnapshot) -> None:
    manifest = artifact_path.parent / f"{artifact_path.stem}_manifest.json"
    if not manifest.exists():
        raise FileNotFoundError(f"Missing artifact manifest: {manifest}")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if data.get("snapshot_id") != snapshot.snapshot_id:
        raise ValueError(
            f"Hold-time artifact snapshot {data.get('snapshot_id')!r} does not match "
            f"snapshot {snapshot.snapshot_id!r}."
        )


def s5_score(hop: Any) -> Any:
    """Normalized S5 score: hop 0 -> 1.0; 1..4 -> 2^(1-d); 5 -> 0; NaN -> NaN."""
    h = np.asarray(hop, dtype=float)
    score = np.where(np.isfinite(h) & (h >= 1.0) & (h <= float(H5_MAX_HOP)),
                     np.power(float(H5_SCORE_BASE), 1.0 - h), 0.0)
    score = np.where(np.isfinite(h) & (h == 0.0), 1.0, score)
    score = np.where(np.isfinite(h), score, np.nan)
    return float(score) if score.ndim == 0 else score


def _score_distribution(conn: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    dist = conn.execute(
        """
        SELECT min_hop_level AS hop, COUNT(*)::BIGINT AS n
        FROM wallet_features
        WHERE wallet_class = 'suspicious' AND min_hop_level BETWEEN 1 AND 5
        GROUP BY 1 ORDER BY 1
        """
    ).fetchdf()
    try:
        hop0 = int(
            conn.execute(
                "SELECT COUNT(DISTINCT wallet_address) FROM clean_wallet_hops WHERE hop_level = 0"
            ).fetchone()[0]
        )
    except Exception:  # noqa: BLE001 — optional hop-0 count table lookup
        hop0 = 0
    rows = [{"hop": 0, "n": hop0, "note": "hop-0 seeds (clean_wallet_hops)"}]
    for r in dist.itertuples(index=False):
        rows.append({"hop": int(r.hop), "n": int(r.n), "note": "suspicious"})
    out = pd.DataFrame(rows)
    out["score"] = s5_score(out["hop"].to_numpy(dtype=float))
    total = float(out["n"].sum())
    out["share"] = out["n"] / total if total > 0 else np.nan
    return out


def _gradient_sample(
    conn: duckdb.DuckDBPyConnection,
    *,
    seed: int,
    per_hop: int,
) -> pd.DataFrame:
    cols = ", ".join(GRADIENT_COLUMNS)
    return conn.execute(
        f"""
        WITH ranked AS (
            SELECT {cols},
                   ROW_NUMBER() OVER (
                       PARTITION BY min_hop_level
                       ORDER BY md5(wallet_address || ':{int(seed)}'), wallet_address
                   ) AS _rk
            FROM wallet_features
            WHERE wallet_class = 'suspicious' AND min_hop_level BETWEEN 1 AND 5
        )
        SELECT {cols}
        FROM ranked
        WHERE _rk <= {int(per_hop)}
        ORDER BY min_hop_level, wallet_address
        """
    ).fetchdf()


def load_h5_frames(
    snapshot: TransformedSnapshot,
    *,
    artifact_path: Path | None = None,
    seed: int = 42,
    gradient_per_hop: int = H5_GRADIENT_SAMPLE_PER_HOP,
    h3_per_hop: int = H5_H3_SAMPLE_PER_HOP,
    verbose: bool = True,
) -> dict[str, Any]:
    """Build score distribution, hop-stratified gradient frame, and H3 subsample."""
    artifact = Path(artifact_path) if artifact_path is not None else default_artifact_path()
    _assert_artifact_snapshot(artifact, snapshot)

    conn = open_snapshot_duckdb(snapshot)
    try:
        score_dist = _score_distribution(conn)
        sample = _gradient_sample(conn, seed=seed, per_hop=gradient_per_hop)
        conn.register("_h5_sample", sample)
        escaped = str(artifact).replace("'", "''")
        joined = conn.execute(
            f"""
            SELECT s.*, a.avg_hold_time_prop AS avg_hold
            FROM _h5_sample s
            LEFT JOIN read_parquet('{escaped}') a USING(wallet_address)
            """
        ).fetchdf()
    finally:
        conn.close()

    joined["min_hop_level"] = pd.to_numeric(joined["min_hop_level"], errors="coerce").astype("Int64")
    joined["s5_score"] = s5_score(joined["min_hop_level"].to_numpy(dtype=float))
    avg = pd.to_numeric(joined["avg_hold"], errors="coerce").to_numpy(dtype=float)
    joined["log_avg_hold"] = np.where(np.isfinite(avg) & (avg > 0.0), np.log1p(np.where(np.isfinite(avg), avg, 0.0)), np.nan)
    for col in ("h1_pass_15m", "h2_pass_ge5", "out_degree_usdt", "in_degree_usdt"):
        joined[col] = pd.to_numeric(joined[col], errors="coerce")

    # H3 windowed response on a hop-stratified *candidate* subsample.
    h3_base = joined[
        (joined["out_degree_usdt"] >= 8) | (joined["in_degree_usdt"] >= 7)
    ].copy()
    h3_base = h3_base.groupby("min_hop_level", sort=True, observed=True).head(h3_per_hop)
    h3_sample = h3_base[["wallet_address", "wallet_class"]].copy()
    if not h3_sample.empty:
        from src.scripts.hypothesis_testing.h3.data import load_h3_window_frame

        h3_frame = load_h3_window_frame(
            snapshot, wallets=h3_sample, verbose=verbose
        )[["wallet_address", "s3_pass", "out_max_degree", "in_max_degree"]]
        joined = joined.merge(h3_frame, on="wallet_address", how="left", suffixes=("", "_h3"))
        joined["s3_pass"] = pd.to_numeric(joined["s3_pass"], errors="coerce")
    else:
        joined["s3_pass"] = np.nan
        joined["out_max_degree"] = np.nan
        joined["in_max_degree"] = np.nan
    joined["h3_sampled"] = joined["s3_pass"].notna()

    if verbose:
        print(
            f"[ht.h5] gradient rows={len(joined):,} "
            f"(hop counts: {joined['min_hop_level'].value_counts().sort_index().to_dict()}); "
            f"H3 sampled={int(joined['h3_sampled'].sum()):,}"
        )
    return {
        "score_distribution": score_dist,
        "gradient": joined,
        "h3_sample": h3_sample,
        "artifact": str(artifact),
    }
