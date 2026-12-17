"""H3 windowed loader: fan-out/fan-in degree and amount CV inside a 1.5 h window.

S3 (spraying/funneling): a wallet passes when **one** 1.5 h window has

- fan-out: ``out-degree > 7`` **and** amount ``CV < 0.05``, or
- fan-in: ``in-degree >= 7`` **and** amount ``CV < 0.05``.

The snapshot only carries *lifetime* degrees/CV, so the windowed response is
computed here from ``clean_transactions`` (USDT, ``is_valid_for_features``) for
the sampled wallets only. Degree and CV are evaluated **in the same window**;
the EDA figure 07 took ``max(degree)`` and ``min(CV)`` independently, which can
combine two different windows and is not the rule.

The window scan is a per-wallet two-pointer over events sorted by timestamp:
for each anchor event ``t`` the window is ``[t, t + window_sec)``; a sliding
multiset tracks distinct counterparties, count, sum, and sum of squares so each
window is O(1) to evaluate.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from typing import Any

import duckdb
import numpy as np
import pandas as pd

from src.scripts.config import (
    H3_AMOUNT_CV,
    H3_FANIN_DEGREE,
    H3_FANOUT_DEGREE,
    H3_WINDOW_SEC,
)
from src.scripts.eda._shared.snapshot_io import TransformedSnapshot, open_snapshot_duckdb
from src.scripts.hypothesis_testing.shared.sampling import SampleRequest

ARMS_3: tuple[str, ...] = ("illicit", "suspicious", "licit")


def h3_eligibility_sql(
    fanout_degree: int = H3_FANOUT_DEGREE,
    fanin_degree: int = H3_FANIN_DEGREE,
) -> str:
    """Candidate filter: a wallet must have enough lifetime events to pass either arm."""
    return f"(out_degree_usdt >= {fanout_degree + 1} OR in_degree_usdt >= {fanin_degree})"


H3_REQUEST = SampleRequest(
    columns=(
        "out_degree_usdt",
        "in_degree_usdt",
        "total_tx_count",
        "usdt_tx_count",
        "amount_cv_usdt",
        "primary_seed_address",
    ),
    where_sql=h3_eligibility_sql(),
    cohorts=ARMS_3,
)


def _sample_cv(count: int, total: float, total_sq: float) -> float:
    """Sample CV (``sd/mean``) from running count/sum/sum-of-squares."""
    if count < 2:
        return float("nan")
    mean = total / count
    if not np.isfinite(mean) or mean <= 0.0:
        return float("nan")
    var = (total_sq - total * total / count) / (count - 1)
    if var < 0.0:
        var = 0.0
    return float(np.sqrt(var) / mean)


def window_pass(
    ts: Sequence[float],
    counterparty: Sequence[str],
    amount: Sequence[float],
    *,
    degree_threshold: int,
    window_sec: float = H3_WINDOW_SEC,
    cv_threshold: float = H3_AMOUNT_CV,
) -> dict[str, Any]:
    """Scan forward 1.5 h windows and return max degree, CV at that degree, and pass.

    ``degree_threshold`` is the *inclusive* minimum distinct-counterparty count
    in one window (``8`` for fan-out ``>7``, ``7`` for fan-in ``>=7``).
    """
    t = np.asarray(ts, dtype=float)
    cp = np.asarray(counterparty, dtype=object)
    amt = np.asarray(amount, dtype=float)
    order = np.argsort(t, kind="mergesort")
    t, cp, amt = t[order], cp[order], amt[order]
    k = int(t.size)
    if k == 0:
        return {
            "max_degree": 0,
            "min_cv_at_max_degree": float("nan"),
            "pass": False,
            "n_windows": 0,
            "n_events": 0,
        }

    counts: Counter = Counter()
    right = 0
    count = 0
    total = 0.0
    total_sq = 0.0
    max_degree = 0
    min_cv_at_max = float("nan")
    passed = False
    n_windows = 0

    for left in range(k):
        while right < k and t[right] < t[left] + window_sec:
            c = cp[right]
            a = float(amt[right])
            counts[c] += 1
            count += 1
            total += a
            total_sq += a * a
            right += 1

        if count > 0:
            degree = len(counts)
            cv = _sample_cv(count, total, total_sq)
            n_windows += 1
            if degree > max_degree:
                max_degree = degree
                min_cv_at_max = cv
            elif degree == max_degree and np.isfinite(cv):
                if not np.isfinite(min_cv_at_max) or cv < min_cv_at_max:
                    min_cv_at_max = cv
            if degree >= degree_threshold and np.isfinite(cv) and cv < cv_threshold:
                passed = True

        c = cp[left]
        a = float(amt[left])
        counts[c] -= 1
        if counts[c] == 0:
            del counts[c]
        count -= 1
        total -= a
        total_sq -= a * a

    return {
        "max_degree": int(max_degree),
        "min_cv_at_max_degree": float(min_cv_at_max),
        "pass": bool(passed),
        "n_windows": int(n_windows),
        "n_events": int(k),
    }


def _events_frame(
    conn: duckdb.DuckDBPyConnection,
    wallets: pd.DataFrame,
) -> pd.DataFrame:
    """USDT valid events touching the sampled wallets, split by direction."""
    conn.register("_h3_wallets", wallets[["wallet_address"]].drop_duplicates())
    return conn.execute(
        """
        SELECT
            c.from_address AS wallet_address,
            'out' AS direction,
            c.to_address AS counterparty,
            c.amount AS amount,
            epoch(c.block_timestamp) AS ts
        FROM clean_transactions c
        JOIN _h3_wallets w ON c.from_address = w.wallet_address
        WHERE c.is_valid_for_features
          AND c.token_symbol = 'USDT'
        UNION ALL
        SELECT
            c.to_address AS wallet_address,
            'in' AS direction,
            c.from_address AS counterparty,
            c.amount AS amount,
            epoch(c.block_timestamp) AS ts
        FROM clean_transactions c
        JOIN _h3_wallets w ON c.to_address = w.wallet_address
        WHERE c.is_valid_for_features
          AND c.token_symbol = 'USDT'
        """
    ).fetchdf()


def _direction_stats(
    events: pd.DataFrame,
    direction: str,
    *,
    degree_threshold: int,
    window_sec: float,
    cv_threshold: float,
) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    sub = events[events["direction"] == direction]
    for wallet, group in sub.groupby("wallet_address", sort=False):
        stats = window_pass(
            group["ts"].to_numpy(dtype=float),
            group["counterparty"].to_numpy(dtype=object),
            group["amount"].to_numpy(dtype=float),
            degree_threshold=degree_threshold,
            window_sec=window_sec,
            cv_threshold=cv_threshold,
        )
        rows.append(
            {
                "wallet_address": wallet,
                f"{direction}_max_degree": stats["max_degree"],
                f"{direction}_min_cv_at_max_degree": stats["min_cv_at_max_degree"],
                f"{direction}_pass": int(stats["pass"]),
                f"{direction}_windows": stats["n_windows"],
                f"{direction}_events": stats["n_events"],
            }
        )
    return pd.DataFrame(rows)


def load_h3_window_frame(
    snapshot: TransformedSnapshot,
    *,
    sampler=None,
    wallets: pd.DataFrame | None = None,
    window_sec: float = H3_WINDOW_SEC,
    fanout_degree: int = H3_FANOUT_DEGREE,
    fanin_degree: int = H3_FANIN_DEGREE,
    cv_threshold: float = H3_AMOUNT_CV,
    verbose: bool = True,
) -> pd.DataFrame:
    """Draw (or accept) wallets, compute same-window H3 flags from transactions.

    ``wallets`` bypasses ``sampler`` for tests/fixtures. The returned frame has
    one row per candidate wallet with ``s3_pass_out``, ``s3_pass_in``,
    ``s3_pass``, and descriptive degree/CV columns.
    """
    if wallets is None:
        if sampler is None:
            raise ValueError("Provide a sampler or an explicit wallets frame.")
        wallets = sampler.draw(snapshot, H3_REQUEST).wallets
    base = wallets.copy()
    if "wallet_address" not in base or "wallet_class" not in base:
        raise ValueError("wallets must contain wallet_address and wallet_class.")

    conn = open_snapshot_duckdb(snapshot)
    try:
        events = _events_frame(conn, base)
    finally:
        conn.close()

    if verbose:
        print(f"[ht.h3] window events={len(events):,} for wallets={len(base):,}")

    out_dir = _direction_stats(
        events,
        "out",
        degree_threshold=fanout_degree + 1,
        window_sec=window_sec,
        cv_threshold=cv_threshold,
    )
    in_dir = _direction_stats(
        events,
        "in",
        degree_threshold=fanin_degree,
        window_sec=window_sec,
        cv_threshold=cv_threshold,
    )
    frame = base.merge(out_dir, on="wallet_address", how="left")
    frame = frame.merge(in_dir, on="wallet_address", how="left")
    for col in (
        "out_max_degree",
        "in_max_degree",
        "out_windows",
        "in_windows",
        "out_events",
        "in_events",
    ):
        frame[col] = pd.to_numeric(frame[col], errors="coerce").fillna(0).astype(int)
    for col in ("out_min_cv_at_max_degree", "in_min_cv_at_max_degree"):
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    for col in ("out_pass", "in_pass"):
        frame[col] = pd.to_numeric(frame[col], errors="coerce").fillna(0).astype(int)
    frame["s3_pass_out"] = frame["out_pass"].astype(int)
    frame["s3_pass_in"] = frame["in_pass"].astype(int)
    frame["s3_pass"] = ((frame["s3_pass_out"] == 1) | (frame["s3_pass_in"] == 1)).astype(int)
    frame["elig_h3_window"] = 1
    return frame
