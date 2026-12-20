"""Unit tests for src/scripts/check_invariants.py."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from src.scripts import check_invariants as ci


class TestCheckInvariants(unittest.TestCase):
    def _make_repo(self, tmp: Path) -> Path:
        (tmp / "docs" / "dev").mkdir(parents=True)
        (tmp / "outputs" / "etl" / "load").mkdir(parents=True)
        (tmp / "src" / "scripts").mkdir(parents=True)
        return tmp

    def test_doc_headers_accept_valid_and_flag_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_repo(Path(tmp))
            (root / "AGENTS.md").write_text(
                "# AGENTS\n<!-- Last updated: 2026-12-20 | Edit count: 3 -->\n",
                encoding="utf-8",
            )
            (root / "README.md").write_text(
                "# README\n<!-- Created: 2026-12-01 | Last updated: 2026-12-20 | Edit count: 2 -->\n",
                encoding="utf-8",
            )
            (root / "docs" / "dev" / "missing.md").write_text(
                "# Missing Header\nNo metadata here.\n",
                encoding="utf-8",
            )
            findings = ci.check_doc_headers(root)
            self.assertEqual(len(findings), 1)
            self.assertEqual(findings[0].check, "doc-header")
            self.assertIn("docs/dev/missing.md:1", findings[0].location)

    def test_doc_paths_checks_concrete_paths_and_ignores_patterns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_repo(Path(tmp))
            (root / "src" / "scripts" / "real.py").write_text("", encoding="utf-8")
            (root / "AGENTS.md").write_text(
                "\n".join([
                    "# AGENTS",
                    "<!-- Last updated: 2026-12-20 | Edit count: 1 -->",
                    "- real: `src/scripts/real.py`",
                    "- wildcard ignored: `outputs/etl/load/phase*`",
                    "- placeholder ignored: `docs/dev/<name>.md`",
                    "- brace ignored: `src/scripts/{etl,eda}`",
                    "- missing secret ignored: `src/.env`",
                    "- broken: `src/scripts/does_not_exist.py`",
                ]),
                encoding="utf-8",
            )
            findings = ci.check_doc_paths(root)
            self.assertEqual(len(findings), 1)
            self.assertEqual(findings[0].check, "doc-path")
            self.assertIn("src/scripts/does_not_exist.py", findings[0].message)

    def test_snapshot_manifests_valid_and_missing_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_repo(Path(tmp))
            load_dir = root / "outputs" / "etl" / "load"

            good = load_dir / "phase1_transformed_transform_20261127T224625Z"
            good.mkdir()
            (good / "manifest.json").write_text(
                json.dumps({
                    "snapshot": good.name,
                    "directory": good.name,
                    "phase": 1,
                    "stage": "transformed",
                    "schema": "transform",
                }),
                encoding="utf-8",
            )

            incomplete = load_dir / "phase1_raw_illicit_20261123T043155Z"
            incomplete.mkdir()
            (incomplete / "manifest.json").write_text(
                json.dumps({"snapshot": incomplete.name, "phase": 1}),
                encoding="utf-8",
            )

            no_manifest = load_dir / "phase1_raw_licit_20261123T043744Z"
            no_manifest.mkdir()

            # Non-matching directory should be ignored.
            (load_dir / "transformed_avg_holding_time").mkdir()

            findings = ci.check_snapshot_manifests(root)
            self.assertEqual(len(findings), 2)
            self.assertIn("missing required field(s): directory, stage, schema", findings[0].message)
            self.assertIn("missing manifest.json", findings[1].message)

    def test_main_returns_zero_when_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_repo(Path(tmp))
            (root / "AGENTS.md").write_text(
                "# AGENTS\n<!-- Last updated: 2026-12-20 | Edit count: 1 -->\n",
                encoding="utf-8",
            )
            rc = ci.main(["--repo-root", str(root), "--quiet"])
            self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
