from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class TrainingConfig:
    """Configuration d'entraînement et de génération des prévisions."""

    freq: str = "D"
    horizon: int = 30
    season_length: int = 7
    validation_size: int = 30
    test_size: int = 30
    ma_window: int = 7
    alpha: float = 0.05
    random_state: int = 42
    primary_metric: str = "wape"
    tie_breaker: str = "mae"
    artifacts_dir: Path = field(default_factory=lambda: Path("artifacts/forecasting"))
