"""Shared stdlib-only helpers for user-scoped output naming and DB-ready appending."""
from __future__ import annotations

import csv
import io
import os
import re
import tempfile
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
        exact_pat = re.compile(
            rf"^\d{{4}}-\d{{2}}-\d{{2}}_\d{{2}}-\d{{2}}-\d{{2}}_{re.escape(user)}_{re.escape(name)}\.{re.escape(clean_ext)}$"
        )
        for old in base_dir.glob(f"*_{user}_{name}.{clean_ext}"):
            if old.is_file() and exact_pat.match(old.name):
                old.unlink()
    return base_dir / f"{ts}_{user}_{name}.{clean_ext}"


_OVERWRITE_OUTPUTS: bool = False
_OVERWRITE_KEY_COLUMNS: tuple[str, ...] = ("mode", "stage", "hypothesis", "rule", "metric", "model", "cohort")
_TIMESTAMP_PREFIX_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}$")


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


def _atomic_write_csv(
    path: Path,
    fieldnames: Sequence[str],
    rows: Sequence[Mapping[str, object]],
) -> None:
    """Write CSV via a same-directory temp file and atomic ``os.replace``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _read_existing_csv_rows(path: Path) -> tuple[list[str], list[dict[str, object]], bool]:
    """Read an existing CSV and align legacy ragged metadata rows into one canonical header.

    Handles legacy files where rows with leading ``timestamp,username`` and/or trailing
    ``overwritten`` were appended onto an older narrower header line without rewriting it.
    Returns ``(fieldnames, normalized_rows, needs_rewrite)``.
    """
    with path.open("r", newline="", encoding="utf-8") as handle:
        raw_rows = list(csv.reader(handle))
    if not raw_rows:
        return [], [], False

    raw_header = list(raw_rows[0])
    data_rows = raw_rows[1:]
    k = len(raw_header)
    has_leading_meta = k >= 2 and raw_header[0] == "timestamp" and raw_header[1] == "username"
    has_overwritten = "overwritten" in raw_header

    has_k3_meta = (
        not has_leading_meta
        and not has_overwritten
        and any(len(r) == k + 3 and _TIMESTAMP_PREFIX_RE.match(r[0]) and r[-1] in ("True", "False") for r in data_rows)
    )
    has_k2_meta = (
        not has_leading_meta
        and "timestamp" not in raw_header
        and "username" not in raw_header
        and any(len(r) == k + 2 and _TIMESTAMP_PREFIX_RE.match(r[0]) for r in data_rows)
    )
    has_k1_ovw = (
        not has_overwritten
        and any(len(r) == k + 1 and r[-1] in ("True", "False") for r in data_rows)
    )

    if has_k3_meta:
        target_fields = ["timestamp", "username", *raw_header, "overwritten"]
    elif has_k2_meta:
        target_fields = ["timestamp", "username", *raw_header]
    elif has_k1_ovw:
        target_fields = [*raw_header, "overwritten"]
    else:
        target_fields = list(raw_header)

    needs_rewrite = target_fields != raw_header or any(len(r) != len(target_fields) for r in data_rows)
    normalized: list[dict[str, object]] = []
    for row in data_rows:
        if has_k3_meta:
            if len(row) >= k + 3 and _TIMESTAMP_PREFIX_RE.match(row[0]):
                rec = dict(zip(target_fields, row[: k + 3]))
            elif len(row) == k + 2 and _TIMESTAMP_PREFIX_RE.match(row[0]):
                rec = {**dict(zip(target_fields[:-1], row[: k + 2])), "overwritten": False}
            else:
                padded = [*row[:k], *([""] * max(0, k - len(row)))]
                rec = {"timestamp": "", "username": "", **dict(zip(raw_header, padded)), "overwritten": False}
        elif has_k2_meta:
            if len(row) >= k + 2 and _TIMESTAMP_PREFIX_RE.match(row[0]):
                rec = dict(zip(target_fields, row[: k + 2]))
            else:
                padded = [*row[:k], *([""] * max(0, k - len(row)))]
                rec = {"timestamp": "", "username": "", **dict(zip(raw_header, padded))}
        elif has_k1_ovw:
            if len(row) >= k + 1 and row[k] in ("True", "False"):
                rec = dict(zip(target_fields, row[: k + 1]))
            else:
                padded = [*row[:k], *([""] * max(0, k - len(row)))]
                rec = {**dict(zip(raw_header, padded)), "overwritten": False}
        else:
            padded = [*row[:k], *([""] * max(0, k - len(row)))]
            rec = dict(zip(target_fields, padded))
        normalized.append(rec)

    return target_fields, normalized, needs_rewrite


def normalize_csv_file(path: Path) -> bool:
    """Normalize an existing CSV in place if it contains ragged legacy rows; return True if modified."""
    if not path.exists() or path.stat().st_size == 0:
        return False
    fieldnames, rows, needs_rewrite = _read_existing_csv_rows(path)
    if not needs_rewrite or not fieldnames:
        return False
    _atomic_write_csv(path, fieldnames, rows)
    return True


def _read_existing_dataframe(path: Path) -> tuple[object, bool]:
    """Read an existing CSV into a DataFrame, aligning any legacy ragged rows first."""
    import pandas as pd

    fieldnames, rows, needs_rewrite = _read_existing_csv_rows(path)
    if not needs_rewrite:
        return pd.read_csv(path), False
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    buf.seek(0)
    return pd.read_csv(buf), True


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
    fieldnames = list(dict.fromkeys(k for r in enriched_rows for k in r.keys()))

    path.parent.mkdir(parents=True, exist_ok=True)
    file_has_content = path.exists() and path.stat().st_size > 0
    if should_overwrite and file_has_content:
        existing_fields, existing_rows, _ = _read_existing_csv_rows(path)
        key_cols = [c for c in _OVERWRITE_KEY_COLUMNS if c in existing_fields and c in fieldnames]
        incoming_keys = {tuple(str(r.get(c, "")) for c in key_cols) for r in enriched_rows} if key_cols else set()
        for prev in existing_rows:
            if "overwritten" not in prev:
                prev["overwritten"] = False
            if not key_cols or tuple(str(prev.get(c, "")) for c in key_cols) in incoming_keys:
                prev["overwritten"] = True
        merged_fields = list(dict.fromkeys([*existing_fields, *fieldnames]))
        _atomic_write_csv(path, merged_fields, [*existing_rows, *enriched_rows])
        return path

    if file_has_content:
        existing_fields, existing_rows, needs_rewrite = _read_existing_csv_rows(path)
        if needs_rewrite or any(col not in existing_fields for col in fieldnames):
            merged_fields = list(dict.fromkeys([*existing_fields, *fieldnames]))
            _atomic_write_csv(path, merged_fields, [*existing_rows, *enriched_rows])
            return path
        with path.open("a", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=existing_fields, extrasaction="ignore")
            writer.writerows(enriched_rows)
        return path

    _atomic_write_csv(path, fieldnames, enriched_rows)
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
    file_has_content = path.exists() and path.stat().st_size > 0
    if out_df.empty:
        if not file_has_content:
            out_df.to_csv(path, index=False)
        return path

    if should_overwrite and file_has_content:
        existing_df, _ = _read_existing_dataframe(path)
        if "overwritten" not in existing_df.columns:
            existing_df["overwritten"] = False
        if not existing_df.empty:
            key_cols = [c for c in _OVERWRITE_KEY_COLUMNS if c in existing_df.columns and c in out_df.columns]
            if key_cols:
                incoming_keys = set(out_df[key_cols].fillna("").astype(str).itertuples(index=False, name=None))
                mask = pd.Series(
                    [tuple(r) in incoming_keys for r in existing_df[key_cols].fillna("").astype(str).itertuples(index=False, name=None)],
                    index=existing_df.index,
                    dtype=bool,
                )
                existing_df.loc[mask, "overwritten"] = True
            else:
                existing_df["overwritten"] = True
        combined = pd.concat([existing_df, out_df], ignore_index=True)
        fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", newline="", encoding="utf-8") as handle:
                combined.to_csv(handle, index=False)
            os.replace(tmp_path, path)
        except BaseException:
            tmp_path.unlink(missing_ok=True)
            raise
        return path

    if file_has_content:
        existing_df, needs_rewrite = _read_existing_dataframe(path)
        if needs_rewrite or list(existing_df.columns) != list(out_df.columns):
            combined = pd.concat([existing_df, out_df], ignore_index=True)
            fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
            tmp_path = Path(tmp_name)
            try:
                with os.fdopen(fd, "w", newline="", encoding="utf-8") as handle:
                    combined.to_csv(handle, index=False)
                os.replace(tmp_path, path)
            except BaseException:
                tmp_path.unlink(missing_ok=True)
                raise
            return path
        out_df.to_csv(path, mode="a", header=False, index=False)
        return path

    out_df.to_csv(path, mode="w", header=True, index=False)
    return path
