"""Pure-rule, DuckDB SQL parity, and synthetic-Parquet fixture tests for resampling."""
from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path

import duckdb
import pandas as pd

from src.scripts.eda._shared.snapshot_io import load_transformed_snapshot
from src.scripts.hypothesis_testing.h2.main import run_h2_pipeline
from src.scripts.hypothesis_testing.resampling import (
    SamplingDesign,
    all_stratum_keys,
    allocate_cem_quotas,
    build_matched_cohort,
    classify_activity_band,
    classify_has_usdt,
    compute_cluster_sampling_weight,
    format_stratum_key,
    matched_sampler,
    parse_stratum_key,
    sql_activity_band_case,
    sql_has_usdt_expr,
    sql_stratum_key_expr,
    validate_sample_budget,
)
from src.scripts.hypothesis_testing.resampling.main import main
from src.scripts.hypothesis_testing.shared import SampleRequest

SNAPSHOT_ID = "phase1_transformed_transform_20261127T224625Z"


def _write_synthetic_resampling_snapshot(base_dir: Path, snapshot_id: str = SNAPSHOT_ID) -> Path:
    snap_dir = base_dir / snapshot_id
    snap_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, object]] = []

    # Illicit: 20 wallets across multiple activity bands (including tx=0 and tx=1) & token mixes.
    tx_grid = (0, 1, 3, 10, 40, 150)
    for i in range(20):
        tx = tx_grid[i % len(tx_grid)]
        usdt = tx if i % 3 != 0 else 0
        days = 40.0 + i * 2.0
        rows.append(
            {
                "wallet_address": f"TILL{i:04d}",
                "wallet_class": "illicit",
                "primary_seed_address": None,
                "seed_count": 1,
                "total_tx_count": tx,
                "usdt_tx_count": usdt,
                "tx_lifetime_days": days,
                "log1p_tx_lifetime_days": math.log1p(days) if tx >= 1 else None,
                "burst_ratio_usdt": 0.4,
                "elig_h2_ge5": tx >= 5 and usdt >= 5,
                "h2_pass_ge5": 0.0,
                "elig_h2_any": usdt >= 1,
                "h2_pass_any_usdt": 0.0,
            }
        )

    # Licit: heavy dust skew (many tx=1 TRX-only) + sufficient active controls in every stratum.
    for i in range(180):
        tx = 1 if i < 60 else tx_grid[(i - 60) % len(tx_grid)]
        usdt = 0 if i < 60 else (tx if ((i - 60) // len(tx_grid)) % 2 == 0 else 0)
        days = 5.0 + (i % 15) * 1.2
        rows.append(
            {
                "wallet_address": f"TLIC{i:04d}",
                "wallet_class": "licit",
                "primary_seed_address": None,
                "seed_count": 1,
                "total_tx_count": tx,
                "usdt_tx_count": usdt,
                "tx_lifetime_days": days,
                "log1p_tx_lifetime_days": math.log1p(days) if tx >= 1 else None,
                "burst_ratio_usdt": 0.6,
                "elig_h2_ge5": tx >= 5 and usdt >= 5,
                "h2_pass_ge5": 1.0 if i % 7 == 0 else 0.0,
                "elig_h2_any": usdt >= 1,
                "h2_pass_any_usdt": 1.0 if i % 5 == 0 else 0.0,
            }
        )

    # Suspicious: 5 normal seeds (sizes 4..8) + 1 mega-seed (size 25 > max_cluster_size=10 in test).
    for s in range(5):
        for j in range(4 + s):
            days = 20.0 + s * 3.0 + j * 0.2
            rows.append(
                {
                    "wallet_address": f"TSUSP_S{s}_{j:03d}",
                    "wallet_class": "suspicious",
                    "primary_seed_address": f"TSEED{s:02d}",
                    "seed_count": 1,
                    "total_tx_count": 8,
                    "usdt_tx_count": 5,
                    "tx_lifetime_days": days,
                    "log1p_tx_lifetime_days": math.log1p(days),
                    "burst_ratio_usdt": 0.5,
                    "elig_h2_ge5": True,
                    "h2_pass_ge5": 0.0,
                    "elig_h2_any": True,
                    "h2_pass_any_usdt": 0.0,
                }
            )
    for j in range(25):
        rows.append(
            {
                "wallet_address": f"TSUSP_MEGA_{j:03d}",
                "wallet_class": "suspicious",
                "primary_seed_address": "TSEED_MEGA",
                "seed_count": 1,
                "total_tx_count": 12,
                "usdt_tx_count": 6,
                "tx_lifetime_days": 15.0,
                "log1p_tx_lifetime_days": math.log1p(15.0),
                "burst_ratio_usdt": 0.5,
                "elig_h2_ge5": True,
                "h2_pass_ge5": 0.0,
                "elig_h2_any": True,
                "h2_pass_any_usdt": 0.0,
            }
        )

    # Unlabeled: must never leak into matched 3-arm sample, but must appear in n-flow.
    for i in range(7):
        rows.append(
            {
                "wallet_address": f"TUNL{i:04d}",
                "wallet_class": "unlabeled",
                "primary_seed_address": None,
                "seed_count": 0,
                "total_tx_count": 2,
                "usdt_tx_count": 1,
                "tx_lifetime_days": 1.0,
                "log1p_tx_lifetime_days": math.log1p(1.0),
                "burst_ratio_usdt": 0.1,
                "elig_h2_ge5": False,
                "h2_pass_ge5": 0.0,
                "elig_h2_any": True,
                "h2_pass_any_usdt": 0.0,
            }
        )

    df = pd.DataFrame(rows)
    conn = duckdb.connect(database=":memory:")
    try:
        conn.register("wallet_features", df)
        pq = str(snap_dir / f"{snapshot_id}__wallet_features.parquet").replace("'", "''")
        conn.execute(f"COPY wallet_features TO '{pq}' (FORMAT PARQUET)")
    finally:
        conn.close()
    manifest = {
        "snapshot": snapshot_id,
        "directory": snapshot_id,
        "phase": 1,
        "stage": "transformed",
        "schema": "transform",
        "partial": False,
        "tables": {
            "wallet_features": {
                "file": f"{snapshot_id}__wallet_features.parquet",
                "rows": len(df),
                "columns": list(df.columns),
            }
        },
    }
    (snap_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return snap_dir


class TestPureStrataAndDesign(unittest.TestCase):
    def test_python_and_duckdb_sql_strata_parity(self) -> None:
        probe = pd.DataFrame(
            [
                {"total_tx_count": tx, "usdt_tx_count": usdt}
                for tx in (0, 1, 2, 4, 5, 19, 20, 99, 100, 250_000)
                for usdt in (0, 1, 25)
            ]
        )
        conn = duckdb.connect(database=":memory:")
        try:
            conn.register("probe", probe)
            sql_df = conn.execute(
                f"""
                SELECT
                    total_tx_count,
                    usdt_tx_count,
                    {sql_activity_band_case()} AS band,
                    {sql_has_usdt_expr()} AS has_usdt,
                    {sql_stratum_key_expr()} AS key
                FROM probe
                """
            ).fetch_df()
        finally:
            conn.close()

        for row in sql_df.itertuples(index=False):
            py_band = classify_activity_band(int(row.total_tx_count))
            py_usdt = classify_has_usdt(int(row.usdt_tx_count))
            py_key = format_stratum_key(py_band, py_usdt)
            self.assertEqual(row.band, py_band)
            self.assertEqual(bool(row.has_usdt), py_usdt)
            self.assertEqual(row.key, py_key)
            self.assertEqual(parse_stratum_key(py_key), (py_band, py_usdt))

    def test_cem_quotas_weights_and_cap_flag(self) -> None:
        il = {"tx_2_4__usdt_true": 10, "tx_100_plus__usdt_true": 8}
        li = {"tx_2_4__usdt_true": 250, "tx_100_plus__usdt_true": 12}
        design = SamplingDesign(seed=42, matching_ratio=2.0)
        by_key = {q.stratum_key: q for q in allocate_cem_quotas(il, li, design)}

        q_uncapped = by_key["tx_2_4__usdt_true"]
        self.assertEqual(q_uncapped.n_illicit_target, 10)
        self.assertEqual(q_uncapped.n_licit_target, 20)
        self.assertFalse(q_uncapped.quota_capped)
        self.assertAlmostEqual(q_uncapped.weight_licit, 12.5)
        self.assertAlmostEqual(q_uncapped.weight_illicit, 1.0)

        q_capped = by_key["tx_100_plus__usdt_true"]
        self.assertEqual(q_capped.n_licit_desired, 16)
        self.assertEqual(q_capped.n_licit_target, 12)
        self.assertTrue(q_capped.quota_capped)
        self.assertAlmostEqual(q_capped.weight_licit, 1.0)

        self.assertEqual(len(by_key), len(all_stratum_keys()))
        self.assertAlmostEqual(compute_cluster_sampling_weight(100, 25), 4.0)
        with self.assertRaises(ValueError):
            validate_sample_budget(50, SamplingDesign(max_total_rows=40))


class TestMatchedCohortFixtureAndSampler(unittest.TestCase):
    def test_tripartite_draw_determinism_whole_seeds_and_nflow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snapshot = load_transformed_snapshot(_write_synthetic_resampling_snapshot(root / "load"))
            design = SamplingDesign(seed=42, matching_ratio=1.0, n_suspicious_seeds=3, max_cluster_size=10)

            c1 = build_matched_cohort(snapshot, design)
            c2 = build_matched_cohort(snapshot, design)
            pd.testing.assert_frame_equal(c1.wallets, c2.wallets)

            # 100% illicit census (including tx=0 and tx=1), 0 unlabeled leakage.
            vc = c1.wallets["wallet_class"].value_counts().to_dict()
            self.assertEqual(vc["illicit"], 20)
            self.assertNotIn("unlabeled", vc)

            # Every stratum with ample licit pool achieves exact 1:1 balance.
            il_strata = c1.wallets[c1.wallets["wallet_class"] == "illicit"]["stratum_key"].value_counts()
            li_strata = c1.wallets[c1.wallets["wallet_class"] == "licit"]["stratum_key"].value_counts()
            pd.testing.assert_series_equal(il_strata.sort_index(), li_strata.sort_index(), check_names=False)

            # Mega-seed excluded; exactly 3 whole seeds drawn with 0 partial seeds.
            susp_w = c1.wallets[c1.wallets["wallet_class"] == "suspicious"]
            drawn_seeds = set(susp_w["primary_seed_address"].unique())
            self.assertEqual(len(drawn_seeds), 3)
            self.assertNotIn("TSEED_MEGA", drawn_seeds)
            self.assertEqual(c1.manifest["suspicious_cluster_summary"]["n_mega_seeds_excluded"], 1)
            self.assertEqual(c1.manifest["suspicious_cluster_summary"]["n_mega_wallets_excluded"], 25)

            # Unlabeled is explicitly reported in n-flow, never silently dropped.
            unl_rows = c1.nflow[c1.nflow["wallet_class"] == "unlabeled"]
            self.assertEqual(int(unl_rows.loc[unl_rows["stage"] == "01_universe", "n_in"].iloc[0]), 7)
            self.assertEqual(int(unl_rows.loc[unl_rows["stage"] == "02_cohort_scope", "n_excluded"].iloc[0]), 7)

            # Changing seed keeps illicit census identical while changing licit controls.
            c_alt = build_matched_cohort(snapshot, SamplingDesign(seed=99, matching_ratio=1.0, n_suspicious_seeds=3, max_cluster_size=10))
            self.assertEqual(
                list(c1.wallets.loc[c1.wallets["wallet_class"] == "illicit", "wallet_address"]),
                list(c_alt.wallets.loc[c_alt.wallets["wallet_class"] == "illicit", "wallet_address"]),
            )
            self.assertNotEqual(
                list(c1.wallets.loc[c1.wallets["wallet_class"] == "licit", "wallet_address"]),
                list(c_alt.wallets.loc[c_alt.wallets["wallet_class"] == "licit", "wallet_address"]),
            )

    def test_write_and_matched_sampler_with_snapshot_guard_and_h2_plug_in(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snap_dir = _write_synthetic_resampling_snapshot(root / "load")
            snapshot = load_transformed_snapshot(snap_dir)
            cohort_dir = root / "after_shared"
            main(
                [
                    "--snapshot-dir",
                    str(snap_dir),
                    "--output-dir",
                    str(cohort_dir),
                    "--n-suspicious-seeds",
                    "3",
                    "--max-cluster-size",
                    "10",
                    "--quiet",
                ]
            )
            self.assertTrue(any(cohort_dir.glob("*_matched_cohort.parquet")))
            self.assertTrue(any(cohort_dir.glob("*_sampling_manifest.json")))
            self.assertTrue(any(cohort_dir.glob("*_nflow.csv")))

            sampler = matched_sampler(
                design=SamplingDesign(n_suspicious_seeds=3, max_cluster_size=10),
                cohort_dir=cohort_dir,
            )
            res = run_h2_pipeline(
                snapshot=snapshot,
                sampler=sampler,
                out_dir=root / "after_h2",
                n_boot=25,
                verbose=False,
            )
            self.assertIn("omnibus", res)
            h2_manifest = json.loads(Path(res["manifest_path"]).read_text())
            self.assertEqual(h2_manifest["sampler"], "matched")
            self.assertEqual(h2_manifest["output_stage"], "after_resampling")

            # Snapshot mismatch guard refuses to pair matched cohort with another snapshot.
            other_snap = load_transformed_snapshot(
                _write_synthetic_resampling_snapshot(root / "load2", snapshot_id="phase1_transformed_transform_OTHER")
            )
            with self.assertRaisesRegex(ValueError, "does not match"):
                sampler.draw(other_snap, SampleRequest(columns=("total_tx_count",)))

    def test_before_after_contrast_reads_mode_subdirs_and_omega_squared(self) -> None:
        from src.scripts.hypothesis_testing.resampling.balance import (
            build_before_after_contrast,
        )
        from src.scripts.output_utils import append_csv_rows, get_tabular_output_path

        with tempfile.TemporaryDirectory() as tmp:
            ht_root = Path(tmp)
            bef_h2 = ht_root / "before_resampling" / "full" / "h2"
            aft_h2 = ht_root / "after_resampling" / "h2"
            bef_h4 = ht_root / "before_resampling" / "capped" / "h4"
            aft_h4 = ht_root / "after_resampling" / "h4"

            append_csv_rows(
                get_tabular_output_path(bef_h2, "effects"),
                [{"contrast": "illicit_vs_licit_clean", "response": "log1p_tx_lifetime_days", "cliffs_delta": 0.466, "omega_squared": 0.1495}],
                timestamp="2026-12-03_10-00-00",
            )
            append_csv_rows(
                get_tabular_output_path(aft_h2, "effects"),
                [{"contrast": "illicit_vs_licit_clean", "response": "log1p_tx_lifetime_days", "cliffs_delta": -0.239, "omega_squared": 0.0250}],
                timestamp="2026-12-03_10-05-00",
            )
            append_csv_rows(
                get_tabular_output_path(bef_h4, "effects_conditional_positive"),
                [{"contrast": "illicit_vs_licit_conditional_positive_jaccard", "cliffs_delta": -0.826}],
                timestamp="2026-12-03_10-01-00",
            )
            append_csv_rows(
                get_tabular_output_path(aft_h4, "effects_conditional_positive"),
                [{"contrast": "illicit_vs_licit_conditional_positive_jaccard", "cliffs_delta": -0.410}],
                timestamp="2026-12-03_10-06-00",
            )

            out = build_before_after_contrast(ht_root)
            self.assertEqual(len(out), 2)
            h2_row = out[out["hypothesis"] == "H2"].iloc[0]
            self.assertEqual(h2_row["before_mode"], "full")
            self.assertAlmostEqual(float(h2_row["cliffs_delta_before"]), 0.466)
            self.assertAlmostEqual(float(h2_row["cliffs_delta_after"]), -0.239)
            self.assertAlmostEqual(float(h2_row["omega2_before"]), 0.1495)
            self.assertAlmostEqual(float(h2_row["omega2_after"]), 0.0250)
            h4_row = out[out["hypothesis"] == "H4"].iloc[0]
            self.assertEqual(h4_row["before_mode"], "capped")
            self.assertAlmostEqual(float(h4_row["cliffs_delta_after"]), -0.410)

    def test_mega_seed_rank_order_row_weights_dedup_contrast_and_empty_csv(self) -> None:
        import math

        from src.scripts.hypothesis_testing.resampling.balance import (
            build_before_after_contrast,
        )
        from src.scripts.hypothesis_testing.shared.proportions import (
            two_proportion_contrast,
            write_ht_csv,
        )
        from src.scripts.output_utils import append_csv_rows, get_tabular_output_path

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snap = load_transformed_snapshot(_write_synthetic_resampling_snapshot(root / "load"))
            # Request all 5 eligible seeds even though 1 mega-seed exists: must draw all 5 eligible seeds
            c_all = build_matched_cohort(snap, SamplingDesign(seed=42, n_suspicious_seeds=5, max_cluster_size=10))
            drawn_seeds = set(c_all.wallets.loc[c_all.wallets["wallet_class"] == "suspicious", "primary_seed_address"].unique())
            self.assertEqual(len(drawn_seeds), 5)
            self.assertNotIn("TSEED_MEGA", drawn_seeds)

            # matched_sampler WalletSample.row_weights() must work cleanly
            sample = matched_sampler(design=SamplingDesign(seed=42, n_suspicious_seeds=3, max_cluster_size=10)).draw(
                snap, SampleRequest(columns=("total_tx_count",))
            )
            self.assertEqual(len(sample.row_weights()), len(sample.wallets))

            # build_before_after_contrast must deduplicate repeated non-overwritten runs to latest timestamp
            ht_root = root / "ht_dedup"
            bef_h2 = ht_root / "before_resampling" / "capped" / "h2"
            aft_h2 = ht_root / "after_resampling" / "h2"
            append_csv_rows(
                get_tabular_output_path(bef_h2, "effects"),
                [{"contrast": "illicit_vs_licit_clean", "response": "r1", "cliffs_delta": 0.1}],
                timestamp="2026-12-03_10-00-00",
            )
            append_csv_rows(
                get_tabular_output_path(bef_h2, "effects"),
                [{"contrast": "illicit_vs_licit_clean", "response": "r1", "cliffs_delta": 0.2}],
                timestamp="2026-12-03_11-00-00",
            )
            append_csv_rows(
                get_tabular_output_path(aft_h2, "effects"),
                [{"contrast": "illicit_vs_licit_clean", "response": "r1", "cliffs_delta": -0.3}],
                timestamp="2026-12-03_12-00-00",
            )
            dedup = build_before_after_contrast(ht_root)
            self.assertEqual(len(dedup), 1)
            self.assertAlmostEqual(float(dedup.iloc[0]["cliffs_delta_before"]), 0.2)

            # write_ht_csv must preserve existing rows when called with an empty DataFrame
            p = write_ht_csv(root / "csv_guard", "res", pd.DataFrame([{"a": 1}]))
            write_ht_csv(root / "csv_guard", "res", pd.DataFrame(columns=["a"]))
            self.assertEqual(len(pd.read_csv(p)), 1)

            # 0/0 relative risk must be NaN, not inf
            rr0 = two_proportion_contrast(0, 10, 0, 10)
            self.assertTrue(math.isnan(rr0["relative_risk_a_over_b"]))


if __name__ == "__main__":
    unittest.main()
