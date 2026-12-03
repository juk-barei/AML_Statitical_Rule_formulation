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
        self.assertEqual(args.stages, ["eda", "ht", "stl"])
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
                self.assertEqual(m_stl.call_args.kwargs["mode"], "full")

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


if __name__ == "__main__":
    unittest.main()
