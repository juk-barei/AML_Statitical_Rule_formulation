"""Pure 2D stratification rules: Activity Band × Token-Mix (``has_usdt``).

Single source of truth for both Python classification and DuckDB SQL expressions
so the two representations can never drift (Change Acid Test, doc 04).
"""
from __future__ import annotations

import re

_SAFE_COL_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

# Complete partition of non-negative total_tx_count (including tx_0_1 so the
# rare illicit cohort stays a 100% census without silently dropping 0/1-tx rows).
ACTIVITY_BANDS: tuple[tuple[str, int, int | None], ...] = (
    ("tx_0_1", 0, 1),
    ("tx_2_4", 2, 4),
    ("tx_5_19", 5, 19),
    ("tx_20_99", 20, 99),
    ("tx_100_plus", 100, None),
)


def _check_col(col: str) -> str:
    if not _SAFE_COL_RE.match(col):
        raise ValueError(f"Unsafe SQL identifier: {col!r}")
    return col


def classify_activity_band(total_tx_count: int) -> str:
    """Classify non-negative ``total_tx_count`` into its canonical activity band."""
    n = int(total_tx_count)
    if n < 0:
        raise ValueError(f"total_tx_count must be >= 0, got {total_tx_count}")
    for label, low, high in ACTIVITY_BANDS:
        if high is None:
            if n >= low:
                return label
        elif low <= n <= high:
            return label
    raise AssertionError(f"Unreachable activity band for total_tx_count={n}")


def classify_has_usdt(usdt_tx_count: int) -> bool:
    """Return ``True`` when the wallet has at least one clean USDT transfer."""
    n = int(usdt_tx_count)
    if n < 0:
        raise ValueError(f"usdt_tx_count must be >= 0, got {usdt_tx_count}")
    return n > 0


def format_stratum_key(activity_band: str, has_usdt: bool) -> str:
    """Format the canonical 2D composite key ``<activity_band>__usdt_<true|false>``."""
    valid_bands = {label for label, _, _ in ACTIVITY_BANDS}
    if activity_band not in valid_bands:
        raise ValueError(f"Unknown activity_band {activity_band!r}; expected one of {sorted(valid_bands)}")
    suffix = "true" if bool(has_usdt) else "false"
    return f"{activity_band}__usdt_{suffix}"


def parse_stratum_key(stratum_key: str) -> tuple[str, bool]:
    """Invert ``format_stratum_key`` into ``(activity_band, has_usdt)``."""
    for suffix, flag in (("__usdt_true", True), ("__usdt_false", False)):
        if stratum_key.endswith(suffix):
            band = stratum_key[: -len(suffix)]
            valid_bands = {label for label, _, _ in ACTIVITY_BANDS}
            if band in valid_bands:
                return band, flag
    raise ValueError(f"Malformed stratum_key: {stratum_key!r}")


def all_stratum_keys() -> tuple[str, ...]:
    """Return all ``len(ACTIVITY_BANDS) * 2`` composite keys in canonical order."""
    return tuple(
        format_stratum_key(band, has_usdt)
        for band, _, _ in ACTIVITY_BANDS
        for has_usdt in (False, True)
    )


def sql_activity_band_case(tx_col: str = "total_tx_count") -> str:
    """Render the DuckDB ``CASE`` expression directly from ``ACTIVITY_BANDS``."""
    col = f"COALESCE({_check_col(tx_col)}, 0)"
    clauses: list[str] = []
    else_label: str | None = None
    for label, low, high in ACTIVITY_BANDS:
        if high is None:
            else_label = label
        elif low == 0:
            clauses.append(f"WHEN {col} <= {high} THEN '{label}'")
        else:
            clauses.append(f"WHEN {col} BETWEEN {low} AND {high} THEN '{label}'")
    if else_label is None:
        raise AssertionError("ACTIVITY_BANDS must end with an open-ended upper band.")
    return "CASE " + " ".join(clauses) + f" ELSE '{else_label}' END"


def sql_has_usdt_expr(usdt_col: str = "usdt_tx_count") -> str:
    """Render the DuckDB boolean expression for ``has_usdt``."""
    col = _check_col(usdt_col)
    return f"(COALESCE({col}, 0) > 0)"


def sql_stratum_key_expr(
    tx_col: str = "total_tx_count",
    usdt_col: str = "usdt_tx_count",
) -> str:
    """Render the DuckDB composite ``stratum_key`` expression."""
    band_sql = sql_activity_band_case(tx_col)
    usdt_sql = sql_has_usdt_expr(usdt_col)
    return (
        f"(({band_sql}) || '__usdt_' || "
        f"CASE WHEN {usdt_sql} THEN 'true' ELSE 'false' END)"
    )
