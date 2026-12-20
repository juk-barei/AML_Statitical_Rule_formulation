"""Tests for the H1 artifact-join loader and pipeline."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import duckdb
import pandas as pd

from src.scripts.eda._shared.snapshot_io import load_transformed_snapshot
from src.scripts.hypothesis_testing.h1.data import load_h1_frame, load_h1_matched_frame
from src.scripts.hypothesis_testing.h1.main import (
    run_h1_matched_pipeline,
    run_h1_pipeline,
)

SNAPSHOT_ID = "phase1_transformed_transform_20261127T224625Z"


def _write_fixture(base: Path) -> tuple[Path, Path]:
    snap_dir = base / SNAPSHOT_ID
    snap_dir.mkdir(parents=True, exist_ok=True)

    rows = []
    # illicit: 6 wallets, longer holds, ratio 4.0
    for i in range(6):
        rows.append({
            "wallet_address": f"TI{i}", "wallet_class": "illicit",
            "usdt_in_volume": 100.0, "usdt_out_volume": 400.0,
            "in_out_vol_ratio_usdt": 4.0, "h1_pass_15m": 0.0,
            "primary_seed_address": None,
        })
    # licit: 6 wallets, short holds, ratio 0.5 (fails gate)
    for i in range(6):
        rows.append({
            "wallet_address": f"TL{i}", "wallet_class": "licit",
            "usdt_in_volume": 100.0, "usdt_out_volume": 50.0,
            "in_out_vol_ratio_usdt": 0.5, "h1_pass_15m": 1.0,
            "primary_seed_address": None,
        })
    # suspicious: 4 wallets across 2 seeds
    for i in range(4):
        rows.append({
            "wallet_address": f"TS{i}", "wallet_class": "suspicious",
            "usdt_in_volume": 100.0, "usdt_out_volume": 200.0,
            "in_out_vol_ratio_usdt": 2.0, "h1_pass_15m": 1.0,
            "primary_seed_address": f"SEED{i % 2}",
        })
    wf = pd.DataFrame(rows)

    conn = duckdb.connect(database=":memory:")
    try:
        conn.register("wallet_features", wf)
        wf_pq = str(snap_dir / f"{SNAPSHOT_ID}__wallet_features.parquet").replace("'", "''")
        conn.execute(f"COPY wallet_features TO '{wf_pq}' (FORMAT PARQUET)")

        holds = []
        for i in range(6):
            holds.append({
                "wallet_address": f"TI{i}",
                "avg_hold_time_prop": 3600.0 * (i + 1),
                "min_hold_time_prop": 3600.0 * (i + 1),
            })
        for i in range(6):
            holds.append({
                "wallet_address": f"TL{i}",
                "avg_hold_time_prop": 60.0 * (i + 1),
                "min_hold_time_prop": 60.0 * (i + 1),
            })
        for i in range(4):
            holds.append({
                "wallet_address": f"TS{i}",
                "avg_hold_time_prop": 120.0 * (i + 1),
                "min_hold_time_prop": 120.0 * (i + 1),
            })
        hold_df = pd.DataFrame(holds)
        artifact = base / "2026-12-10_00-00-00_test_s1_hold_time_wallet.parquet"
        conn.register("hold_df", hold_df)
        conn.execute(f"COPY hold_df TO '{str(artifact).replace(chr(39), chr(39)*2)}' (FORMAT PARQUET)")
    finally:
        conn.close()

    manifest = {
        "snapshot": SNAPSHOT_ID, "directory": SNAPSHOT_ID, "phase": 1,
        "stage": "transformed", "schema": "transform", "partial": False,
        "created_at": "2026-11-27T22:54:44+00:00",
        "tables": {"wallet_features": {
            "file": f"{SNAPSHOT_ID}__wallet_features.parquet",
            "rows": len(wf), "columns": list(wf.columns),
        }},
    }
    (snap_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    artifact_manifest = {
        "snapshot_id": SNAPSHOT_ID, "n_wallets": len(holds),
        "directory": str(base), "artifact": artifact.name,
    }
    (base / f"{artifact.stem}_manifest.json").write_text(json.dumps(artifact_manifest), encoding="utf-8")
    return snap_dir, artifact


class TestH1(unittest.TestCase):
    def test_loader_join_and_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snap_dir, artifact = _write_fixture(Path(tmp))
            snapshot = load_transformed_snapshot(snap_dir)
            frame = load_h1_frame(snapshot, artifact_path=artifact)
            self.assertEqual(len(frame), 16)
            illicit = frame[frame["wallet_class"] == "illicit"]
            licit = frame[frame["wallet_class"] == "licit"]
            suspicious = frame[frame["wallet_class"] == "suspicious"]
            # illicit: ratio 4.0 ok but avg > 900s -> both gates fail
            self.assertTrue((illicit["s1_pass_avg"] == 0).all())
            self.assertTrue((illicit["s1_pass_min"] == 0).all())
            # licit: ratio 0.5 fails the ratio gate -> both fail despite short hold / minp
            self.assertTrue((licit["s1_pass_avg"] == 0).all())
            self.assertTrue((licit["s1_pass_min"] == 0).all())
            # suspicious: ratio 2.0 and avg <=480s (or minp=1) -> both pass
            self.assertTrue((suspicious["s1_pass_avg"] == 1).all())
            self.assertTrue((suspicious["s1_pass_min"] == 1).all())

    def test_pipeline_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snap_dir, artifact = _write_fixture(Path(tmp))
            snapshot = load_transformed_snapshot(snap_dir)
            result = run_h1_pipeline(
                snapshot=snapshot, artifact_path=artifact, out_dir=Path(tmp) / "out",
                n_boot=50, verbose=False,
            )
            self.assertIn(result["verdict"], {"support", "contradict"})
            self.assertTrue(Path(result["manifest"]).exists())

    def test_matched_loader_and_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snap_dir, artifact = _write_fixture(Path(tmp))
            snapshot = load_transformed_snapshot(snap_dir)
            wallets = pd.DataFrame(
                [
                    {"wallet_address": "TI0", "wallet_class": "illicit", "ratio": 4.0, "minp": 0.0, "seed": None},
                    {"wallet_address": "TI1", "wallet_class": "illicit", "ratio": 4.0, "minp": 0.0, "seed": None},
                    {"wallet_address": "TL0", "wallet_class": "licit", "ratio": 0.5, "minp": 1.0, "seed": None},
                    {"wallet_address": "TL1", "wallet_class": "licit", "ratio": 0.5, "minp": 1.0, "seed": None},
                    {"wallet_address": "TS0", "wallet_class": "suspicious", "ratio": 2.0, "minp": 1.0, "seed": "SEED0"},
                    {"wallet_address": "TS1", "wallet_class": "suspicious", "ratio": 2.0, "minp": 1.0, "seed": "SEED0"},
                ]
            )
            frame = load_h1_matched_frame(snapshot, artifact_path=artifact, wallets=wallets)
            self.assertEqual(len(frame), 6)
            self.assertTrue((frame.loc[frame["wallet_class"] == "suspicious", "s1_pass_avg"] == 1).all())

            result = run_h1_matched_pipeline(
                snapshot=snapshot,
                artifact_path=artifact,
                out_dir=Path(tmp) / "out_matched",
                cohort_frame=wallets,
                n_boot=50,
                verbose=False,
            )
            self.assertEqual(result["scope"], "matched")
            self.assertIn(result["verdict"], {"support", "contradict"})
            self.assertTrue(Path(result["manifest"]).exists())


if __name__ == "__main__":
    unittest.main()
