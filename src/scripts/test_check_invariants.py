"""Unit tests for src/scripts/check_invariants.py."""
from __future__ import annotations

import hashlib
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
                "# AGENTS\n"
                "<!-- Last updated: 2026-12-20 | Edit count: 1 -->\n"
                "- real: `src/scripts/real.py`\n"
                "- untracked runtime ignored: `outputs/etl/load/`\n"
                "- untracked archive ignored: `tasks/_archive/`\n"
                "- wildcard ignored: `outputs/etl/load/phase*`\n"
                "- placeholder ignored: `docs/dev/<name>.md`\n"
                "- brace ignored: `src/scripts/{etl,eda}`\n"
                "- missing secret ignored: `src/.env`\n"
                "- broken: `src/scripts/does_not_exist.py`\n",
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

    def test_snapshot_tables_bytes_sha256_and_orphans(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_repo(Path(tmp))
            load_dir = root / "outputs" / "etl" / "load"
            snap = load_dir / "phase1_transformed_transform_20261127T224625Z"
            snap.mkdir()

            good_name = f"{snap.name}__good.parquet"
            good_bytes = b"good-parquet-payload"
            (snap / good_name).write_bytes(good_bytes)
            good_sha = hashlib.sha256(good_bytes).hexdigest()

            bad_name = f"{snap.name}__bad.parquet"
            bad_bytes = b"actual-bytes"
            (snap / bad_name).write_bytes(bad_bytes)

            orphan_name = f"{snap.name}__orphan.parquet"
            (snap / orphan_name).write_bytes(b"stale")

            (snap / "manifest.json").write_text(
                json.dumps({
                    "snapshot": snap.name,
                    "directory": snap.name,
                    "phase": 1,
                    "stage": "transformed",
                    "schema": "transform",
                    "tables": {
                        "good": {"file": good_name, "bytes": len(good_bytes), "sha256": good_sha},
                        "bad": {"file": bad_name, "bytes": 999, "sha256": "0" * 64},
                        "missing": {"file": f"{snap.name}__missing.parquet", "bytes": 10},
                        "invalid_sha": {"file": good_name, "bytes": len(good_bytes), "sha256": "xyz"},
                    },
                }),
                encoding="utf-8",
            )

            fast_findings = ci.check_snapshot_manifests(root, verify_sha256=False)
            fast_messages = "\n".join(f.message for f in fast_findings)
            self.assertIn("byte mismatch for", fast_messages)
            self.assertIn("references missing file", fast_messages)
            self.assertIn("invalid sha256 value", fast_messages)
            self.assertIn(f"orphaned parquet file not listed in manifest: {orphan_name}", fast_messages)
            self.assertNotIn("sha256 mismatch", fast_messages)

            deep_findings = ci.check_snapshot_manifests(root, verify_sha256=True)
            deep_messages = "\n".join(f.message for f in deep_findings)
            self.assertIn("sha256 mismatch for", deep_messages)

    def test_serving_schema_drift_accepts_optional_doc_columns_and_flags_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._make_repo(Path(tmp))
            export_path = root / "src" / "scripts" / "etl" / "load" / "export_webapp.py"
            export_path.parent.mkdir(parents=True)
            export_path.write_text(
                'DDL = """\n'
                "CREATE TABLE IF NOT EXISTS wallet_serving (\n"
                "    address VARCHAR(40) NOT NULL,\n"
                "    risk_score DOUBLE PRECISION, -- comment\n"
                "    avg_hold_time_prop DOUBLE PRECISION\n"
                ");\n"
                "CREATE TABLE IF NOT EXISTS wallet_hop_serving (\n"
                "    wallet_address VARCHAR(40) NOT NULL,\n"
                "    hop_level SMALLINT NOT NULL\n"
                ");\n"
                '"""\n',
                encoding="utf-8",
            )
            doc_path = root / "docs" / "dev" / "handoff_webapp.md"
            doc_path.write_text(
                "```sql\n"
                "CREATE TABLE IF NOT EXISTS wallet_serving (\n"
                "    address VARCHAR(40) NOT NULL,\n"
                "    risk_score DOUBLE PRECISION,\n"
                "    hong_score DOUBLE PRECISION,\n"
                "    hong_tier VARCHAR(8),\n"
                "    extra_undocumented DOUBLE PRECISION\n"
                ");\n"
                "CREATE TABLE IF NOT EXISTS wallet_hop_serving (\n"
                "    wallet_address VARCHAR(40) NOT NULL,\n"
                "    seed_address VARCHAR(40) NOT NULL\n"
                ");\n"
                "```\n",
                encoding="utf-8",
            )
            findings = ci.check_serving_schema_drift(root)
            messages = "\n".join(f.message for f in findings)
            self.assertEqual(len(findings), 4)
            self.assertTrue(all(f.check == "serving-schema" for f in findings))
            self.assertIn("missing from doc DDL: avg_hold_time_prop", messages)
            self.assertIn("missing from export_webapp.py: extra_undocumented", messages)
            self.assertNotIn("hong_score", messages)
            self.assertNotIn("hong_tier", messages)
            self.assertIn("wallet_hop_serving column(s) in export_webapp.py missing from doc DDL: hop_level", messages)
            self.assertIn("wallet_hop_serving column(s) in doc DDL missing from export_webapp.py: seed_address", messages)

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
