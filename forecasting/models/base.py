from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import pandas as pd


@dataclass
class ForecastOutput:
    """Sortie commune à tous les modèles de prévision."""

    mean: pd.Series
    lower: pd.Series | None = None
    upper: pd.Series | None = None
    model_name: str = "unknown"

    def __post_init__(self) -> None:
        self.mean = self.mean.astype(float)
        self.mean.index = pd.DatetimeIndex(self.mean.index)
        self.mean.index.name = "date"
        if self.lower is not None:
            self.lower = self.lower.astype(float)
            self.lower.index = self.mean.index
        if self.upper is not None:
            self.upper = self.upper.astype(float)
            self.upper.index = self.mean.index


class ForecastModel(ABC):
    """Interface commune à tous les modèles.

    Ajouter un modèle revient à implémenter ``fit`` / ``predict`` / ``supports``
    sans modifier le pipeline d'entraînement. Les modèles qui n'utilisent pas
    les variables externes ignorent simplement ``exog``.
    """

    name: str = "base"

    @classmethod
    def supports(cls, y: pd.Series) -> bool:
        """Le modèle est-il applicable à cette série ?"""
        return len(y.dropna()) >= 10

    @abstractmethod
    def fit(
        self, y: pd.Series, exog: pd.DataFrame | None = None
    ) -> ForecastModel:
        ...

    @abstractmethod
    def predict(
        self,
        horizon: int,
        alpha: float = 0.05,
        future_exog: pd.DataFrame | None = None,
    ) -> ForecastOutput:
        """alpha = risque de l'intervalle de confiance (0.05 => IC 95 %)."""
        ...
