"""Shared ``--sampler`` CLI flags for the H2/H4/H6 runners.

One place maps a sampler name to a ``Sampler`` so the three ``main.py`` files
cannot drift. Not re-exported from ``shared/__init__`` on purpose: concrete
samplers outside ``shared/`` import ``shared.sampling``, and an eager import
here would make that a cycle.
"""
from __future__ import annotations

import argparse

from src.scripts.hypothesis_testing.shared.sampling import Sampler, capped_sampler

SAMPLER_NAMES: tuple[str, ...] = ("capped",)


def add_sampler_args(parser: argparse.ArgumentParser) -> None:
    """Register ``--sampler``, ``--seed`` and ``--max-per-cohort``."""
    parser.add_argument("--sampler", choices=SAMPLER_NAMES, default="capped")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--max-per-cohort", type=int, default=20_000)


def sampler_from_args(args: argparse.Namespace) -> Sampler:
    """Build the ``Sampler`` named by ``args.sampler``."""
    if args.sampler == "capped":
        return capped_sampler(seed=args.seed, max_per_cohort=args.max_per_cohort)
    raise ValueError(f"Unknown sampler {args.sampler!r}; choose from {SAMPLER_NAMES}")
