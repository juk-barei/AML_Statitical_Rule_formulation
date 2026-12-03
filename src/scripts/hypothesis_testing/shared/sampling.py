"""Pluggable wallet-sample contract between "how we sampled" and "how we test".

A runner never decides how wallets are drawn. It builds a ``SampleRequest``
(columns, eligibility filter, arms) and hands it to whichever ``Sampler`` the
CLI selected. Every sampler returns the same ``WalletSample`` type, so the
Steps 4–8 code path is identical for ``before_resampling`` and
``after_resampling`` runs. Mechanism and rejected alternatives:
``docs/dev/hypothesis_testing/shared/pluggable-sampler.md``.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from src.scripts.eda._shared.snapshot_io import (
    TransformedSnapshot,
    WalletSample,
    load_wallets_full_frame,
    sample_wallets_stratified,
)
from src.scripts.hypothesis_testing.shared.proportions import (
    OUTPUT_STAGES,
    resolve_ht_output_dir,
)


@dataclass(frozen=True)
class SampleRequest:
    """What a runner needs from a sample: columns, eligibility filter, and arms."""

    columns: tuple[str, ...]
    where_sql: str | None = None
    cohorts: tuple[str, ...] = ("illicit", "suspicious", "licit")

    def __post_init__(self) -> None:
        if not self.columns:
            raise ValueError("SampleRequest.columns must be non-empty.")
        if not self.cohorts:
            raise ValueError("SampleRequest.cohorts must be non-empty.")


Draw = Callable[[TransformedSnapshot, SampleRequest], WalletSample]


@dataclass(frozen=True)
class Sampler:
    """A named sampling strategy plus the output stage its results belong to.

    ``config`` is recorded verbatim in every hypothesis manifest so a reader
    can reproduce the draw (seed, caps, matched-cohort id, ...).
    """

    name: str
    output_stage: str
    draw_fn: Draw
    config: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.output_stage not in OUTPUT_STAGES:
            raise ValueError(
                f"output_stage must be one of {OUTPUT_STAGES}, got {self.output_stage!r}"
            )

    def draw(self, snapshot: TransformedSnapshot, request: SampleRequest) -> WalletSample:
        """Draw a sample and refuse one built from a different snapshot."""
        sample = self.draw_fn(snapshot, request)
        ensure_same_snapshot(sample, snapshot)
        return sample

    def manifest_fields(self) -> dict[str, Any]:
        """Provenance fields merged into ``write_ht_manifest(extra=...)``."""
        return {"sampler": self.name, "output_stage": self.output_stage, **dict(self.config)}


def ensure_same_snapshot(sample: WalletSample, snapshot: TransformedSnapshot) -> None:
    """Raise if ``sample`` was drawn from another snapshot (never mix counts)."""
    if sample.snapshot_id != snapshot.snapshot_id:
        raise ValueError(
            f"Sample snapshot {sample.snapshot_id!r} does not match analysis snapshot "
            f"{snapshot.snapshot_id!r}; full-frame denominators and sample statistics "
            "must come from the same frozen snapshot."
        )


def capped_sampler(*, seed: int = 42, max_per_cohort: int = 20_000) -> Sampler:
    """Raw four-arm sampler: illicit census plus ``max_per_cohort`` hashed draws per other arm."""

    def _draw(snapshot: TransformedSnapshot, request: SampleRequest) -> WalletSample:
        return sample_wallets_stratified(
            snapshot,
            list(request.columns),
            seed=seed,
            max_per_cohort=max_per_cohort,
            illicit_census=True,
            where_sql=request.where_sql,
            cohorts=request.cohorts,
        )

    return Sampler(
        name="capped",
        output_stage="before_resampling",
        draw_fn=_draw,
        config={"seed": int(seed), "max_per_cohort": int(max_per_cohort)},
    )


def full_sampler(*, seed: int = 42) -> Sampler:
    """Full-frame sampler for 23 GB RAM ``before_resampling`` runs (no row cap)."""

    def _draw(snapshot: TransformedSnapshot, request: SampleRequest) -> WalletSample:
        return load_wallets_full_frame(
            snapshot,
            list(request.columns),
            where_sql=request.where_sql,
            cohorts=request.cohorts,
        )

    return Sampler(
        name="full",
        output_stage="before_resampling",
        draw_fn=_draw,
        config={"seed": int(seed), "max_per_cohort": None},
    )


def arm_values(sample: WalletSample, column: str, arms: Sequence[str]) -> dict[str, Any]:
    """Split one sampled column into ``{arm: float ndarray}`` in ``arms`` order."""
    frame = sample.wallets
    return {
        arm: frame.loc[frame["wallet_class"] == arm, column].to_numpy(dtype=float)
        for arm in arms
    }


def resolve_sampler_output_dir(
    hypothesis: str,
    sampler: Sampler,
    *,
    base_dir: Path | None = None,
) -> Path:
    """Resolve stage + mode output dir (e.g. ``before_resampling/{capped,full}/<h>`` or ``after_resampling/<h>``)."""
    if sampler.output_stage == "before_resampling":
        stage_root = resolve_ht_output_dir(hypothesis, stage=sampler.output_stage, base_dir=base_dir)
        # Nest capped/full under before_resampling/<sampler.name>/<hypothesis> when using default root
        if base_dir is None:
            return stage_root.parent / sampler.name / hypothesis
        return stage_root
    return resolve_ht_output_dir(hypothesis, stage=sampler.output_stage, base_dir=base_dir)
