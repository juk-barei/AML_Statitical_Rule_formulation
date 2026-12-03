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
            ):
                rc = root_main.main(["--mode", "full", "--include-etl", "--skip-after-resampling", "--output-dir", str(out), "--quiet"])
                self.assertEqual(rc, 0)
                m_etl.assert_called_once()
                m_snap.assert_called_once()
                self.assertEqual(m_uni.call_args.kwargs["mode"], "full")
                self.assertEqual(m_h2.call_args.kwargs["sampler"].name, "full")
                self.assertEqual(m_stl.call_args.kwargs["mode"], "full")


if __name__ == "__main__":
    unittest.main()
