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
    overwrite: bool | None = None,
) -> Path:
    """Return timestamped non-appendable artifact path: <base_dir>/<ts>_<username>_<name>.<ext>."""
    user = sanitize_username(username) if username else get_username()
    ts = timestamp or get_timestamp_str()
    clean_ext = ext.lstrip(".")
    should_overwrite = get_overwrite_outputs() if overwrite is None else overwrite
    if should_overwrite and base_dir.exists():
        for old in base_dir.glob(f"*_{user}_{name}.{clean_ext}"):
            if old.is_file():
                old.unlink()
    return base_dir / f"{ts}_{user}_{name}.{clean_ext}"


_OVERWRITE_OUTPUTS: bool = False
_OVERWRITE_KEY_COLUMNS: tuple[str, ...] = ("mode", "stage", "hypothesis", "rule", "metric", "model", "cohort")


def set_overwrite_outputs(enabled: bool) -> None:
    """Set global default for whether output helpers overwrite prior user artifacts/rows."""
    global _OVERWRITE_OUTPUTS
    _OVERWRITE_OUTPUTS = bool(enabled)


def get_overwrite_outputs() -> bool:
    """Return global default for whether output helpers overwrite prior user artifacts/rows."""
    return _OVERWRITE_OUTPUTS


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
    overwrite: bool | None = None,
) -> Path:
    """Append rows to a CSV file, injecting `timestamp`, `username`, and `overwritten` columns."""
    if not rows:
        return path

    user = sanitize_username(username) if username else get_username()
    ts = timestamp or get_timestamp_str()
    should_overwrite = get_overwrite_outputs() if overwrite is None else overwrite
    enriched_rows = [
        {**with_user_metadata(row, username=user, timestamp=ts), "overwritten": False}
        for row in rows
    ]
    fieldnames = list(enriched_rows[0].keys())

    path.parent.mkdir(parents=True, exist_ok=True)
    if should_overwrite and path.exists() and path.stat().st_size > 0:
        with path.open("r", newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            existing_fields = list(reader.fieldnames or [])
            existing_rows = list(reader)
        key_cols = [c for c in _OVERWRITE_KEY_COLUMNS if c in existing_fields and c in fieldnames]
        incoming_keys = {tuple(str(r.get(c, "")) for c in key_cols) for r in enriched_rows} if key_cols else set()
        for prev in existing_rows:
            if "overwritten" not in prev:
                prev["overwritten"] = False
            if not key_cols or tuple(str(prev.get(c, "")) for c in key_cols) in incoming_keys:
                prev["overwritten"] = True
        merged_fields = list(dict.fromkeys([*existing_fields, *fieldnames]))
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=merged_fields)
            writer.writeheader()
            writer.writerows(existing_rows)
            writer.writerows(enriched_rows)
        return path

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
    overwrite: bool | None = None,
) -> Path:
    """Append a pandas DataFrame to a CSV file, injecting `timestamp`, `username`, and `overwritten` columns."""
    import pandas as pd

    user = sanitize_username(username) if username else get_username()
    ts = timestamp or get_timestamp_str()
    should_overwrite = get_overwrite_outputs() if overwrite is None else overwrite

    out_df = df.copy()  # type: ignore[attr-defined]
    if "username" not in out_df.columns:
        out_df.insert(0, "username", user)
    if "timestamp" not in out_df.columns:
        out_df.insert(0, "timestamp", ts)
    if "overwritten" not in out_df.columns:
        out_df["overwritten"] = False

    path.parent.mkdir(parents=True, exist_ok=True)
    if should_overwrite and path.exists() and path.stat().st_size > 0:
        existing_df = pd.read_csv(path)
        if "overwritten" not in existing_df.columns:
            existing_df["overwritten"] = False
        key_cols = [c for c in _OVERWRITE_KEY_COLUMNS if c in existing_df.columns and c in out_df.columns]
        if key_cols:
            incoming_keys = set(out_df[key_cols].astype(str).itertuples(index=False, name=None))
            mask = existing_df[key_cols].astype(str).apply(lambda r: tuple(r) in incoming_keys, axis=1)
            existing_df.loc[mask, "overwritten"] = True
        else:
            existing_df["overwritten"] = True
        pd.concat([existing_df, out_df], ignore_index=True).to_csv(path, index=False)
        return path

    write_header = not path.exists() or path.stat().st_size == 0
    out_df.to_csv(path, mode="a", header=write_header, index=False)
    return path
