"""Synthetic-Parquet fixture tests for src.scripts.eda.univariate."""
from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path

import duckdb
import pandas as pd

from src.scripts.eda._shared.snapshot_io import load_transformed_snapshot
from src.scripts.eda.univariate.main import run_univariate_eda
from src.scripts.eda.univariate.metrics import (
    compute_categorical_frequencies,
    compute_numerical_summary,
    compute_sturges_bins,
)


def _write_synthetic_univariate_snapshot(base_dir: Path) -> Path:
    snapshot_id = "phase1_transformed_transform_20261127T224625Z"
    snap_dir = base_dir / snapshot_id
    snap_dir.mkdir(parents=True, exist_ok=True)

    wallet_rows: list[dict[str, object]] = []
    for cohort, n_wallets in (("illicit", 20), ("suspicious", 40), ("licit", 50), ("unlabeled", 15)):
        for i in range(n_wallets):
            lifetime = float((i + 1) * (2 if cohort == "illicit" else 1))
            cv_all = 0.2 + 0.1 * (i + 1)
            cv_out = 0.15 + 0.08 * (i + 1)
            wallet_rows.append(
                {
                    "wallet_address": f"T{cohort[:3].upper()}{i:05d}",
                    "wallet_class": cohort,
                    "min_hop_level": ((i % 5) + 1) if cohort == "suspicious" else None,
                    "tx_lifetime_days": lifetime,
                    "log1p_tx_lifetime_days": math.log1p(lifetime),
                    "burst_ratio_usdt": min(1.0, 0.1 + 0.02 * i),
                    "jaccard_index": 0.0 if i % 4 else 0.55,
                    "cv_delta_t_all": cv_all,
                    "log1p_cv_delta_t_all": math.log1p(cv_all),
                    "log1p_cv_delta_t_out": math.log1p(cv_out),
                    "log1p_total_tx_count": math.log1p(i + 2),
                    "log1p_usdt_volume": math.log1p((i + 1) * 100.0),
                    "elig_h2_ge5": bool(i % 2 == 0),
                    "elig_h4": bool(i % 3 == 0),
                    "elig_h6_all": True,
                    "elig_h6_out": bool(i % 2 == 0),
                    "out_degree_usdt": i % 5,
                    "trx_tx_count": i + 1,
                }
            )
    wf_df = pd.DataFrame(wallet_rows)

    tx_rows = [
        {
            "tx_hash": f"0x{i:06x}",
            "block_timestamp": pd.Timestamp(f"2026-{(i % 6) + 1:02d}-15T00:00:00Z"),
            "token_symbol": "USDT" if i % 3 == 0 else "TRX",
            "amount": float(10 + i),
            "is_valid_for_features": True,
        }
        for i in range(60)
    ]
    tx_df = pd.DataFrame(tx_rows)

    conn = duckdb.connect(database=":memory:")
    try:
        for name, frame in (("wallet_features", wf_df), ("clean_transactions", tx_df)):
            conn.register(name, frame)
            out_pq = str(snap_dir / f"{snapshot_id}__{name}.parquet").replace("'", "''")
            conn.execute(f"COPY {name} TO '{out_pq}' (FORMAT PARQUET)")
    finally:
        conn.close()

    manifest = {
        "snapshot": snapshot_id,
        "directory": snapshot_id,
        "phase": 1,
        "stage": "transformed",
        "schema": "transform",
        "partial": False,
        "created_at": "2026-11-27T22:54:44+00:00",
        "tables": {
            "wallet_features": {
                "file": f"{snapshot_id}__wallet_features.parquet",
                "rows": len(wf_df),
                "columns": list(wf_df.columns),
            },
            "clean_transactions": {
                "file": f"{snapshot_id}__clean_transactions.parquet",
                "rows": len(tx_df),
                "columns": list(tx_df.columns),
            },
        },
    }
    (snap_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return snap_dir


class TestEdaUnivariate(unittest.TestCase):
    def test_sturges_bins_bounds(self) -> None:
        self.assertEqual(compute_sturges_bins(1), 12)
        self.assertEqual(compute_sturges_bins(1024), 12)
        self.assertGreaterEqual(compute_sturges_bins(50_000), 17)
        self.assertEqual(compute_sturges_bins(10**20), 50)

    def test_univariate_metrics_and_end_to_end_runner(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snap_dir = _write_synthetic_univariate_snapshot(root / "load")
            out_base = root / "eda"
            snapshot = load_transformed_snapshot(snap_dir)

            num_summary = compute_numerical_summary(snapshot)
            self.assertEqual(int(num_summary["n_total"].iloc[0]), 125)
            self.assertIn("log1p_tx_lifetime_days", set(num_summary["feature"]))
            self.assertIn("tukey_outlier_share", set(num_summary.columns))

            cat_freq = compute_categorical_frequencies(snapshot)
            hop_rows = cat_freq[cat_freq["variable"] == "min_hop_level_suspicious"]
            self.assertEqual(int(hop_rows["count"].sum()), 40)
            self.assertAlmostEqual(float(hop_rows["cumulative_share"].iloc[-1]), 1.0, places=6)

            for run_mode in ("capped", "full"):
                result = run_univariate_eda(
                    snapshot_dir=snap_dir,
                    output_base_dir=out_base,
                    mode=run_mode,
                    seed=42,
                    max_per_cohort=25,
                    verbose=False,
                )
                self.assertEqual(result["mode"], run_mode)
                self.assertEqual(len(result["generated"]), 4)
                for item in result["generated"]:
                    self.assertTrue((out_base / "univariate" / run_mode / item["figure"]).exists())
                    self.assertTrue((out_base / "univariate" / run_mode / item["table"]).exists())
                self.assertTrue(Path(result["manifest_path"]).exists())
                self.assertIn("_manifest.json", Path(result["manifest_path"]).name)


if __name__ == "__main__":
    unittest.main()
