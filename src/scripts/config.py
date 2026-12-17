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
        "h1_max_passthrough_sec": 900.0,
        "h1_precision_passthrough_sec": 180.0,
        "h1_min_out_in_ratio": 0.95,
        "h2_lifetime_days": 7.0,
        "h2_burst_ratio_usdt": 0.75,
        "h4_jaccard_index": 0.50,
        "h6_cv_delta_t": 0.15,
    }
)

# S1 holding-time attribution methods (see eda/_shared/hold_time.py)
S1_HOLD_TIME_METHODS: tuple[str, ...] = ("prop", "fifo")
S1_PRIMARY_HOLD_TIME_METHOD: str = "prop"

# Hold-time thresholds (seconds) for the H1 sensitivity curve: 3m, 15m, 1h, 1d
H1_HOLD_TIME_SENSITIVITY_SEC: tuple[float, ...] = (180.0, 900.0, 3600.0, 86400.0)

# H3 spraying/funneling window: 1.5 h, fan-out > 7, fan-in >= 7, amount CV < 0.05
H3_WINDOW_SEC: float = 5400.0
H3_FANOUT_DEGREE: int = 7
H3_FANIN_DEGREE: int = 7
H3_AMOUNT_CV: float = 0.05

# H5 seed proximity: normalized 10*2^(1-d) -> 2^(1-d); 0 beyond hop 4
H5_SCORE_BASE: float = 2.0
H5_MAX_HOP: int = 4
H5_GRADIENT_SAMPLE_PER_HOP: int = 20_000
H5_H3_SAMPLE_PER_HOP: int = 5_000
H5_LICIT_SAMPLE: int = 100_000
H5_GRAPH_SEED: int = 42

# Data hygiene and memory-safety bounds shared across analytical layers
BANNED_ANALYSIS_COLUMNS: frozenset[str] = frozenset({"fee_trx", "hex_address"})
DEFAULT_WALLET_SAMPLE_ROWS: int = 50_000
MAX_WALLET_SAMPLE_ROWS: int = 100_000
