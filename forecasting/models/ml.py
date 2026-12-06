from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor

from forecasting.models.base import ForecastModel, ForecastOutput
from forecasting.utils import future_index, infer_frequency

DEFAULT_LAGS = (1, 2, 3, 7, 14, 28)
DEFAULT_ROLLING = (7, 14)


def _calendar_features(dates: pd.DatetimeIndex) -> pd.DataFrame:
    cal = pd.DataFrame(index=dates)
    cal["dayofweek"] = dates.day_of_week
    cal["day"] = dates.day
    cal["month"] = dates.month
    cal["weekofyear"] = dates.isocalendar().week.to_numpy().astype(int)
    cal["is_weekend"] = (dates.day_of_week >= 5).astype(int)
    return cal


def build_supervised(
    y: pd.Series,
    lags: tuple[int, ...] = DEFAULT_LAGS,
    rolling: tuple[int, ...] = DEFAULT_ROLLING,
    add_calendar: bool = True,
) -> tuple[pd.DataFrame, pd.Series]:
    """Transforme une série en problème supervisé (X, y) sans fuite."""
    df = pd.DataFrame({"y": y.astype(float)})
    for lag in lags:
        df[f"lag_{lag}"] = df["y"].shift(lag)
    for w in rolling:
        df[f"roll_mean_{w}"] = df["y"].shift(1).rolling(w).mean()
        df[f"roll_std_{w}"] = df["y"].shift(1).rolling(w).std()
    if add_calendar:
        df = df.join(_calendar_features(pd.DatetimeIndex(df.index)))
    df = df.dropna()
    if df.empty:
        raise ValueError("Pas assez d'historique pour construire les features")
    return df.drop(columns=["y"]), df["y"]


def _feature_row(
    history: pd.Series,
    target_date,
    columns: list[str],
    lags: tuple[int, ...],
    rolling: tuple[int, ...],
    add_calendar: bool,
) -> pd.DataFrame:
    row: dict[str, float] = {}
    for lag in lags:
        row[f"lag_{lag}"] = float(history.iloc[-lag])
    for w in rolling:
        row[f"roll_mean_{w}"] = float(history.iloc[-w:].mean())
        row[f"roll_std_{w}"] = float(history.iloc[-w:].std())
    if add_calendar:
        cal = _calendar_features(pd.DatetimeIndex([target_date])).iloc[0]
        row.update(cal.to_dict())
    return pd.DataFrame([row]).reindex(columns=columns, fill_value=0.0)


class _RecursiveSklearnModel(ForecastModel):
    """Prévision multi-pas récursive avec un régresseur Scikit-learn."""

    lags: tuple[int, ...] = DEFAULT_LAGS
    rolling: tuple[int, ...] = DEFAULT_ROLLING
    add_calendar: bool = True

    def _build_estimator(self):
        raise NotImplementedError

    @classmethod
    def supports(cls, y: pd.Series) -> bool:
        return len(y.dropna()) >= max(cls.lags) + max(cls.rolling) + 10

    def fit(self, y: pd.Series) -> "_RecursiveSklearnModel":
        self.y_ = y.astype(float).dropna()
        self.freq_ = infer_frequency(self.y_.index)
        X, target = build_supervised(
            self.y_, lags=self.lags, rolling=self.rolling, add_calendar=self.add_calendar
        )
        self.columns_ = list(X.columns)
        self.model_ = self._build_estimator().fit(X, target)
        self.residuals_ = target.to_numpy() - self.model_.predict(X)
        return self

    def predict(self, horizon: int, alpha: float = 0.05) -> ForecastOutput:
        history = self.y_.copy()
        idx = future_index(history.index[-1], horizon, self.freq_)
        preds: list[float] = []
        for date in idx:
            X_next = _feature_row(
                history, date, self.columns_, self.lags, self.rolling, self.add_calendar
            )
            value = max(float(self.model_.predict(X_next)[0]), 0.0)
            preds.append(value)
            history.loc[date] = value

        mean = pd.Series(preds, index=idx, dtype=float)
        q_low, q_high = np.quantile(self.residuals_, [alpha / 2, 1 - alpha / 2])
        return ForecastOutput(
            mean=mean,
            lower=(mean + q_low).clip(lower=0.0),
            upper=(mean + q_high).clip(lower=0.0),
            model_name=self.name,
        )


class RandomForestModel(_RecursiveSklearnModel):
    name = "random_forest"

    def __init__(
        self,
        n_estimators: int = 300,
        max_depth: int | None = None,
        random_state: int = 42,
    ) -> None:
        self.n_estimators = n_estimators
        self.max_depth = max_depth
        self.random_state = random_state

    def _build_estimator(self):
        return RandomForestRegressor(
            n_estimators=self.n_estimators,
            max_depth=self.max_depth,
            random_state=self.random_state,
            n_jobs=-1,
        )


class GradientBoostingModel(_RecursiveSklearnModel):
    name = "gradient_boosting"

    def __init__(
        self,
        n_estimators: int = 300,
        learning_rate: float = 0.05,
        max_depth: int = 3,
        random_state: int = 42,
    ) -> None:
        self.n_estimators = n_estimators
        self.learning_rate = learning_rate
        self.max_depth = max_depth
        self.random_state = random_state

    def _build_estimator(self):
        return GradientBoostingRegressor(
            n_estimators=self.n_estimators,
            learning_rate=self.learning_rate,
            max_depth=self.max_depth,
            random_state=self.random_state,
        )
