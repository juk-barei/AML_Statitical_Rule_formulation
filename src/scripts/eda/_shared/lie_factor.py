"""Honest visual-encoding helpers: Tufte lie factor and geometric histograms."""
from __future__ import annotations

import math
from collections.abc import Sequence


def lie_factor(data_effect: float, graphic_effect: float) -> float:
    """Return ``graphic_effect / data_effect`` for two non-zero effects."""
    if data_effect == 0.0:
        raise ValueError("data_effect must be non-zero to compute a lie factor.")
    return float(graphic_effect) / float(data_effect)


def geometric_bin_edges(
    min_value: float,
    max_value: float,
    *,
    ratio: float = 1.10,
) -> tuple[float, ...]:
    """Return log-spaced edges where each bin is a fixed multiplicative increase.

    ``ratio=1.10`` means each bin is a 10% increase. The first edge is
    ``min_value`` and the last edge is >= ``max_value``.
    """
    if min_value <= 0.0:
        raise ValueError("min_value must be positive for geometric bins.")
    if max_value < min_value:
        raise ValueError("max_value must be >= min_value.")
    if ratio <= 1.0:
        raise ValueError("ratio must be > 1.")

    log_ratio = math.log10(ratio)
    lo = math.log10(min_value)
    hi = math.log10(max_value)
    n_bins = max(1, int(math.ceil((hi - lo) / log_ratio)))
    return tuple(10.0 ** (lo + k * log_ratio) for k in range(n_bins + 1))


def bin_width_lie_factors(
    edges: Sequence[float],
    visual_widths: Sequence[float] | None = None,
) -> list[float]:
    """Compare relative bin widths in data and display space.

    The first bin is the reference. Geometric bins on a log axis return 1.0
    for every bin. If ``visual_widths`` is omitted, the data widths are used,
    which represents a linear axis (lie factor 1 by construction).
    """
    if len(edges) < 2:
        raise ValueError("At least two edges are required.")
    data_rel = [
        (float(edges[i + 1]) - float(edges[i])) / float(edges[i])
        for i in range(len(edges) - 1)
    ]
    if any(width <= 0.0 for width in data_rel):
        raise ValueError("edges must be strictly increasing and positive.")

    if visual_widths is None:
        visual_widths = data_rel
    if len(visual_widths) != len(data_rel):
        raise ValueError("visual_widths must match the number of bins.")

    visual = [float(width) for width in visual_widths]
    if any(width <= 0.0 for width in visual):
        raise ValueError("visual_widths must be positive.")

    data_ref = data_rel[0]
    visual_ref = visual[0]
    return [
        (visual_width / visual_ref) / (data_width / data_ref)
        for data_width, visual_width in zip(data_rel, visual, strict=True)
    ]


def bar_height_lie_factor(
    value_a: float,
    value_b: float,
    visual_a: float,
    visual_b: float,
    *,
    baseline: float = 0.0,
) -> float:
    """Compare a bar-height change with the underlying data change.

    ``visual_a``/``visual_b`` are bar lengths measured from ``baseline``.
    With a zero baseline and linear axis, proportional bars return 1.0.
    """
    data_denom = float(value_a) - float(baseline)
    visual_denom = float(visual_a)
    if data_denom == 0.0:
        raise ValueError("value_a must differ from baseline.")
    if visual_denom == 0.0:
        raise ValueError("visual_a must be non-zero.")
    data_effect = (float(value_b) - float(value_a)) / data_denom
    graphic_effect = (float(visual_b) - float(visual_a)) / visual_denom
    return lie_factor(data_effect, graphic_effect)
