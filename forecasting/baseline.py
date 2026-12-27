from __future__ import annotations

import numpy as np
import pandas as pd

from forecasting.data import future_index, infer_frequency
from forecasting.models.base import ForecastModel, ForecastOutput


class _ConstantBaseline(ForecastModel):
    """Base commune : `self.level_` est la prévision constante."""

    def fit(
        self, y: pd.Series, exog: pd.DataFrame | None = None
    ) -> _ConstantBaseline:
        self.y_ = y.astype(float).dropna()
        self.freq_ = infer_frequency(self.y_.index)
        self.residuals_: np.ndarray | None = None
        return self

    def _interval(
        self, mean: pd.Series, alpha: float
    ) -> tuple[pd.Series | None, pd.Series | None]:
        """Intervalle empirique à partir des résidus du modèle."""
        if self.residuals_ is None or len(self.residuals_) < 2:
            return None, None
        q_low, q_high = np.quantile(self.residuals_, [alpha / 2, 1 - alpha / 2])
        return (mean + q_low).clip(lower=0.0), (mean + q_high).clip(lower=0.0)

    def predict(
        self,
        horizon: int,
        alpha: float = 0.05,
        future_exog: pd.DataFrame | None = None,
    ) -> ForecastOutput:
        index = future_index(self.y_.index[-1], horizon, self.freq_)
        mean = pd.Series(self.level_, index=index, dtype=float)
        lower, upper = self._interval(mean, alpha)
        return ForecastOutput(
            mean=mean, lower=lower, upper=upper, model_name=self.name
        )


class NaiveModel(_ConstantBaseline):
    """Baseline 1 : dernière valeur observée."""

    name = "naive"

    def fit(
        self, y: pd.Series, exog: pd.DataFrame | None = None
    ) -> NaiveModel:
        super().fit(y, exog)
        self.level_ = float(self.y_.iloc[-1])
        self.residuals_ = (self.y_ - self.level_).to_numpy()
        return self


class SeasonalNaiveModel(_ConstantBaseline):
    """Baseline 2 : répète la dernière saison (ex. 7 jours)."""

    name = "seasonal_naive"

    def __init__(self, season_length: int = 7) -> None:
        self.season_length = season_length

    def fit(
        self, y: pd.Series, exog: pd.DataFrame | None = None
    ) -> SeasonalNaiveModel:
        super().fit(y, exog)
        if len(self.y_) < self.season_length:
            raise ValueError("Série plus courte que la saison")
        self.season_ = self.y_.iloc[-self.season_length :].to_numpy()
        fitted = np.tile(
            self.season_, int(np.ceil(len(self.y_) / self.season_length))
        )[: len(self.y_)]
        self.residuals_ = self.y_.to_numpy() - fitted
        return self

    def predict(
        self,
        horizon: int,
        alpha: float = 0.05,
        future_exog: pd.DataFrame | None = None,
    ) -> ForecastOutput:
        repetitions = int(np.ceil(horizon / self.season_length))
        values = np.tile(self.season_, repetitions)[:horizon]
        index = future_index(self.y_.index[-1], horizon, self.freq_)
        mean = pd.Series(values, index=index, dtype=float)
        lower, upper = self._interval(mean, alpha)
        return ForecastOutput(
            mean=mean, lower=lower, upper=upper, model_name=self.name
        )


class MovingAverageModel(_ConstantBaseline):
    """SMA (moyenne simple) ou EMA (moyenne exponentielle)."""

    def __init__(self, window: int = 7, kind: str = "sma") -> None:
        if kind not in {"sma", "ema"}:
            raise ValueError("kind doit être 'sma' ou 'ema'")
        self.window = window
        self.kind = kind
        self.name = f"{kind}_{window}"

    def fit(
        self, y: pd.Series, exog: pd.DataFrame | None = None
    ) -> MovingAverageModel:
        super().fit(y, exog)
        if len(self.y_) < self.window:
            raise ValueError("Série plus courte que la fenêtre")
        if self.kind == "sma":
            self.level_ = float(self.y_.iloc[-self.window :].mean())
        else:
            self.level_ = float(
                self.y_.ewm(span=self.window, adjust=False).mean().iloc[-1]
            )
        self.residuals_ = (self.y_ - self.level_).to_numpy()
        return self


class CrostonModel(ForecastModel):
    """Croston : prévision des demandes intermittentes.

    La méthode sépare la **taille** des demandes non nulles de l'**intervalle**
    qui les sépare, lisse les deux avec un lissage exponentiel simple, puis
    prévoit un débit constant ``taille / intervalle``.
    """

    name = "croston"

    def __init__(self, alpha: float = 0.1) -> None:
        self.alpha = alpha

    @classmethod
    def supports(cls, y: pd.Series) -> bool:
        values = y.dropna()
        if len(values) < 20:
            return False
        non_zero = int((values > 0).sum())
        # Réservé aux séries réellement intermittentes.
        return 2 <= non_zero < 0.5 * len(values)

    def fit(
        self, y: pd.Series, exog: pd.DataFrame | None = None
    ) -> CrostonModel:
        self.y_ = y.astype(float).dropna()
        self.freq_ = infer_frequency(self.y_.index)
        demand = self.y_.to_numpy()
        indices = np.flatnonzero(demand > 0)

        if len(indices) < 2:
            raise ValueError("Croston nécessite au moins deux demandes non nulles")

        first = int(indices[0])
        size = float(demand[first])
        interval = float(first + 1)
        last_index = first

        for index in range(first + 1, len(demand)):
            if demand[index] > 0:
                gap = index - last_index
                size += self.alpha * (demand[index] - size)
                interval += self.alpha * (gap - interval)
                last_index = index

        self.rate_ = max(size / interval, 0.0) if interval > 0 else 0.0
        self.residuals_ = (self.y_ - self.rate_).to_numpy()
        return self

    def predict(
        self,
        horizon: int,
        alpha: float = 0.05,
        future_exog: pd.DataFrame | None = None,
    ) -> ForecastOutput:
        index = future_index(self.y_.index[-1], horizon, self.freq_)
        mean = pd.Series(self.rate_, index=index, dtype=float)
        q_low, q_high = np.quantile(self.residuals_, [alpha / 2, 1 - alpha / 2])
        return ForecastOutput(
            mean=mean,
            lower=(mean + q_low).clip(lower=0.0),
            upper=(mean + q_high).clip(lower=0.0),
            model_name=self.name,
        )
