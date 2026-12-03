"""Pure tripartite sampling design, CEM quota allocation, and survey weights.

Encodes the domain rules with zero database or file I/O:
1. ``illicit``: 100% complete census inside every eligible 2D stratum (weight = 1.0).
2. ``licit``: Coarsened Exact Matching (CEM) quota ``min(round(k * n_illicit_h), N_licit_h)``
   with post-stratification weight ``w_h = N_licit_h / n_licit_h``.
3. ``suspicious``: Whole-seed cluster sampling of ``m`` eligible seeds
   (``cluster_size <= max_cluster_size``), keeping 100% of wallets in each
   drawn seed with cluster Horvitz-Thompson weight ``N_seeds_elig / m_drawn``.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from src.scripts.config import MAX_WALLET_SAMPLE_ROWS
from src.scripts.hypothesis_testing.resampling.strata import (
    all_stratum_keys,
    parse_stratum_key,
)


@dataclass(frozen=True)
class SamplingDesign:
    """Configuration for tripartite matched-cohort construction."""

    seed: int = 42
    matching_ratio: float = 1.0
    n_suspicious_seeds: int = 500
    max_cluster_size: int = 10_000
    min_tx_count: int = 0
    max_total_rows: int = MAX_WALLET_SAMPLE_ROWS

    def __post_init__(self) -> None:
        if self.matching_ratio <= 0:
            raise ValueError(f"matching_ratio must be > 0, got {self.matching_ratio}")
        if self.n_suspicious_seeds < 0:
            raise ValueError(
                f"n_suspicious_seeds must be >= 0, got {self.n_suspicious_seeds}"
            )
        if self.max_cluster_size <= 0:
            raise ValueError(
                f"max_cluster_size must be > 0, got {self.max_cluster_size}"
            )
        if self.min_tx_count < 0:
            raise ValueError(f"min_tx_count must be >= 0, got {self.min_tx_count}")
        if self.max_total_rows <= 0 or self.max_total_rows > MAX_WALLET_SAMPLE_ROWS:
            raise ValueError(
                f"max_total_rows must be in 1..{MAX_WALLET_SAMPLE_ROWS}, got {self.max_total_rows}"
            )

    def config_dict(self) -> dict[str, Any]:
        """Serializable design parameters for manifests and cache checks."""
        return {
            "seed": int(self.seed),
            "matching_ratio": float(self.matching_ratio),
            "n_suspicious_seeds": int(self.n_suspicious_seeds),
            "max_cluster_size": int(self.max_cluster_size),
            "min_tx_count": int(self.min_tx_count),
        }


@dataclass(frozen=True)
class StratumQuota:
    """Per-stratum census/CEM target and post-stratification survey weights."""

    stratum_key: str
    activity_band: str
    has_usdt: bool
    n_illicit_pop: int
    n_illicit_target: int
    n_licit_pop: int
    n_licit_desired: int
    n_licit_target: int
    quota_capped: bool
    weight_illicit: float
    weight_licit: float

    def to_manifest_entry(self) -> dict[str, Any]:
        return {
            "activity_band": self.activity_band,
            "has_usdt": self.has_usdt,
            "n_illicit_pop": self.n_illicit_pop,
            "n_illicit_sample": self.n_illicit_target,
            "n_licit_pop": self.n_licit_pop,
            "n_licit_desired": self.n_licit_desired,
            "n_licit_sample": self.n_licit_target,
            "quota_capped": self.quota_capped,
            "weight_illicit": self.weight_illicit,
            "weight_licit": self.weight_licit,
        }


def allocate_cem_quotas(
    illicit_counts: Mapping[str, int],
    licit_counts: Mapping[str, int],
    design: SamplingDesign,
) -> tuple[StratumQuota, ...]:
    """Compute exact 2D CEM quotas and post-stratification weights across all strata."""
    unknown = (set(illicit_counts) | set(licit_counts)) - set(all_stratum_keys())
    if unknown:
        raise ValueError(f"Unknown stratum keys in population counts: {sorted(unknown)}")

    quotas: list[StratumQuota] = []
    for key in all_stratum_keys():
        band, has_usdt = parse_stratum_key(key)
        n_il = int(illicit_counts.get(key, 0))
        n_li_pop = int(licit_counts.get(key, 0))
        if n_il < 0 or n_li_pop < 0:
            raise ValueError(f"Negative count in stratum {key!r}: illicit={n_il}, licit={n_li_pop}")

        desired_li = int(round(design.matching_ratio * n_il))
        target_li = min(desired_li, n_li_pop)
        capped = target_li < desired_li

        w_il = 1.0 if n_il > 0 else 0.0
        w_li = (n_li_pop / target_li) if target_li > 0 else 0.0

        quotas.append(
            StratumQuota(
                stratum_key=key,
                activity_band=band,
                has_usdt=has_usdt,
                n_illicit_pop=n_il,
                n_illicit_target=n_il,
                n_licit_pop=n_li_pop,
                n_licit_desired=desired_li,
                n_licit_target=target_li,
                quota_capped=capped,
                weight_illicit=w_il,
                weight_licit=w_li,
            )
        )
    return tuple(quotas)


def compute_cluster_sampling_weight(n_eligible_seeds: int, n_sampled_seeds: int) -> float:
    """Horvitz-Thompson cluster weight ``N_seeds_eligible / m_seeds_sampled``."""
    if n_eligible_seeds < 0 or n_sampled_seeds < 0:
        raise ValueError("Seed counts must be non-negative.")
    if n_sampled_seeds == 0:
        return 0.0
    if n_sampled_seeds > n_eligible_seeds:
        raise ValueError(
            f"n_sampled_seeds ({n_sampled_seeds}) cannot exceed n_eligible_seeds ({n_eligible_seeds})"
        )
    return float(n_eligible_seeds / n_sampled_seeds)


def validate_sample_budget(total_rows: int, design: SamplingDesign) -> None:
    """Enforce the workspace bounded-memory contract (``<= max_total_rows``)."""
    if total_rows > design.max_total_rows:
        raise ValueError(
            f"Matched cohort size ({total_rows:,} wallets) exceeds "
            f"max_total_rows ({design.max_total_rows:,}). Reduce matching_ratio, "
            "n_suspicious_seeds, or max_cluster_size."
        )
