"""Shared stdlib-only helpers for user-scoped output naming and DB-ready appending."""
from __future__ import annotations

import csv
import tomllib
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path

from src.scripts.config import USER_CONFIG_PATH
from src.scripts.init_env import detect_default_username, sanitize_username


def get_username() -> str:
    """Return the configured local username, falling back to git/OS user."""
    if USER_CONFIG_PATH.exists():
        try:
            data = tomllib.loads(USER_CONFIG_PATH.read_text(encoding="utf-8"))
            raw = data.get("username")
            if isinstance(raw, str) and raw.strip():
                return sanitize_username(raw)
        except (OSError, tomllib.TOMLDecodeError):
            pass
    return detect_default_username()


def get_timestamp_str() -> str:
    """Return a sortable local timestamp string (YYYY-MM-DD_HH-MM-SS)."""
    return datetime.now().strftime("%Y-%m-%d_%H-%M-%S")


def get_tabular_output_path(
    base_dir: Path,
    name: str,
    ext: str = "csv",
    username: str | None = None,
) -> Path:
    """Return per-user appendable tabular output path: <base_dir>/<username>_<name>.<ext>."""
    user = sanitize_username(username) if username else get_username()
    clean_ext = ext.lstrip(".")
    return base_dir / f"{user}_{name}.{clean_ext}"


def get_artifact_output_path(
    base_dir: Path,
    name: str,
    ext: str,
    username: str | None = None,
    timestamp: str | None = None,
) -> Path:
    """Return timestamped non-appendable artifact path: <base_dir>/<ts>_<username>_<name>.<ext>."""
    user = sanitize_username(username) if username else get_username()
    ts = timestamp or get_timestamp_str()
    clean_ext = ext.lstrip(".")
    return base_dir / f"{ts}_{user}_{name}.{clean_ext}"


def with_user_metadata(
    record: Mapping[str, object],
    username: str | None = None,
    timestamp: str | None = None,
) -> dict[str, object]:
    """Return a copy of record with `timestamp` and `username` fields for DB-ready outputs."""
    user = sanitize_username(username) if username else get_username()
    ts = timestamp or get_timestamp_str()
    enriched: dict[str, object] = {"timestamp": ts, "username": user}
    for key, value in record.items():
        if key not in ("timestamp", "username"):
            enriched[key] = value
    return enriched


def append_csv_rows(
    path: Path,
    rows: Sequence[Mapping[str, object]],
    username: str | None = None,
    timestamp: str | None = None,
) -> Path:
    """Append rows to a CSV file, injecting `timestamp` and `username` columns."""
    if not rows:
        return path

    user = sanitize_username(username) if username else get_username()
    ts = timestamp or get_timestamp_str()
    enriched_rows = [with_user_metadata(row, username=user, timestamp=ts) for row in rows]
    fieldnames = list(enriched_rows[0].keys())

    path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not path.exists() or path.stat().st_size == 0

    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        if write_header:
            writer.writeheader()
        writer.writerows(enriched_rows)

    return path


def append_dataframe_csv(
    path: Path,
    df: object,
    username: str | None = None,
    timestamp: str | None = None,
) -> Path:
    """Append a pandas DataFrame to a CSV file, injecting `timestamp` and `username` columns."""
    user = sanitize_username(username) if username else get_username()
    ts = timestamp or get_timestamp_str()

    out_df = df.copy()  # type: ignore[attr-defined]
    if "username" not in out_df.columns:
        out_df.insert(0, "username", user)
    if "timestamp" not in out_df.columns:
        out_df.insert(0, "timestamp", ts)

    path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not path.exists() or path.stat().st_size == 0
    out_df.to_csv(path, mode="a", header=write_header, index=False)
    return path
