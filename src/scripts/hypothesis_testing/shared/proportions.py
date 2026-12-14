"""Binary rule pass-rate contrasts (Wilson 95% CIs, Newcombe risk difference, Fisher/z tests) & manifests."""
from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from scipy import stats
import pandas as pd

from src.scripts.config import HYPOTHESIS_TESTING_OUTPUT_DIR
from src.scripts.eda.bivariate.metrics import wilson_ci
from src.scripts.output_utils import (
    append_csv_rows,
    get_artifact_output_path,
    get_tabular_output_path,
    with_user_metadata,
)


def two_proportion_contrast(
    pass_a: int,
    n_a: int,
    pass_b: int,
    n_b: int,
    *,
    label_a: str = "illicit",
    label_b: str = "licit",
    rule_name: str = "",
    scope: str = "full_frame",
) -> dict[str, Any]:
    """Compare binary rule pass rates between two independent arms with exact & asymptotic tests."""
    rate_a = pass_a / n_a if n_a > 0 else 0.0
    rate_b = pass_b / n_b if n_b > 0 else 0.0
    l_a, u_a = wilson_ci(pass_a, n_a)
    l_b, u_b = wilson_ci(pass_b, n_b)

    # Newcombe-Wilson hybrid 95% CI for risk difference (rate_a - rate_b)
    rd = rate_a - rate_b
    rd_low = rd - math.sqrt((rate_a - l_a) ** 2 + (u_b - rate_b) ** 2)
    rd_high = rd + math.sqrt((u_a - rate_a) ** 2 + (rate_b - l_b) ** 2)
    rel_risk = (rate_a / rate_b) if rate_b > 0 else (float("nan") if rate_a == 0 else float("inf"))

    # Pooled two-proportion z-test
    pooled_p = (pass_a + pass_b) / max(n_a + n_b, 1)
    se = math.sqrt(max(pooled_p * (1.0 - pooled_p) * (1.0 / max(n_a, 1) + 1.0 / max(n_b, 1)), 1e-18))
    z_stat = rd / se if (n_a > 0 and n_b > 0 and 0.0 < pooled_p < 1.0) else 0.0
    p_z = float(2.0 * stats.norm.sf(abs(z_stat)))

    # Fisher's exact test (handles rare passes cleanly)
    table = [[pass_a, max(n_a - pass_a, 0)], [pass_b, max(n_b - pass_b, 0)]]
    odds_ratio, p_fisher = stats.fisher_exact(table, alternative="two-sided")

    return {
        "scope": scope,
        "rule_name": rule_name,
        "arm_a": label_a,
        "arm_b": label_b,
        "pass_a": int(pass_a),
        "n_a": int(n_a),
        "rate_a": float(rate_a),
        "ci_a_low": float(l_a),
        "ci_a_high": float(u_a),
        "pass_b": int(pass_b),
        "n_b": int(n_b),
        "rate_b": float(rate_b),
        "ci_b_low": float(l_b),
        "ci_b_high": float(u_b),
        "risk_diff_a_minus_b": float(rd),
        "rd_ci_low": float(rd_low),
        "rd_ci_high": float(rd_high),
        "relative_risk_a_over_b": float(rel_risk),
        "odds_ratio": float(odds_ratio),
        "z_stat": float(z_stat),
        "p_value_z": p_z,
        "p_value_fisher": float(p_fisher),
    }


def frame_proportion_contrast(
    frame: pd.DataFrame,
    pass_col: str,
    elig_col: str,
    *,
    label_a: str = "illicit",
    label_b: str = "licit",
    rule_name: str = "",
    scope: str = "matched",
) -> dict[str, Any]:
    """Compute ``two_proportion_contrast`` directly from an in-memory wallet DataFrame."""
    elig_mask = frame[elig_col].fillna(False).astype(bool)
    pass_vals = pd.to_numeric(frame[pass_col], errors="coerce").fillna(0.0) >= 1.0
    mask_a = (frame["wallet_class"] == label_a) & elig_mask
    mask_b = (frame["wallet_class"] == label_b) & elig_mask
    return two_proportion_contrast(
        int((mask_a & pass_vals).sum()),
        int(mask_a.sum()),
        int((mask_b & pass_vals).sum()),
        int(mask_b.sum()),
        label_a=label_a,
        label_b=label_b,
        rule_name=rule_name,
        scope=scope,
    )


OUTPUT_STAGES: tuple[str, ...] = ("before_resampling", "after_resampling")


def resolve_ht_output_dir(
    hypothesis: str,
    *,
    stage: str = "before_resampling",
    base_dir: Path | None = None,
) -> Path:
    """Resolve ``outputs/hypothesis_testing/<stage>/<hypothesis>``; ``base_dir`` replaces ``.../<stage>``."""
    valid = ("shared", "h1", "h2", "h3", "h4", "h5", "h6")
    if hypothesis not in valid:
        raise ValueError(f"hypothesis must be one of {valid}, got {hypothesis!r}")
    if stage not in OUTPUT_STAGES:
        raise ValueError(f"stage must be one of {OUTPUT_STAGES}, got {stage!r}")
    root = Path(base_dir) if base_dir is not None else HYPOTHESIS_TESTING_OUTPUT_DIR / stage
    return root if root.name == hypothesis else root / hypothesis


def write_ht_csv(output_dir: Path, name: str, df: pd.DataFrame) -> Path:
    """Write or append a DataFrame to ``<output_dir>/<username>_<name>.csv``."""
    csv_path = get_tabular_output_path(Path(output_dir), name)
    if not df.empty:
        append_csv_rows(csv_path, df.to_dict(orient="records"))
    elif not csv_path.exists() or csv_path.stat().st_size == 0:
        from src.scripts.output_utils import append_dataframe_csv

        append_dataframe_csv(csv_path, df)
    return csv_path


def write_ht_manifest(
    hypothesis: str,
    output_dir: Path,
    *,
    snapshot_id: str,
    artifacts: Sequence[Mapping[str, Any]],
    extra: Mapping[str, Any] | None = None,
    name: str = "manifest",
) -> Path:
    """Write standardized ``<name>.json`` (default ``manifest.json``) for a run."""
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = with_user_metadata(
        {
            "hypothesis": hypothesis,
            "snapshot_id": snapshot_id,
            "generated_at_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "artifacts": [dict(a) for a in artifacts],
        }
    )
    if extra:
        payload.update(dict(extra))
    path = get_artifact_output_path(target, name, "json")
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path
