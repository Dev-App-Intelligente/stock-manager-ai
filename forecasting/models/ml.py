from __future__ import annotations

import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor

from forecasting.data import future_index, infer_frequency
from forecasting.interval import quantile_interval
from forecasting.models.base import ForecastModel, ForecastOutput

DEFAULT_LAGS = (1, 2, 3, 7, 14, 28)
DEFAULT_ROLLING = (7, 14)


def _calendar_features(dates: pd.DatetimeIndex) -> pd.DataFrame:
    """Variables calendaires communes à tous les produits."""
    calendar = pd.DataFrame(index=dates)
    calendar["dayofweek"] = dates.day_of_week
    calendar["day"] = dates.day
    calendar["month"] = dates.month
    calendar["weekofyear"] = dates.isocalendar().week.to_numpy().astype(int)
    calendar["is_weekend"] = (dates.day_of_week >= 5).astype(int)
    return calendar


def build_supervised(
    y: pd.Series,
    exog: pd.DataFrame | None = None,
    lags: tuple[int, ...] = DEFAULT_LAGS,
    rolling: tuple[int, ...] = DEFAULT_ROLLING,
    add_calendar: bool = True,
) -> tuple[pd.DataFrame, pd.Series]:
    """Transforme une série en problème supervisé (X, y) sans fuite.

    Les lags et les fenêtres glissantes sont décalés d'au moins un pas pour
    que la cible ne soit jamais présente dans les variables explicatives.
    """
    frame = pd.DataFrame({"y": y.astype(float)})
    for lag in lags:
        frame[f"lag_{lag}"] = frame["y"].shift(lag)
    for window in rolling:
        frame[f"roll_mean_{window}"] = frame["y"].shift(1).rolling(window).mean()
        frame[f"roll_std_{window}"] = frame["y"].shift(1).rolling(window).std()

    if add_calendar:
        frame = frame.join(_calendar_features(pd.DatetimeIndex(frame.index)))

    if exog is not None and not exog.empty:
        frame = frame.join(exog.reindex(frame.index).fillna(0.0))

    frame = frame.dropna()
    if frame.empty:
        raise ValueError("Pas assez d'historique pour construire les features")
    return frame.drop(columns=["y"]), frame["y"]


def _feature_row(
    history: pd.Series,
    target_date,
    columns: list[str],
    lags: tuple[int, ...],
    rolling: tuple[int, ...],
    add_calendar: bool,
    exog_columns: tuple[str, ...] = (),
    exog_row: pd.Series | None = None,
) -> pd.DataFrame:
    """Construit une ligne de features pour une date future."""
    row: dict[str, float] = {}
    for lag in lags:
        row[f"lag_{lag}"] = float(history.iloc[-lag])
    for window in rolling:
        row[f"roll_mean_{window}"] = float(history.iloc[-window:].mean())
        row[f"roll_std_{window}"] = float(history.iloc[-window:].std())

    if add_calendar:
        calendar = _calendar_features(pd.DatetimeIndex([target_date])).iloc[0]
        row.update(calendar.to_dict())

    for column in exog_columns:
        # Les valeurs externes futures sont inconnues au moment de la
        # prévision : on les neutralise à 0 sauf si l'appelant les fournit.
        value = 0.0
        if exog_row is not None and column in exog_row.index:
            value = float(exog_row[column])
        row[column] = value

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

    def fit(
        self, y: pd.Series, exog: pd.DataFrame | None = None
    ) -> _RecursiveSklearnModel:
        # La série complète est conservée y compris les jours censurés (NaN de
        # ``drop_stockouts``) : les lags / fenêtres sont construits sur le
        # calendrier réel, pas sur un index compressé. Sinon « lag_1 »
        # signifierait « dernière observation » au lieu de « jour précédent »
        # dès qu'un stockout crée un trou, ce qui ferait fuiter ou fausserait
        # les variables. ``build_supervised`` supprime ensuite les lignes dont
        # la cible ou une variable est manquante.
        self.y_ = y.astype(float)
        self.freq_ = infer_frequency(self.y_.index)
        self.exog_columns_ = tuple(exog.columns) if exog is not None else ()
        features, target = build_supervised(
            self.y_,
            exog=exog,
            lags=self.lags,
            rolling=self.rolling,
            add_calendar=self.add_calendar,
        )
        self.columns_ = list(features.columns)
        self.model_ = self._build_estimator().fit(features, target)
        self.residuals_ = target.to_numpy() - self.model_.predict(features)
        return self

    def predict(
        self,
        horizon: int,
        alpha: float = 0.05,
        future_exog: pd.DataFrame | None = None,
    ) -> ForecastOutput:
        history = self.y_.copy().fillna(0.0)  # jour censuré = demande nulle pour la fenêtre
        index = future_index(history.index[-1], horizon, self.freq_)
        predictions: list[float] = []

        for date in index:
            exog_row = None
            if future_exog is not None and date in future_exog.index:
                exog_row = future_exog.loc[date]
            features = _feature_row(
                history=history,
                target_date=date,
                columns=self.columns_,
                lags=self.lags,
                rolling=self.rolling,
                add_calendar=self.add_calendar,
                exog_columns=self.exog_columns_,
                exog_row=exog_row,
            )
            value = max(float(self.model_.predict(features)[0]), 0.0)
            predictions.append(value)
            history.loc[date] = value

        mean = pd.Series(predictions, index=index, dtype=float)
        lower, upper = quantile_interval(mean, self.residuals_, alpha)
        return ForecastOutput(
            mean=mean,
            lower=lower,
            upper=upper,
            model_name=self.name,
        )


class RandomForestModel(_RecursiveSklearnModel):
    name = "random_forest"

    def __init__(
        self,
        n_estimators: int = 200,
        max_depth: int | None = None,
        min_samples_leaf: int = 3,
        random_state: int = 42,
    ) -> None:
        # Régularisation : feuilles d'au moins 3 observations et 200 arbres
        # suffisent pour la demande journalière, limitent l'overfitting et
        # gardent des modèles compacts. ``n_jobs=1`` évite la surcharge CPU
        # lorsque plusieurs produits sont entraînés en parallèle.
        self.n_estimators = n_estimators
        self.max_depth = max_depth
        self.min_samples_leaf = min_samples_leaf
        self.random_state = random_state

    def _build_estimator(self):
        return RandomForestRegressor(
            n_estimators=self.n_estimators,
            max_depth=self.max_depth,
            min_samples_leaf=self.min_samples_leaf,
            random_state=self.random_state,
            n_jobs=1,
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
