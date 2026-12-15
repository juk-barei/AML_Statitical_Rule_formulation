"""Project-wide stdlib-only paths and cross-area domain constants.

Keep this module free of heavy third-party imports (no matplotlib, pandas, or
duckdb) so headless ETL, EDA, hypothesis testing, and statistical learning
scripts can import paths and canonical contract constants without startup tax.
"""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType

# Canonical repository and output directories (mirrors AGENTS.md layout)
ROOT: Path = Path(__file__).resolve().parents[2]
USER_CONFIG_PATH: Path = ROOT / ".user_config.toml"
OUTPUT: Path = ROOT / "outputs"
ETL_OUTPUT_DIR: Path = OUTPUT / "etl"
LOAD_EXPORT_DIR: Path = ETL_OUTPUT_DIR / "load"
PROFILING_OUTPUT_DIR: Path = ETL_OUTPUT_DIR / "transform" / "profile"
EDA_OUTPUT_DIR: Path = OUTPUT / "eda"
HYPOTHESIS_TESTING_OUTPUT_DIR: Path = OUTPUT / "hypothesis_testing"
STATISTICAL_LEARNING_OUTPUT_DIR: Path = OUTPUT / "statistical_learning"
BENCHMARK_OUTPUT_DIR: Path = OUTPUT / "benchmark"
VIZ_OUTPUT_DIR: Path = OUTPUT / "viz"

# Canonical cohort, hop-nesting, and Phase-1 rule threshold constants
COHORT_ORDER: tuple[str, ...] = ("illicit", "suspicious", "licit", "unlabeled")
HOP_LEVELS: tuple[int, ...] = (1, 2, 3, 4, 5)
RULE_THRESHOLDS: Mapping[str, float] = MappingProxyType(
    {
        "h2_lifetime_days": 7.0,
        "h2_burst_ratio_usdt": 0.75,
        "h4_jaccard_index": 0.50,
        "h6_cv_delta_t": 0.15,
    }
)

# Data hygiene and memory-safety bounds shared across analytical layers
BANNED_ANALYSIS_COLUMNS: frozenset[str] = frozenset({"fee_trx", "hex_address"})
DEFAULT_WALLET_SAMPLE_ROWS: int = 50_000
MAX_WALLET_SAMPLE_ROWS: int = 100_000
