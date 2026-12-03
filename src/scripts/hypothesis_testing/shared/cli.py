"""Shared ``--sampler`` CLI flags for the H2/H4/H6 runners.

One place maps a sampler name to a ``Sampler`` so the three ``main.py`` files
cannot drift. Not re-exported from ``shared/__init__`` on purpose: concrete
samplers outside ``shared/`` import ``shared.sampling``, and an eager import
here would make that a cycle.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from src.scripts.hypothesis_testing.shared.sampling import (
    Sampler,
    capped_sampler,
    full_sampler,
)

SAMPLER_NAMES: tuple[str, ...] = ("capped", "full", "matched")


def add_sampler_args(parser: argparse.ArgumentParser) -> None:
    """Register ``--sampler`` and strategy-specific configuration flags."""
    parser.add_argument("--sampler", choices=SAMPLER_NAMES, default="capped", help='Specify sampler.')
    parser.add_argument("--seed", type=int, default=42, help='Random seed for reproducibility.')
    parser.add_argument("--max-per-cohort", type=int, default=20_000, help='Maximum licit wallets per cohort in capped mode.')
    parser.add_argument("--cohort-dir", type=Path, default=None, help='Specify cohort dir.')
    parser.add_argument("--matching-ratio", type=float, default=1.0, help='Specify matching ratio.')
    parser.add_argument("--n-suspicious-seeds", type=int, default=500, help='Specify n suspicious seeds.')
    parser.add_argument("--max-cluster-size", type=int, default=10_000, help='Specify max cluster size.')
    parser.add_argument("--min-tx-count", type=int, default=0, help='Specify min tx count.')


def sampler_from_args(args: argparse.Namespace) -> Sampler:
    """Build the ``Sampler`` named by ``args.sampler``."""
    if args.sampler == "capped":
        return capped_sampler(seed=args.seed, max_per_cohort=args.max_per_cohort)
    if args.sampler == "full":
        return full_sampler(seed=args.seed)
    if args.sampler == "matched":
        # Lazy import breaks shared <-> resampling cycle while keeping one CLI registry.
        from src.scripts.hypothesis_testing.resampling import (
            SamplingDesign,
            matched_sampler,
        )

        design = SamplingDesign(
            seed=args.seed,
            matching_ratio=args.matching_ratio,
            n_suspicious_seeds=args.n_suspicious_seeds,
            max_cluster_size=args.max_cluster_size,
            min_tx_count=args.min_tx_count,
        )
        return matched_sampler(design=design, cohort_dir=args.cohort_dir)
    raise ValueError(f"Unknown sampler {args.sampler!r}; choose from {SAMPLER_NAMES}")
