from __future__ import annotations

import numpy as np
import pandas as pd

from forecasting.models.base import ForecastModel, ForecastOutput
from forecasting.utils import future_index, infer_frequency


class _ConstantBaseline(ForecastModel):
    """Base commune : `self.level_` est la prévision constante."""

    def fit(self, y: pd.Series) -> "_ConstantBaseline":
        self.y_ = y.astype(float).dropna()
        self.freq_ = infer_frequency(self.y_.index)
        return self

    def predict(self, horizon: int, alpha: float = 0.05) -> ForecastOutput:
        idx = future_index(self.y_.index[-1], horizon, self.freq_)
        return ForecastOutput(
            mean=pd.Series(self.level_, index=idx, dtype=float),
            model_name=self.name,
        )


class NaiveModel(_ConstantBaseline):
    """Baseline 1 : dernière valeur observée."""

    name = "naive"

    def fit(self, y: pd.Series) -> "NaiveModel":
        super().fit(y)
        self.level_ = float(self.y_.iloc[-1])
        return self


class SeasonalNaiveModel(_ConstantBaseline):
    """Baseline 2 : répète la dernière saison (ex. 7 jours)."""

    name = "seasonal_naive"

    def __init__(self, season_length: int = 7) -> None:
        self.season_length = season_length

    def fit(self, y: pd.Series) -> "SeasonalNaiveModel":
        super().fit(y)
        if len(self.y_) < self.season_length:
            raise ValueError("Série plus courte que la saison")
        self.season_ = self.y_.iloc[-self.season_length :].to_numpy()
        return self

    def predict(self, horizon: int, alpha: float = 0.05) -> ForecastOutput:
        reps = int(np.ceil(horizon / self.season_length))
        values = np.tile(self.season_, reps)[:horizon]
        idx = future_index(self.y_.index[-1], horizon, self.freq_)
        return ForecastOutput(
            mean=pd.Series(values, index=idx, dtype=float),
            model_name=self.name,
        )


class MovingAverageModel(_ConstantBaseline):
    """SMA (moyenne simple) ou EMA (moyenne exponentielle)."""

    def __init__(self, window: int = 7, kind: str = "sma") -> None:
        if kind not in {"sma", "ema"}:
            raise ValueError("kind doit être 'sma' ou 'ema'")
        self.window = window
        self.kind = kind
        self.name = f"{kind}_{window}"

    def fit(self, y: pd.Series) -> "MovingAverageModel":
        super().fit(y)
        if len(self.y_) < self.window:
            raise ValueError("Série plus courte que la fenêtre")
        if self.kind == "sma":
            self.level_ = float(self.y_.iloc[-self.window :].mean())
        else:
            self.level_ = float(
                self.y_.ewm(span=self.window, adjust=False).mean().iloc[-1]
            )
        return self
