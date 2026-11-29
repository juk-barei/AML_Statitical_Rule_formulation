"""Synthetic-Parquet fixture tests for src.scripts.eda.additional."""
from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path

import duckdb
import pandas as pd

from src.scripts.eda._shared.snapshot_io import load_transformed_snapshot
from src.scripts.eda.additional.main import run_additional_eda
from src.scripts.eda.additional.metrics import compute_unified_phase1_nflow


def _write_synthetic_additional_snapshot(base_dir: Path) -> Path:
    snapshot_id = "phase1_transformed_transform_20261127T224625Z"
    snap_dir = base_dir / snapshot_id
    snap_dir.mkdir(parents=True, exist_ok=True)

    wallet_rows: list[dict[str, object]] = []
    tx_rows: list[dict[str, object]] = []
    tx_idx = 0
    for cohort, n_wallets in (("illicit", 16), ("suspicious", 24), ("licit", 32), ("unlabeled", 12)):
        for i in range(n_wallets):
            addr = f"T{cohort[:3].upper()}{i:05d}"
            total_tx = 1 if i == 0 else (3 if i % 4 == 1 else (10 if i % 4 == 2 else 120))
            lifetime = None if total_tx <= 1 else float(i + 2)
            jaccard = 0.0 if i % 3 else 0.6
            wallet_rows.append(
                {
                    "wallet_address": addr,
                    "wallet_class": cohort,
                    "total_tx_count": total_tx,
                    "tx_lifetime_days": lifetime,
                    "log1p_tx_lifetime_days": None if lifetime is None else math.log1p(lifetime),
                    "burst_ratio_usdt": 0.8 if i % 3 == 0 else 0.3,
                    "elig_h2_ge5": total_tx >= 5,
                    "elig_h2_any": True,
                    "elig_h4": True,
                    "jaccard_index": jaccard,
                    "h4_pass": 1.0 if jaccard >= 0.50 else 0.0,
                    "cv_delta_t_all": 0.12 if i == 0 else 1.5 + 0.1 * i,
                    "log1p_cv_delta_t_all": math.log1p(0.12 if i == 0 else 1.5 + 0.1 * i),
                    "elig_h6_all": total_tx >= 5,
                    "elig_h6_out": total_tx >= 10,
                    "trx_volume": 4444.444444 if (cohort == "licit" and i % 2 == 0) else 50.0,
                    "trx_volume_excl_4444": None if (cohort == "licit" and i % 2 == 0) else 50.0,
                    "trx_tx_count": 3,
                    "trx_tx_count_excl_4444": 0 if (cohort == "licit" and i % 2 == 0) else 3,
                    "trx_tx_count_nodust": 1 if i % 2 == 0 else 0,
                }
            )
            funder = f"TFUND{i:04d}"
            tx_rows.append(
                {
                    "tx_hash": f"0x{tx_idx:06x}",
                    "from_address": funder,
                    "to_address": addr,
                    "token_symbol": "TRX",
                    "is_valid_for_features": True,
                    "is_1sun_dust": bool(i % 2 == 1),
                }
            )
            tx_idx += 1
            tx_rows.append(
                {
                    "tx_hash": f"0x{tx_idx:06x}",
                    "from_address": addr,
                    "to_address": funder if i % 3 == 0 else f"TREC{i:04d}",
                    "token_symbol": "USDT",
                    "is_valid_for_features": True,
                    "is_1sun_dust": False,
                }
            )
            tx_idx += 1

    wf_df = pd.DataFrame(wallet_rows)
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


class TestEdaAdditional(unittest.TestCase):
    def test_additional_nflow_reconciles_and_end_to_end_runner(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snap_dir = _write_synthetic_additional_snapshot(root / "load")
            out_base = root / "eda"
            snapshot = load_transformed_snapshot(snap_dir)

            nflow = compute_unified_phase1_nflow(snapshot)
            self.assertEqual(int(nflow[nflow["gate_id"] == "01_universe"]["n_eligible"].sum()), 84)
            self.assertTrue(((nflow["n_eligible"] + nflow["n_dropped"]) == nflow["n_universe"]).all())

            result = run_additional_eda(
                snapshot_dir=snap_dir,
                output_base_dir=out_base,
                verbose=False,
            )
            self.assertEqual(len(result["generated"]), 4)
            for item in result["generated"]:
                self.assertTrue((out_base / "additional" / item["figure"]).exists())
                self.assertTrue((out_base / "additional" / item["table"]).exists())
            self.assertTrue((out_base / "additional" / "manifest.json").exists())


if __name__ == "__main__":
    unittest.main()
