"""Pure wallet-level USDT holding-time matching for S1 (rule H1).

Holding time for an outgoing transfer is the amount-weighted age of the
incoming funds that financed it:

    hold(out) = out_ts - matched_in_ts

Two attribution methods are provided:

- ``prop`` (proportional / pro-rata): each outgoing amount is attributed to
  every prior incoming transfer in proportion to its remaining balance.
- ``fifo``: each outgoing amount consumes the oldest prior incoming balance
  first.

The per-wallet feature is the amount-weighted mean of the per-outgoing holds,
with the unweighted median as a companion. The caller must already restrict the
events to one token (USDT), valid positives, and exclude self-transfers.
Events are passed per wallet and re-sorted here with a deterministic
``IN``-before-``OUT`` tie-break, so a same-second IN/OUT pair yields hold 0.

This module is database-free: the DuckDB loader streams one wallet group at a
time, and the tests check exact numerics against a naive reference.
"""
from __future__ import annotations

import math
import statistics
from collections import deque
from collections.abc import Sequence
from dataclasses import asdict, dataclass

from src.scripts.config import S1_HOLD_TIME_METHODS

_EPS = 1e-9

HoldEvent = tuple[float, str, float]


@dataclass(frozen=True)
class HoldTimeResult:
    """One wallet's holding-time statistics under a single attribution method."""

    method: str
    n_in: int
    n_out: int
    in_vol: float
    out_vol: float
    matched_vol: float
    avg_hold_time: float
    median_hold_time: float
    min_hold_time: float
    n_out_matched: int
    n_out_unmatched: int
    n_out_partial: int
    n_zero_hold: int
    excess_out_vol: float
    pct_vol_unspent_at_cutoff: float
    no_out: bool

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _ordered(events: Sequence[HoldEvent]) -> list[HoldEvent]:
    """Return events sorted by timestamp with IN before OUT on exact ties."""
    indexed = list(enumerate(events))
    indexed.sort(key=lambda item: (float(item[1][0]), 0 if item[1][1] == "IN" else 1, item[0]))
    ordered: list[HoldEvent] = []
    for _, (ts, direction, amount) in indexed:
        norm = direction.upper()
        if norm not in ("IN", "OUT"):
            raise ValueError(f"direction must be 'IN' or 'OUT', got {direction!r}")
        amt = float(amount)
        if amt < 0.0:
            raise ValueError(f"transaction amount must be non-negative, got {amt}")
        ordered.append((float(ts), norm, amt))
    return ordered


def _collapse(
    method: str,
    out_amounts: Sequence[float],
    holds: Sequence[float],
    *,
    n_in: int,
    n_out: int,
    in_vol: float,
    out_vol: float,
    matched_vol: float,
    n_out_unmatched: int,
    n_out_partial: int,
    excess_out_vol: float,
) -> HoldTimeResult:
    valid = [(amount, hold) for amount, hold in zip(out_amounts, holds, strict=True) if not math.isnan(hold)]
    n_zero_hold = sum(1 for hold in holds if hold == 0.0)

    if valid:
        weight_total = sum(amount for amount, _ in valid)
        avg = (
            sum(amount * hold for amount, hold in valid) / weight_total
            if weight_total > 0.0
            else math.nan
        )
        median = statistics.median(hold for _, hold in valid)
        minimum = min(hold for _, hold in valid)
    else:
        avg = math.nan
        median = math.nan
        minimum = math.nan

    if in_vol > 0.0:
        unspent = max(0.0, in_vol - matched_vol) / in_vol
        unspent = min(1.0, unspent)
    else:
        unspent = math.nan

    return HoldTimeResult(
        method=method,
        n_in=n_in,
        n_out=n_out,
        in_vol=in_vol,
        out_vol=out_vol,
        matched_vol=matched_vol,
        avg_hold_time=avg,
        median_hold_time=median,
        min_hold_time=minimum,
        n_out_matched=len(valid),
        n_out_unmatched=n_out_unmatched,
        n_out_partial=n_out_partial,
        n_zero_hold=n_zero_hold,
        excess_out_vol=excess_out_vol,
        pct_vol_unspent_at_cutoff=unspent,
        no_out=(n_out == 0),
    )


def _proportional(ordered: Sequence[HoldEvent]) -> HoldTimeResult:
    pool_amount = 0.0
    pool_weighted_ts = 0.0
    n_in = n_out = n_unmatched = n_partial = 0
    in_vol = out_vol = matched_vol = excess_vol = 0.0
    out_amounts: list[float] = []
    holds: list[float] = []

    for ts, direction, amount in ordered:
        if direction == "IN":
            n_in += 1
            in_vol += amount
            pool_amount += amount
            pool_weighted_ts += amount * ts
            continue

        n_out += 1
        out_vol += amount
        out_amounts.append(amount)
        if amount <= _EPS or pool_amount <= _EPS:
            n_unmatched += 1
            holds.append(math.nan)
            continue

        reference_ts = pool_weighted_ts / pool_amount
        hold = ts - reference_ts
        if amount >= pool_amount - _EPS:
            matched = pool_amount
            pool_amount = 0.0
            pool_weighted_ts = 0.0
        else:
            matched = amount
            remaining_ratio = (pool_amount - matched) / pool_amount
            pool_weighted_ts *= remaining_ratio
            pool_amount -= matched

        if hold < -1e-6:
            raise AssertionError(f"negative holding time {hold} for OUT at {ts}")

        matched_vol += matched
        excess = amount - matched
        if excess > _EPS:
            n_partial += 1
            excess_vol += excess
        if matched > 0.0:
            holds.append(max(0.0, hold))

    return _collapse(
        "prop",
        out_amounts,
        holds,
        n_in=n_in,
        n_out=n_out,
        in_vol=in_vol,
        out_vol=out_vol,
        matched_vol=matched_vol,
        n_out_unmatched=n_unmatched,
        n_out_partial=n_partial,
        excess_out_vol=excess_vol,
    )


def _fifo(ordered: Sequence[HoldEvent]) -> HoldTimeResult:
    queue: deque[list[float]] = deque()
    pool_amount = 0.0
    n_in = n_out = n_unmatched = n_partial = 0
    in_vol = out_vol = matched_vol = excess_vol = 0.0
    out_amounts: list[float] = []
    holds: list[float] = []

    for ts, direction, amount in ordered:
        if direction == "IN":
            n_in += 1
            in_vol += amount
            queue.append([ts, amount])
            pool_amount += amount
            continue

        n_out += 1
        out_vol += amount
        out_amounts.append(amount)
        if amount <= _EPS or pool_amount <= _EPS:
            n_unmatched += 1
            holds.append(math.nan)
            continue

        matched = amount if amount < pool_amount else pool_amount
        remaining = matched
        weighted = 0.0
        while remaining > _EPS and queue:
            head = queue[0]
            take = remaining if remaining < head[1] else head[1]
            weighted += take * (ts - head[0])
            head[1] -= take
            remaining -= take
            if head[1] <= _EPS:
                queue.popleft()
        pool_amount -= matched
        if pool_amount <= _EPS:
            pool_amount = 0.0
            queue.clear()

        hold = weighted / matched
        if hold < -1e-6:
            raise AssertionError(f"negative holding time {hold} for OUT at {ts}")
        holds.append(max(0.0, hold))

        matched_vol += matched
        excess = amount - matched
        if excess > _EPS:
            n_partial += 1
            excess_vol += excess

    return _collapse(
        "fifo",
        out_amounts,
        holds,
        n_in=n_in,
        n_out=n_out,
        in_vol=in_vol,
        out_vol=out_vol,
        matched_vol=matched_vol,
        n_out_unmatched=n_unmatched,
        n_out_partial=n_partial,
        excess_out_vol=excess_vol,
    )


def compute_wallet_hold_time(
    events: Sequence[HoldEvent],
    *,
    method: str = "prop",
) -> HoldTimeResult:
    """Compute one wallet's holding-time statistics from its ordered events.

    ``events`` is ``(block_timestamp_seconds, "IN"|"OUT", amount)``. The caller
    supplies only USDT, valid, positive, non-self transfers for this wallet.
    Timestamps may be unsorted; ties at the same second are ordered IN before
    OUT so a same-second pair is a valid zero-second hold.
    """
    if method not in S1_HOLD_TIME_METHODS:
        raise ValueError(f"method must be one of {S1_HOLD_TIME_METHODS}, got {method!r}")
    ordered = _ordered(events)
    return _fifo(ordered) if method == "fifo" else _proportional(ordered)
