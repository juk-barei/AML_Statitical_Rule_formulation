"""Indicator and design construction for the combined Phase-1 rule score."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from src.scripts.config import STATISTICAL_LEARNING_OUTPUT_DIR
from src.scripts.statistical_learning.hong.rules import (
    ACTIVITY_BANDS,
    H1_VARIABLE,
    H3_VARIABLE,
    activity_matrix,
    indicator,
    select_banded_h3,
    select_sign_cutoff,
)
from src.scripts.statistical_learning.rule_based.model import RuleBasedScorer

HOK_RULE_COLUMNS: tuple[str, ...] = (
    "rule_h2_burst",
    "rule_h2_short_lifetime_ge5",
    "rule_h4_gas_overlap",
    "rule_h6_band_cv_delta_t",
)
COMPONENT_RULE_COLUMNS: tuple[str, ...] = (
    "rule:h1_long_hold",
    "rule:h3_proxy:tx_0_1",
    "rule:h3_proxy:tx_2_4",
    "rule:h3_proxy:tx_5_19",
    "rule:h3_proxy:tx_20_plus",
    *HOK_RULE_COLUMNS,
)


def select_combined_specs(
    frame: pd.DataFrame,
    y: np.ndarray,
    weights: np.ndarray,
) -> tuple[dict[str, Any] | None, dict[str, dict[str, Any]]]:
    """Choose H1 long-hold and H3 banded lifetime specs inside the supplied rows."""
    h1 = select_sign_cutoff(frame[H1_VARIABLE], y, weights, variable="avg_hold_time_prop")
    h3 = select_banded_h3(frame, y, weights)
    return h1, h3


def build_combined_design(
    frame: pd.DataFrame,
    h1_spec: dict[str, Any] | None,
    h3_specs: dict[str, dict[str, Any]] | None,
    hok_scorer: RuleBasedScorer,
) -> tuple[np.ndarray, list[str]]:
    """Activity one-hot + H1/H3/H2/H4/H6 binary indicators."""
    x_act, names = activity_matrix(frame)
    n = len(frame)
    blocks = [x_act]

    if h1_spec is not None:
        blocks.append(indicator(frame[H1_VARIABLE], h1_spec).reshape(-1, 1))
    else:
        blocks.append(np.zeros((n, 1), dtype=float))
    names = [*names, "rule:h1_long_hold"]

    bands = frame["activity_band"].astype(str).to_numpy()
    for band in ACTIVITY_BANDS:
        spec = (h3_specs or {}).get(band)
        if spec is None:
            blocks.append(np.zeros((n, 1), dtype=float))
        else:
            in_band = bands == band
            blocks.append((indicator(frame[H3_VARIABLE], spec) * in_band).reshape(-1, 1))
        names = [*names, f"rule:h3_proxy:{band}"]

    hok_matrix = hok_scorer.extract_rule_matrix(frame)
    blocks.append(hok_matrix)
    names = [*names, *HOK_RULE_COLUMNS]
    return np.column_stack(blocks), names


def model_feature_indices(names: list[str], model: str) -> list[int]:
    """Column indices for the comparator models (baseline, hong, hok_rule, combined)."""
    band_idx = [i for i, n in enumerate(names) if n.startswith("band:")]
    h1_h3_idx = [i for i, n in enumerate(names) if n in COMPONENT_RULE_COLUMNS[:5]]
    hok_idx = [i for i, n in enumerate(names) if n in HOK_RULE_COLUMNS]
    if model == "baseline":
        return band_idx
    if model == "hong":
        return band_idx + h1_h3_idx
    if model == "hok_rule":
        return hok_idx
    if model == "combined":
        return band_idx + h1_h3_idx + hok_idx
    raise ValueError(f"Unknown model: {model}")


def default_rule_config_path(mode: str) -> Path | None:
    base = STATISTICAL_LEARNING_OUTPUT_DIR / "rule_based" / mode
    candidates = sorted(base.glob("*_rule_config.json"))
    return candidates[-1] if candidates else None


def load_hok_scorer(
    mode: str,
    rule_config_path: Path | None = None,
) -> tuple[RuleBasedScorer, dict[str, Any]]:
    """Build the fixed-threshold H2/H4/H6 indicator scorer from an existing rule config."""
    path = Path(rule_config_path) if rule_config_path is not None else default_rule_config_path(mode)
    if path is None or not path.exists():
        scorer = RuleBasedScorer()
        return scorer, {"source": None, "thresholds": _scorer_thresholds(scorer)}
    payload = json.loads(path.read_text(encoding="utf-8"))
    thr = payload.get("thresholds") or {}
    scorer = RuleBasedScorer(
        burst_threshold=float(thr.get("burst_threshold", 0.5)),
        lifetime_threshold_ge5=float(thr.get("lifetime_threshold_ge5", 1.5)),
        gas_jaccard_threshold=float(thr.get("gas_jaccard_threshold", 0.0)),
        cv_dt_threshold_low=float(thr.get("cv_dt_threshold_low", 1.0)),
        cv_dt_threshold_high=float(thr.get("cv_dt_threshold_high", 0.8)),
    )
    return scorer, {"source": str(path), "thresholds": _scorer_thresholds(scorer)}


def _scorer_thresholds(scorer: RuleBasedScorer) -> dict[str, float]:
    return {
        "burst_threshold": float(scorer.burst_threshold),
        "lifetime_threshold_ge5": float(scorer.lifetime_threshold_ge5),
        "gas_jaccard_threshold": float(scorer.gas_jaccard_threshold),
        "cv_dt_threshold_low": float(scorer.cv_dt_threshold_low),
        "cv_dt_threshold_high": float(scorer.cv_dt_threshold_high),
    }
