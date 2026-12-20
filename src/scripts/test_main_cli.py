"""Tests for unified pipeline orchestrator in main.py."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import main as root_main


class TestMainCli(unittest.TestCase):
    def test_default_parse_args(self) -> None:
        args = root_main.parse_args([])
        self.assertEqual(args.mode, "capped")
        self.assertFalse(args.include_etl)
        self.assertEqual(args.stages, ["eda", "ht", "stl", "viz"])
        self.assertEqual(args.stl_mode, "both")
        self.assertFalse(args.skip_after_resampling)
        self.assertEqual(args.n_boot, 1_000)

    def test_full_mode_and_include_etl_dispatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            with (
                patch.object(root_main, "run_etl_pipeline", autospec=True) as m_etl,
                patch.object(root_main, "load_transformed_snapshot", autospec=True, return_value=object()) as m_snap,
                patch.object(root_main, "run_univariate_eda", autospec=True, return_value={"ok": 1}) as m_uni,
                patch.object(root_main, "run_bivariate_eda", autospec=True, return_value={"ok": 1}),
                patch.object(root_main, "run_multivariate_eda", autospec=True, return_value={"ok": 1}),
                patch.object(root_main, "run_additional_eda", autospec=True, return_value={"ok": 1}),
                patch.object(root_main, "run_h2_pipeline", autospec=True, return_value={"ok": 1}) as m_h2,
                patch.object(root_main, "run_h4_pipeline", autospec=True, return_value={"ok": 1}),
                patch.object(root_main, "run_h6_pipeline", autospec=True, return_value={"ok": 1}),
                patch.object(root_main, "run_statistical_learning", autospec=True, return_value={"ok": 1}) as m_stl,
                patch("src.scripts.statistical_learning.rule_based.main.run_rule_based", autospec=True, return_value={"ok": 1}) as m_rb,
            ):
                rc = root_main.main(["--mode", "full", "--include-etl", "--skip-after-resampling", "--benchmark_report", "False", "--output-dir", str(out), "--quiet"])
                self.assertEqual(rc, 0)
                m_etl.assert_called_once()
                self.assertEqual(m_uni.call_args.kwargs["mode"], "full")
                self.assertEqual(m_h2.call_args.kwargs["sampler"].name, "full")
                self.assertEqual(m_rb.call_args.kwargs["mode"], "full")
                self.assertEqual(m_rb.call_args.kwargs["output_base_dir"], out / "statistical_learning" / "rule_based")
                self.assertEqual(m_stl.call_args.kwargs["mode"], "full")
                self.assertEqual(m_stl.call_args.kwargs["output_base_dir"], out / "statistical_learning" / "ml")

    def test_run_etl_pipeline_passes_required_cli_flags(self) -> None:
        with patch.object(root_main.subprocess, "run", autospec=True) as m_sub:
            root_main.run_etl_pipeline(verbose=False)
        cmds = [call.args[0][2:] for call in m_sub.call_args_list]
        self.assertEqual(len(cmds), 6)
        self.assertEqual(
            cmds[0],
            ["src.scripts.etl.extract.main", "--source", "online_db", "--pos-db-type", "illicit", "--schema", "illicit", "--resume"],
        )
        self.assertEqual(
            cmds[1],
            ["src.scripts.etl.extract.main", "--source", "online_db", "--pos-db-type", "licit", "--schema", "licit", "--resume"],
        )
        self.assertEqual(cmds[2], ["src.scripts.etl.transform.clean.main"])
        self.assertEqual(cmds[3], ["src.scripts.etl.transform.cohort.main"])
        self.assertEqual(cmds[4], ["src.scripts.etl.transform.features.main"])
        self.assertEqual(
            cmds[5],
            ["src.scripts.etl.load.main", "--schema", "transform", "--stage", "transformed"],
        )

    def test_after_resampling_runs_resampling_before_h2_h4_h6(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            call_order: list[str] = []
            with (
                patch.object(root_main, "load_transformed_snapshot", autospec=True, return_value=object()),
                patch.object(
                    root_main,
                    "run_resampling_pipeline",
                    autospec=True,
                    side_effect=lambda **kw: call_order.append("resampling") or {"paths": {}},
                ) as m_resamp,
                patch.object(root_main, "matched_sampler", autospec=True, return_value=lambda *a, **k: None) as m_sampler,
                patch.object(
                    root_main,
                    "run_h2_pipeline",
                    autospec=True,
                    side_effect=lambda **kw: call_order.append("h2") or {"ok": 1},
                ),
                patch.object(root_main, "run_h4_pipeline", autospec=True, return_value={"ok": 1}),
                patch.object(root_main, "run_h6_pipeline", autospec=True, return_value={"ok": 1}),
            ):
                rc = root_main.main(["--stages", "ht", "--benchmark_report", "False", "--output-dir", str(out), "--quiet"])
            self.assertEqual(rc, 0)
            m_resamp.assert_called_once()
            expected_shared = out / "hypothesis_testing" / "after_resampling" / "shared"
            self.assertEqual(m_resamp.call_args.kwargs["output_dir"], expected_shared)
            self.assertEqual(m_sampler.call_args.kwargs["cohort_dir"], expected_shared)
            # First h2 call is before_resampling; second h2 call is after_resampling after resampling
            self.assertEqual(call_order, ["h2", "resampling", "h2"])

    def test_overwrite_artifact_and_csv_rows(self) -> None:
        import csv
        from src.scripts.output_utils import append_csv_rows, get_artifact_output_path

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            old_art = get_artifact_output_path(out, "plot", "png", username="alice", timestamp="2026-01-01_00-00-00")
            old_art.write_text("old", encoding="utf-8")
            other_art = get_artifact_output_path(out, "plot", "png", username="bob", timestamp="2026-01-01_00-00-00")
            other_art.write_text("bob", encoding="utf-8")

            new_art = get_artifact_output_path(out, "plot", "png", username="alice", timestamp="2026-01-02_00-00-00", overwrite=True)
            self.assertFalse(old_art.exists())
            self.assertTrue(other_art.exists())
            self.assertEqual(new_art.name, "2026-01-02_00-00-00_alice_plot.png")

            csv_path = out / "alice_metrics.csv"
            append_csv_rows(csv_path, [{"mode": "capped", "val": 1}, {"mode": "full", "val": 2}], username="alice", timestamp="t1")
            append_csv_rows(csv_path, [{"mode": "capped", "val": 3}], username="alice", timestamp="t2", overwrite=True)

            with csv_path.open("r", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 3)
            self.assertEqual(rows[0]["overwritten"], "True")   # capped, t1 -> overwritten
            self.assertEqual(rows[1]["overwritten"], "False")  # full, t1 -> untouched
            self.assertEqual(rows[2]["overwritten"], "False")  # capped, t2 -> new

    def test_benchmark_overwrite_passthrough_and_output_utils_edge_cases(self) -> None:
        import csv
        import pandas as pd
        from src.scripts.output_utils import (
            append_csv_rows,
            append_dataframe_csv,
            get_artifact_output_path,
        )

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            with patch.object(root_main, "run_benchmark", autospec=True, return_value={}) as m_bench:
                rc = root_main.main(["--stages", "stl", "--n-jobs", "max", "--output-dir", str(out), "--quiet"])
            self.assertEqual(rc, 0)
            self.assertEqual(m_bench.call_args.kwargs["overwrite"], False)
            self.assertEqual(m_bench.call_args.kwargs["n_jobs"], "max")

            # Glob isolation: alice must not delete bob_alice's artifact
            bob_alice = out / "2026-01-01_00-00-00_bob_alice_plot.png"
            bob_alice.write_text("keep", encoding="utf-8")
            get_artifact_output_path(out, "plot", "png", username="alice", timestamp="2026-01-02_00-00-00", overwrite=True)
            self.assertTrue(bob_alice.exists())

            # Schema expansion on overwrite=False append must align columns
            schema_csv = out / "alice_schema.csv"
            append_csv_rows(schema_csv, [{"mode": "capped", "a": 1}], username="alice", timestamp="t1")
            append_csv_rows(schema_csv, [{"mode": "full", "b": 2, "a": 3}], username="alice", timestamp="t2")
            with schema_csv.open("r", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(rows[1]["a"], "3")
            self.assertEqual(rows[1]["b"], "2")

            # Empty header-only CSV must not crash append_dataframe_csv(..., overwrite=True)
            empty_df_csv = out / "alice_empty.csv"
            append_dataframe_csv(empty_df_csv, pd.DataFrame(columns=["mode", "val"]), username="alice", timestamp="t0")
            append_dataframe_csv(empty_df_csv, pd.DataFrame([{"mode": "capped", "val": 10}]), username="alice", timestamp="t1", overwrite=True)
            res_df = pd.read_csv(empty_df_csv)
            self.assertEqual(len(res_df), 1)
            self.assertEqual(int(res_df.loc[0, "val"]), 10)

    def test_ragged_legacy_csv_normalization_and_overwrite(self) -> None:
        import csv
        import pandas as pd
        from src.scripts.output_utils import (
            append_csv_rows,
            append_dataframe_csv,
            normalize_csv_file,
        )

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)

            # Type A: K-column header followed by (K+3)-column metadata+overwritten rows
            k3_csv = out / "alice_k3.csv"
            k3_csv.write_text(
                "hypothesis,metric,val\n"
                "H2,mean,1.5\n"
                "2026-12-03_18-04-25,alice,H2,mean,2.5,False\n",
                encoding="utf-8",
            )
            append_csv_rows(
                k3_csv,
                [{"hypothesis": "H2", "metric": "mean", "val": 3.5}],
                username="alice",
                timestamp="2026-12-04_12-00-00",
                overwrite=True,
            )
            with k3_csv.open("r", encoding="utf-8") as f:
                k3_rows = list(csv.DictReader(f))
            self.assertEqual(len(k3_rows), 3)
            self.assertEqual(
                list(k3_rows[0].keys()),
                ["timestamp", "username", "hypothesis", "metric", "val", "overwritten"],
            )
            self.assertEqual(k3_rows[0]["val"], "1.5")
            self.assertEqual(k3_rows[0]["overwritten"], "True")
            self.assertEqual(k3_rows[1]["val"], "2.5")
            self.assertEqual(k3_rows[1]["overwritten"], "True")
            self.assertEqual(k3_rows[2]["val"], "3.5")
            self.assertEqual(k3_rows[2]["overwritten"], "False")
            self.assertFalse(normalize_csv_file(k3_csv))

            # Type B: (K)-column header with timestamp,username followed by (K+1)-column rows
            k1_csv = out / "alice_k1.csv"
            k1_csv.write_text(
                "timestamp,username,mode,val\n"
                "2026-12-03_16-44-12,alice,capped,10\n"
                "2026-12-03_21-22-35,alice,capped,20,False\n",
                encoding="utf-8",
            )
            append_dataframe_csv(
                k1_csv,
                pd.DataFrame([{"mode": "capped", "val": 30}]),
                username="alice",
                timestamp="2026-12-04_12-00-00",
                overwrite=True,
            )
            df = pd.read_csv(k1_csv)
            self.assertEqual(list(df.columns), ["timestamp", "username", "mode", "val", "overwritten"])
            self.assertEqual(list(df["val"]), [10, 20, 30])
            self.assertEqual(list(df["overwritten"]), [True, True, False])

            # Direct normalize_csv_file on legacy K+1 file is idempotent
            norm_csv = out / "alice_norm.csv"
            norm_csv.write_text(
                "timestamp,username,mode,val\n"
                "2026-12-03_16-44-12,alice,capped,10\n"
                "2026-12-03_21-22-35,alice,capped,20,False\n",
                encoding="utf-8",
            )
            self.assertTrue(normalize_csv_file(norm_csv))
            self.assertFalse(normalize_csv_file(norm_csv))


if __name__ == "__main__":
    unittest.main()
