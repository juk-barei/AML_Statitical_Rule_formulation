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
from src.scripts.eda.additional.metrics import (
    compute_h2_simpson_paradox_metrics,
    compute_h3_rolling_window_metrics,
    compute_h6_sessionization_metrics,
    compute_s1_volume_diagnostics,
    compute_s1_volume_rank_curve,
    compute_threshold_sweeps,
    compute_unified_phase1_nflow,
)


def _write_synthetic_additional_snapshot(base_dir: Path) -> Path:
    snapshot_id = "phase1_transformed_transform_20261127T224625Z"
    snap_dir = base_dir / snapshot_id
    snap_dir.mkdir(parents=True, exist_ok=True)

    wallet_rows: list[dict[str, object]] = []
    tx_rows: list[dict[str, object]] = []
    tx_idx = 0
    base_ts = pd.Timestamp("2023-09-26 12:00:00+00:00")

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
                    "log1p_total_tx_count": math.log1p(total_tx),
                    "tx_lifetime_days": lifetime,
                    "log1p_tx_lifetime_days": None if lifetime is None else math.log1p(lifetime),
                    "burst_ratio_usdt": 0.8 if i % 3 == 0 else 0.3,
                    "elig_h2_ge5": total_tx >= 5,
                    "elig_h2_any": True,
                    "elig_h3": True,
                    "out_degree_usdt": 8 if cohort == "illicit" else 5,
                    "amount_cv_usdt": 0.02 if cohort == "illicit" else 0.85,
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
                    "usdt_in_volume": (
                        None
                        if i % 5 == 0
                        else float((i + 1) * (10 if cohort == "illicit" else 100))
                    ),
                    "usdt_out_volume": (
                        None
                        if i % 7 == 0
                        else float((i + 1) * (5 if cohort == "illicit" else 50))
                    ),
                    "in_out_vol_ratio_usdt": (
                        None if (i % 5 == 0 or i % 7 == 0) else 0.5
                    ),
                    "h1_pass_15m": 1.0 if i % 2 == 0 else 0.0,
                    "primary_seed_address": f"TSEED{i % 5}" if cohort == "suspicious" else None,
                    "min_hop_level": (i % 5) + 1 if cohort == "suspicious" else None,
                }
            )
            funder = f"TFUND{i:04d}"
            # TRX funding transaction
            tx_rows.append(
                {
                    "tx_hash": f"0x{tx_idx:06x}",
                    "from_address": funder,
                    "to_address": addr,
                    "token_symbol": "TRX",
                    "amount": 100.0,
                    "block_timestamp": base_ts + pd.Timedelta(seconds=30 * i),
                    "is_valid_for_features": True,
                    "is_1sun_dust": bool(i % 2 == 1),
                }
            )
            tx_idx += 1
            # Multiple USDT transactions to simulate bursts and sessions
            for k in range(5):
                tx_rows.append(
                    {
                        "tx_hash": f"0x{tx_idx:06x}",
                        "from_address": addr,
                        "to_address": funder if (i + k) % 3 == 0 else f"TREC{i:04d}_{k}",
                        "token_symbol": "USDT",
                        "amount": 20.0 if cohort == "illicit" else float(10 * (k + 1)),
                        "block_timestamp": base_ts + pd.Timedelta(seconds=120 * k + 3600 * (i % 3)),
                        "is_valid_for_features": True,
                        "is_1sun_dust": False,
                    }
                )
                tx_idx += 1

    # Include dedicated named addresses for timeline plot robustness
    for name, cohort, amt in (
        ("TQj7KsZtKUajkAL4F9B5ussRgJb45NCQZ5", "illicit", 20.0),
        ("TJyAeRmWTLNcn3PSZdqib7EYzKy6mfW2vG", "licit", 150.0),
    ):
        wallet_rows.append(
            {
                "wallet_address": name,
                "wallet_class": cohort,
                "total_tx_count": 15,
                "log1p_total_tx_count": math.log1p(15),
                "tx_lifetime_days": 10.0,
                "log1p_tx_lifetime_days": math.log1p(10.0),
                "burst_ratio_usdt": 0.85,
                "elig_h2_ge5": True,
                "elig_h2_any": True,
                "elig_h3": True,
                "out_degree_usdt": 10,
                "amount_cv_usdt": 0.01 if cohort == "illicit" else 0.9,
                "elig_h4": True,
                "jaccard_index": 0.5,
                "h4_pass": 1.0,
                "cv_delta_t_all": 0.14 if cohort == "illicit" else 1.8,
                "log1p_cv_delta_t_all": math.log1p(0.14 if cohort == "illicit" else 1.8),
                "elig_h6_all": True,
                "elig_h6_out": True,
                "trx_volume": 50.0,
                "trx_volume_excl_4444": 50.0,
                "trx_tx_count": 3,
                "trx_tx_count_excl_4444": 3,
                "trx_tx_count_nodust": 1,
                "usdt_in_volume": 500.0,
                "usdt_out_volume": 450.0,
                "in_out_vol_ratio_usdt": 0.9,
                "h1_pass_15m": 0.0,
                "primary_seed_address": None,
                "min_hop_level": None,
            }
        )
        for step in range(8):
            tx_rows.append(
                {
                    "tx_hash": f"0x{tx_idx:06x}",
                    "from_address": name,
                    "to_address": f"TMULE_{name[:4]}_{step}",
                    "token_symbol": "USDT",
                    "amount": amt if cohort == "illicit" else float(amt + step * 25),
                    "block_timestamp": base_ts + pd.Timedelta(minutes=5 * step),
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
            self.assertEqual(int(nflow[nflow["gate_id"] == "01_universe"]["n_eligible"].sum()), 86)
            self.assertTrue(((nflow["n_eligible"] + nflow["n_dropped"]) == nflow["n_universe"]).all())

            # Verify metrics compute cleanly
            strat_df, scatter_df = compute_h2_simpson_paradox_metrics(snapshot)
            self.assertGreater(len(strat_df), 0)
            self.assertGreater(len(scatter_df), 0)

            gap_df, sens_df, cv_scatter_df = compute_h6_sessionization_metrics(snapshot)
            self.assertGreater(len(gap_df), 0)
            self.assertGreater(len(sens_df), 0)
            self.assertGreater(len(cv_scatter_df), 0)

            sweeps_df = compute_threshold_sweeps(snapshot)
            s2_lt7 = sweeps_df[(sweeps_df["sweep_name"] == "h2_lifetime_days") & (sweeps_df["threshold"] == 7.0)].set_index("wallet_class")["pass_rate"]
            s2_b75 = sweeps_df[(sweeps_df["sweep_name"] == "h2_burst_ratio_usdt") & (sweeps_df["threshold"] == 0.75)].set_index("wallet_class")["pass_rate"]
            for cohort in s2_lt7.index:
                self.assertAlmostEqual(float(s2_lt7.loc[cohort]), float(s2_b75.loc[cohort]), places=12)

            deg_df, motif_df, _time_df = compute_h3_rolling_window_metrics(snapshot)
            self.assertGreater(len(deg_df), 0)
            self.assertGreater(len(motif_df), 0)

            s1 = compute_s1_volume_diagnostics(snapshot)
            composition = s1["composition"]
            summary = s1["summary"]
            self.assertEqual(len(composition), 8)
            self.assertEqual(len(summary), 8)
            self.assertTrue(
                (
                    composition["n_null"]
                    + composition["n_zero"]
                    + composition["n_positive"]
                    == composition["n_wallets"]
                ).all()
            )
            self.assertTrue((composition["lie_factor_bar"] == 1.0).all())

            curve = compute_s1_volume_rank_curve(snapshot, n_points=50)
            self.assertFalse(curve.empty)
            self.assertTrue((curve["volume"] > 0).all())
            self.assertEqual(set(curve["feature"]), {"in_vol", "out_vol"})
            summary_by_key = summary.set_index(["feature", "wallet_class"])["n_positive"]
            for (feature, cohort), group in curve.groupby(["feature", "wallet_class"]):
                self.assertEqual(len(group), 50)
                self.assertEqual(int(group["n_positive"].iloc[0]), int(summary_by_key.loc[(feature, cohort)]))
                volumes = group.sort_values("percentile")["volume"].to_numpy()
                self.assertTrue((volumes[1:] >= volumes[:-1]).all())

            for run_mode in ("capped", "full"):
                result = run_additional_eda(
                    snapshot_dir=snap_dir,
                    output_base_dir=out_base,
                    mode=run_mode,
                    verbose=False,
                )
                self.assertEqual(result["mode"], run_mode)
                expected_generated = 17 if run_mode == "full" else 7
                self.assertEqual(len(result["generated"]), expected_generated)
                for item in result["generated"]:
                    self.assertTrue((out_base / "additional" / run_mode / item["figure"]).exists())
                    self.assertTrue((out_base / "additional" / run_mode / item["table"]).exists())
                if run_mode == "full":
                    figures = {item["figure"] for item in result["generated"]}
                    self.assertTrue(any("08_s1_volume_composition" in name for name in figures))
                    self.assertTrue(any("09_s1_volume_wallet_rank_curve" in name for name in figures))
                    self.assertTrue(any("10a_s1_hold_time_distribution_prop" in name for name in figures))
                    self.assertTrue(any("10b_s1_hold_time_distribution_fifo" in name for name in figures))
                    self.assertTrue(any("11_s1_hold_time_ecdf" in name for name in figures))
                    self.assertTrue(any("12_s1_hold_time_eligibility" in name for name in figures))
                    self.assertTrue(any("13_s1_out_in_ratio" in name for name in figures))
                    self.assertTrue(any("14_s1_hold_time_variants" in name for name in figures))
                    self.assertTrue(any("15_s1_frames_conjunction" in name for name in figures))
                    self.assertTrue(any("16_s1_design_preview" in name for name in figures))
                else:
                    figures = {item["figure"] for item in result["generated"]}
                    self.assertFalse(any("s1_volume" in name for name in figures))
                self.assertTrue(Path(result["manifest_path"]).exists())
                self.assertIn("_manifest.json", Path(result["manifest_path"]).name)


if __name__ == "__main__":
    unittest.main()
