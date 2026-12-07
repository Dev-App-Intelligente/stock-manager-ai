from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import norm
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from statsmodels.tsa.statespace.sarimax import SARIMAX

from forecasting.data import infer_frequency
from forecasting.models.base import ForecastModel, ForecastOutput


class ExponentialSmoothingModel(ForecastModel):
    """Lissage exponentiel de Holt-Winters (tendance + saisonnalité)."""

    name = "exp_smoothing"

    def __init__(
        self,
        trend: str | None = "add",
        seasonal: str | None = "add",
        seasonal_periods: int = 7,
        damped_trend: bool = False,
    ) -> None:
        self.trend = trend
        self.seasonal = seasonal
        self.seasonal_periods = seasonal_periods
        self.damped_trend = damped_trend

    @classmethod
    def supports(cls, y: pd.Series) -> bool:
        return len(y.dropna()) >= 21

    def fit(self, y: pd.Series) -> "ExponentialSmoothingModel":
        self.y_ = y.astype(float).dropna()
        self.freq_ = infer_frequency(self.y_.index)
        seasonal = self.seasonal if len(self.y_) >= 2 * self.seasonal_periods else None
        self.model_ = ExponentialSmoothing(
            self.y_,
            trend=self.trend,
            seasonal=seasonal,
            seasonal_periods=self.seasonal_periods,
            damped_trend=self.damped_trend,
        ).fit(optimized=True)
        return self

    def predict(self, horizon: int, alpha: float = 0.05) -> ForecastOutput:
        # Holt-Winters n'expose pas d'intervalle natif dans statsmodels :
        # approximation classique à partir de l'écart-type des résidus,
        # avec une incertitude qui croît en sqrt(h).
        mean = self.model_.forecast(horizon)
        sigma = float(np.nanstd(np.asarray(self.model_.resid, dtype=float)))
        z_value = float(norm.ppf(1 - alpha / 2))
        margin = z_value * sigma * np.sqrt(np.arange(1, horizon + 1))
        index = mean.index
        return ForecastOutput(
            mean=mean,
            lower=pd.Series(mean.to_numpy() - margin, index=index),
            upper=pd.Series(mean.to_numpy() + margin, index=index),
            model_name=self.name,
        )


class SarimaModel(ForecastModel):
    """ARIMA/SARIMA (statsmodels). Ordre à ajuster / à grid-searcher."""

    name = "sarima"

    def __init__(
        self,
        order: tuple[int, int, int] = (1, 1, 1),
        seasonal_order: tuple[int, int, int, int] = (0, 1, 1, 7),
    ) -> None:
        self.order = order
        self.seasonal_order = seasonal_order

    @classmethod
    def supports(cls, y: pd.Series) -> bool:
        return len(y.dropna()) >= 30

    def fit(self, y: pd.Series) -> "SarimaModel":
        self.y_ = y.astype(float).dropna()
        self.freq_ = infer_frequency(self.y_.index)
        self.result_ = SARIMAX(
            self.y_,
            order=self.order,
            seasonal_order=self.seasonal_order,
            enforce_stationarity=False,
            enforce_invertibility=False,
        ).fit(disp=False)
        return self

    def predict(self, horizon: int, alpha: float = 0.05) -> ForecastOutput:
        fc = self.result_.get_forecast(horizon)
        ci = fc.conf_int(alpha=alpha)
        return ForecastOutput(
            mean=fc.predicted_mean,
            lower=ci.iloc[:, 0],
            upper=ci.iloc[:, 1],
            model_name=self.name,
        )
