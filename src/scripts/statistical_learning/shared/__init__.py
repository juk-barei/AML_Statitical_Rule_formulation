"""Shared splitters, train-fold-only preprocessors, and evaluation helpers for STL."""
from src.scripts.statistical_learning.shared.preprocessing import (
    ALL_MODEL_FEATURES,
    CONTINUOUS_FEATURES,
    DERIVED_FEATURES,
    ELIGIBILITY_FLAGS,
    STL_METADATA_COLUMNS,
    FoldPreprocessor,
    derive_stl_stratification_columns,
    stratified_group_kfold_indices,
    temporal_era_split,
)

__all__ = [
    "ALL_MODEL_FEATURES",
    "CONTINUOUS_FEATURES",
    "DERIVED_FEATURES",
    "ELIGIBILITY_FLAGS",
    "STL_METADATA_COLUMNS",
    "FoldPreprocessor",
    "derive_stl_stratification_columns",
    "stratified_group_kfold_indices",
    "temporal_era_split",
]
