"""Backward-compatible entry point delegating to ``statistical_learning.ml.main``."""
from src.scripts.statistical_learning.ml.main import (
    main,
    parse_args,
    run_statistical_learning,
)

__all__ = ["main", "parse_args", "run_statistical_learning"]

if __name__ == "__main__":
    raise SystemExit(main())
