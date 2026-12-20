"""Deterministic invariant checker for repo docs and ETL snapshot manifests.

Checks three contract invariants from AGENTS.md:
1. Doc headers: authored Markdown docs carry Last updated + Edit count below H1.
2. Doc paths: concrete backticked repo paths in AGENTS.md, README.md, and
   docs/dev/*.md resolve on disk.
3. Snapshot manifests: every phase<N>_<stage>_<schema>_<UTC> directory under
   outputs/etl/load/ has a valid manifest.json containing the required fields.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

DOC_HEADER_RE = re.compile(
    r"<!--\s*(?:Created:\s*\d{4}-\d{2}-\d{2}\s*\|\s*)?"
    r"Last updated:\s*\d{4}-\d{2}-\d{2}\s*\|\s*Edit count:\s*\d+\s*-->"
)
BACKTICK_RE = re.compile(r"`([^`\n]+)`")
SNAPSHOT_DIR_RE = re.compile(r"^phase\d+_(?:raw|transformed)_[a-zA-Z0-9_]+_\d{8}T\d{6}Z$")
SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
HASH_CHUNK_BYTES = 1024 * 1024
REQUIRED_MANIFEST_FIELDS: tuple[str, ...] = (
    "snapshot",
    "directory",
    "phase",
    "stage",
    "schema",
)

# Only version-controlled roots that exist in a clean CI checkout.
# Runtime/gitignored directories (`outputs/`, `tasks/`) are intentionally omitted here;
# snapshot manifests under outputs/etl/load/ are checked by check_snapshot_manifests().
PATH_ROOT_PREFIXES: tuple[str, ...] = (
    "src/",
    "docs/",
    "AGENTS.md",
    "README.md",
    "pyproject.toml",
)
SKIP_TOKENS: tuple[str, ...] = ("*", "<", ">", "{", "}", "..", "://", " ", "$", "|")
SKIP_EXACT: frozenset[str] = frozenset({
    "src/.env",
    ".user_config.toml",
})


@dataclass(frozen=True)
class Finding:
    check: str
    location: str
    message: str

    def format(self) -> str:
        return f"{self.location}: [{self.check}] {self.message}"


def _default_doc_files(repo_root: Path) -> list[Path]:
    docs: list[Path] = []
    for name in ("AGENTS.md", "README.md"):
        candidate = repo_root / name
        if candidate.is_file():
            docs.append(candidate)
    dev_dir = repo_root / "docs" / "dev"
    if dev_dir.is_dir():
        docs.extend(sorted(dev_dir.glob("*.md")))
    return docs


def _rel(repo_root: Path, path: Path) -> str:
    try:
        return path.relative_to(repo_root).as_posix()
    except ValueError:
        return path.as_posix()


def check_doc_headers(repo_root: Path, doc_files: Iterable[Path] | None = None) -> list[Finding]:
    """Verify each doc carries the Last updated + Edit count header near line 1."""
    findings: list[Finding] = []
    files = list(doc_files) if doc_files is not None else _default_doc_files(repo_root)
    for doc_path in files:
        lines = doc_path.read_text(encoding="utf-8").splitlines()
        head = "\n".join(lines[:4])
        if not DOC_HEADER_RE.search(head):
            findings.append(
                Finding(
                    check="doc-header",
                    location=f"{_rel(repo_root, doc_path)}:1",
                    message="missing '<!-- Last updated: YYYY-MM-DD | Edit count: N -->' header near H1",
                )
            )
    return findings


def _is_checkable_repo_path(token: str) -> bool:
    cleaned = token.strip().rstrip("/")
    if not cleaned or cleaned in SKIP_EXACT:
        return False
    if any(ch in cleaned for ch in SKIP_TOKENS):
        return False
    if cleaned.startswith(("/", "-")):
        return False
    return cleaned.startswith(PATH_ROOT_PREFIXES)


def check_doc_paths(repo_root: Path, doc_files: Iterable[Path] | None = None) -> list[Finding]:
    """Verify concrete backticked repo paths in docs exist on disk."""
    findings: list[Finding] = []
    files = list(doc_files) if doc_files is not None else _default_doc_files(repo_root)
    for doc_path in files:
        rel_doc = _rel(repo_root, doc_path)
        for line_no, line in enumerate(doc_path.read_text(encoding="utf-8").splitlines(), start=1):
            for match in BACKTICK_RE.finditer(line):
                token = match.group(1)
                if not _is_checkable_repo_path(token):
                    continue
                target = repo_root / token.strip()
                if not target.exists():
                    findings.append(
                        Finding(
                            check="doc-path",
                            location=f"{rel_doc}:{line_no}",
                            message=f"referenced path does not exist: {token}",
                        )
                    )
    return findings


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(HASH_CHUNK_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _check_snapshot_tables(
    entry: Path,
    rel_manifest: str,
    tables: object,
    *,
    verify_sha256: bool,
) -> list[Finding]:
    """Verify table artifacts referenced by manifest.json and reject orphan Parquet files."""
    findings: list[Finding] = []
    if not isinstance(tables, dict):
        findings.append(
            Finding(
                check="manifest",
                location=rel_manifest,
                message="manifest field 'tables' must be a JSON object",
            )
        )
        return findings

    referenced_files: set[str] = set()
    for table_name, meta in sorted(tables.items()):
        if not isinstance(meta, dict):
            findings.append(
                Finding(
                    check="manifest",
                    location=rel_manifest,
                    message=f"table entry '{table_name}' must be a JSON object",
                )
            )
            continue
        file_name = meta.get("file")
        if not isinstance(file_name, str) or not file_name:
            findings.append(
                Finding(
                    check="manifest",
                    location=rel_manifest,
                    message=f"table '{table_name}' missing 'file' name",
                )
            )
            continue
        referenced_files.add(file_name)
        artifact = entry / file_name
        if not artifact.is_file():
            findings.append(
                Finding(
                    check="manifest",
                    location=rel_manifest,
                    message=f"table '{table_name}' references missing file: {file_name}",
                )
            )
            continue

        expected_bytes = meta.get("bytes")
        if isinstance(expected_bytes, int) and not isinstance(expected_bytes, bool):
            actual_bytes = artifact.stat().st_size
            if actual_bytes != expected_bytes:
                findings.append(
                    Finding(
                        check="manifest",
                        location=rel_manifest,
                        message=(
                            f"table '{table_name}' byte mismatch for {file_name}: "
                            f"expected {expected_bytes}, got {actual_bytes}"
                        ),
                    )
                )

        expected_sha = meta.get("sha256")
        if expected_sha is not None:
            if not isinstance(expected_sha, str) or not SHA256_RE.match(expected_sha):
                findings.append(
                    Finding(
                        check="manifest",
                        location=rel_manifest,
                        message=f"table '{table_name}' has invalid sha256 value: {expected_sha!r}",
                    )
                )
            elif verify_sha256:
                actual_sha = _sha256_file(artifact)
                if actual_sha != expected_sha.lower():
                    findings.append(
                        Finding(
                            check="manifest",
                            location=rel_manifest,
                            message=(
                                f"table '{table_name}' sha256 mismatch for {file_name}: "
                                f"expected {expected_sha.lower()}, got {actual_sha}"
                            ),
                        )
                    )

    for parquet in sorted(entry.glob("*.parquet")):
        if parquet.name not in referenced_files:
            findings.append(
                Finding(
                    check="manifest",
                    location=rel_manifest,
                    message=f"orphaned parquet file not listed in manifest: {parquet.name}",
                )
            )
    return findings


def check_snapshot_manifests(
    repo_root: Path,
    *,
    verify_sha256: bool = False,
) -> list[Finding]:
    """Verify phase<N>_<stage>_<schema>_<UTC> snapshots under outputs/etl/load/."""
    findings: list[Finding] = []
    load_dir = repo_root / "outputs" / "etl" / "load"
    if not load_dir.is_dir():
        return findings

    for entry in sorted(load_dir.iterdir()):
        if not entry.is_dir() or not SNAPSHOT_DIR_RE.match(entry.name):
            continue
        manifest_path = entry / "manifest.json"
        rel_manifest = _rel(repo_root, manifest_path)
        if not manifest_path.is_file():
            findings.append(
                Finding(
                    check="manifest",
                    location=_rel(repo_root, entry),
                    message="missing manifest.json",
                )
            )
            continue
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            findings.append(
                Finding(
                    check="manifest",
                    location=rel_manifest,
                    message=f"invalid JSON: {exc.msg}",
                )
            )
            continue
        if not isinstance(payload, dict):
            findings.append(
                Finding(
                    check="manifest",
                    location=rel_manifest,
                    message="manifest.json root must be a JSON object",
                )
            )
            continue
        missing = [
            field for field in REQUIRED_MANIFEST_FIELDS
            if field not in payload or payload[field] in (None, "")
        ]
        if missing:
            findings.append(
                Finding(
                    check="manifest",
                    location=rel_manifest,
                    message=f"missing required field(s): {', '.join(missing)}",
                )
            )
        if "tables" in payload:
            findings.extend(
                _check_snapshot_tables(
                    entry,
                    rel_manifest,
                    payload["tables"],
                    verify_sha256=verify_sha256,
                )
            )
    return findings


def run_all_checks(
    repo_root: Path,
    *,
    skip_headers: bool = False,
    skip_paths: bool = False,
    skip_manifests: bool = False,
    verify_sha256: bool = False,
) -> list[Finding]:
    """Run all enabled invariant checks and return collected findings."""
    findings: list[Finding] = []
    if not skip_headers:
        findings.extend(check_doc_headers(repo_root))
    if not skip_paths:
        findings.extend(check_doc_paths(repo_root))
    if not skip_manifests:
        findings.extend(check_snapshot_manifests(repo_root, verify_sha256=verify_sha256))
    return findings


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate doc headers, backticked repo paths, and ETL snapshot manifests."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parents[2],
        help="Path to the repository root (default: auto-detected two levels above this script).",
    )
    parser.add_argument(
        "--skip-headers",
        action="store_true",
        help="Skip Markdown header checks (Last updated / Edit count).",
    )
    parser.add_argument(
        "--skip-paths",
        action="store_true",
        help="Skip backticked repo-path existence checks in docs.",
    )
    parser.add_argument(
        "--skip-manifests",
        action="store_true",
        help="Skip manifest.json checks under outputs/etl/load/.",
    )
    parser.add_argument(
        "--verify-sha256",
        action="store_true",
        help="Stream-hash snapshot parquet files to verify sha256 digests recorded in manifest.json.",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress printing resolved CLI options.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.quiet:
        print(
            "Options: "
            f"repo_root={args.repo_root}, "
            f"skip_headers={args.skip_headers}, "
            f"skip_paths={args.skip_paths}, "
            f"skip_manifests={args.skip_manifests}, "
            f"verify_sha256={args.verify_sha256}"
        )

    findings = run_all_checks(
        args.repo_root,
        skip_headers=args.skip_headers,
        skip_paths=args.skip_paths,
        skip_manifests=args.skip_manifests,
        verify_sha256=args.verify_sha256,
    )
    if findings:
        for finding in findings:
            print(finding.format())
        print(f"FAILED: {len(findings)} invariant violation(s) found.")
        return 1

    print("OK: all checked invariants passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
