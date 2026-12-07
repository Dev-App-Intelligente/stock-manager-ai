# S1 — Plan d'implémentation M3 (Demand Forecasting)

> ⚠️ **Plan initial.** L'arborescence a été simplifiée lors du refactor
> (`config.py` et `utils.py` supprimés, `results/` ajouté). Voir
> **`README.md`** pour la structure effective du dépôt.

> **Projet 09 — Assistant intelligent de gestion des stocks**
> **Membre 3 — MOUSSA LAACHIRI Alae**
> Module : Demand Forecasting & Predictive Analytics · Time Series · ML · Évaluation · Prévisions
> Semaine 1 : contrats API · format de données · branche `feature/forecasting`

---

## Sommaire

1. [Arborescence cible](#1-arborescence-cible)
2. [Contrat de données](#2-contrat-de-données)
3. [Contrat API](#3-contrat-api-m3--m5)
4. [Signatures de fonctions](#4-signatures-de-fonctions)
5. [Squelettes de code](#5-squelettes-de-code)
6. [Branche `feature/forecasting`](#6-branche-featureforecasting)
7. [Checklist S1](#7-checklist-s1)

---

## 1. Arborescence cible

```text
smart-inventory-assistant/
├── forecasting/
│   ├── __init__.py
│   ├── config.py           # TrainingConfig / chemins / hyperparamètres
│   ├── utils.py            # fréquence, index futur, normalisation de série
│   ├── evaluation.py       # MAE, RMSE, MAPE, WAPE + splits chrono
│   ├── baseline.py         # Naïve, Seasonal Naïve, SMA, EMA
│   ├── models/
│   │   ├── __init__.py
│   │   ├── base.py         # ForecastOutput + interface ForecastModel
│   │   ├── statistical.py  # Exponential Smoothing, SARIMA
│   │   └── ml.py           # Random Forest, Gradient Boosting
│   ├── train.py            # entraînement + comparaison + sélection + save
│   ├── predict.py          # service de prévision (appelé par l'API)
│   └── registry.py         # (optionnel) chargement/listing des modèles
├── backend/app/schemas/forecast.py    # contrats Pydantic
├── backend/app/api/forecasts.py       # routers (contrat, implémentation M5)
├── notebooks/03_model_comparison.ipynb
└── tests/unit/test_evaluation.py
```

---

## 2. Contrat de données

### 2.1 Entrée — ce que M2 livre à M3

Format canonique `demand_series` (une ligne par produit/date) :

| Colonne | Type | Requis | Règle |
|---|---|---|---|
| `product_id` | str | ✅ | identifiant stable |
| `date` | datetime64 | ✅ | ISO, timezone **naïve**, triée |
| `demand` | float | ✅ | ≥ 0, **0 = pas de vente** (pas forcément pas de demande) |
| `promo` | 0/1 | ❌ | variable externe (F10) |
| `is_holiday` | 0/1 | ❌ | variable externe (F10) |
| `stockout_flag` | 0/1 | ❌ | **demande censurée** : 1 = rupture ce jour-là |

**Règles de validation (à faire respecter par M2) :**

- pas de doublons `(product_id, date)` ;
- fréquence régulière (`D`, `W`, `MS`) sans trou (réindexation + `0` ou `ffill` selon métier) ;
- historique ≥ **1 an** recommandé (saisonnalité) ;
- granularité d'entrée = journalière, agrégation faite dans M3 selon l'horizon.

### 2.2 Sortie — table `prévisions` imposée par le CDC

| Colonne | Type | Description |
|---|---|---|
| `id_produit` | str | FK produit |
| `date_prevue` | date | date future |
| `quantite_prevue` | float | prévision (≥ 0) |
| `borne_inf` | float | IC bas |
| `borne_sup` | float | IC haut |
| `modele` | str | ex. `sarima`, `random_forest` |
| `date_calcul` | datetime | horodatage de génération |

### 2.3 Contrat de métriques

```json
{
  "id_produit": "P001",
  "modele": "sarima",
  "mae": 3.12,
  "rmse": 4.55,
  "mape": 11.4,
  "wape": 9.8,
  "n_train": 365,
  "n_test": 30,
  "trained_at": "2026-12-06T10:00:00"
}
```

> ⚠️ `mape` peut être `null` (demande nulle) → **toujours** fournir `wape`.

---

## 3. Contrat API (M3 ↔ M5)

| Méthode | Endpoint | Request | Response |
|---|---|---|---|
| POST | `/api/forecasts/generate` | `ForecastGenerateRequest` | `ForecastGenerateResponse` |
| GET | `/api/forecasts/metrics` | `?product_id=` | `list[ForecastMetrics]` |
| GET | `/api/forecasts/{product_id}` | `?horizon=30` | `ProductForecast` |

> Dans FastAPI, déclarer `/metrics` **avant** `/{product_id}`.

---

## 4. Signatures de fonctions

| Fichier | Signature | Rôle |
|---|---|---|
| `evaluation.py` | `mae(y_true, y_pred) -> float` | MAE |
| | `rmse(y_true, y_pred) -> float` | RMSE |
| | `mape(y_true, y_pred, epsilon=1e-9) -> float` | MAPE (ignore les zéros) |
| | `wape(y_true, y_pred) -> float` | WAPE (métrique principale) |
| | `evaluate_forecast(y_true, y_pred) -> dict` | les 4 métriques |
| | `chronological_split(series, val_size, test_size) -> (train, val, test)` | split temporel |
| | `walk_forward_splits(series, n_splits, horizon, gap=0)` | validation glissante |
| | `select_best_model(results, primary="wape", tie_breaker="mae") -> str` | sélection auto (F8) |
| `baseline.py` | `NaiveModel.fit(y)` / `.predict(horizon)` | référence |
| | `SeasonalNaiveModel(season_length).predict(...)` | référence saisonnière |
| | `MovingAverageModel(window, kind="sma"\|"ema")` | MA / EMA |
| `models/base.py` | `ForecastModel.fit(y)` / `.predict(horizon, alpha=0.05)` | interface commune |
| `models/statistical.py` | `ExponentialSmoothingModel(...)` / `SarimaModel(order, seasonal_order)` | statsmodels |
| `models/ml.py` | `build_supervised(y, lags, rolling)` / `RandomForestModel` / `GradientBoostingModel` | ML + features |
| `train.py` | `build_candidates(y, cfg) -> dict[str, ForecastModel]` | candidats |
| | `train_product(series, cfg) -> TrainingResult` | 1 produit |
| | `train_all(demand_df, cfg) -> pd.DataFrame` | lot (performance) |
| | `save_model(model, metadata, out_dir)` | persistance (F11) |
| `predict.py` | `ForecastService(registry_dir).generate(product_id, horizon)` | service |
| | `.generate_batch(product_ids, horizon)` | lot |
| | `.cumulative_demand(product_id, lead_time)` | aide M4 (F13) |

---

## 5. Squelettes de code

### `forecasting/utils.py`

```python
from __future__ import annotations

from typing import Optional

import pandas as pd

VALID_FREQS = {"D", "W", "MS"}


def infer_frequency(index: pd.DatetimeIndex, default: str = "D") -> str:
    """Déduit la fréquence d'une série (fallback: journalier)."""
    if len(index) < 3:
        return default
    freq = pd.infer_freq(pd.DatetimeIndex(index))
    return freq or default


def future_index(last_date, horizon: int, freq: str = "D") -> pd.DatetimeIndex:
    """Construit l'index des `horizon` dates futures après `last_date`."""
    offset = pd.tseries.frequencies.to_offset(freq)
    start = pd.Timestamp(last_date) + offset
    return pd.date_range(start=start, periods=horizon, freq=offset)


def as_series(
    df: pd.DataFrame,
    product_id: Optional[str] = None,
    date_col: str = "date",
    value_col: str = "demand",
    freq: str = "D",
) -> pd.Series:
    """Extrait une série temporelle propre pour un produit.

    Contrat d'entrée : colonnes `product_id`, `date`, `demand`.
    """
    data = df
    if product_id is not None:
        data = data[data["product_id"] == product_id]

    series = (
        data[[date_col, value_col]]
        .assign(**{date_col: lambda d: pd.to_datetime(d[date_col])})
        .drop_duplicates(subset=[date_col], keep="last")
        .sort_values(date_col)
        .set_index(date_col)[value_col]
        .astype(float)
    )
    if series.empty:
        raise ValueError(f"Série vide pour product_id={product_id!r}")

    # Réindexation pour combler les trous (0 = aucune demande ce jour-là)
    series = series.asfreq(freq).fillna(0.0)
    series.index.name = "date"
    return series


def clip_non_negative(series: pd.Series) -> pd.Series:
    return series.clip(lower=0.0)
```

### `forecasting/evaluation.py`

```python
from __future__ import annotations

from typing import Dict, Iterator, Tuple

import numpy as np
import pandas as pd

EPS = 1e-9
METRIC_KEYS = ("mae", "rmse", "mape", "wape")


def _to_numpy(x) -> np.ndarray:
    return np.asarray(x, dtype=float).ravel()


def _align(y_true, y_pred) -> Tuple[np.ndarray, np.ndarray]:
    t, p = _to_numpy(y_true), _to_numpy(y_pred)
    if t.shape != p.shape:
        raise ValueError(f"Dimensions incompatibles: {t.shape} vs {p.shape}")
    return t, p


def mae(y_true, y_pred) -> float:
    t, p = _align(y_true, y_pred)
    return float(np.mean(np.abs(t - p)))


def rmse(y_true, y_pred) -> float:
    t, p = _align(y_true, y_pred)
    return float(np.sqrt(np.mean((t - p) ** 2)))


def mape(y_true, y_pred, epsilon: float = EPS) -> float:
    """MAPE en %. Les points où y_true == 0 sont ignorés.

    Retourne NaN si tous les points sont nuls (utiliser WAPE dans ce cas).
    """
    t, p = _align(y_true, y_pred)
    mask = np.abs(t) > epsilon
    if not mask.any():
        return float("nan")
    return float(np.mean(np.abs((t[mask] - p[mask]) / t[mask])) * 100.0)


def wape(y_true, y_pred, epsilon: float = EPS) -> float:
    """Weighted Absolute Percentage Error en % (robuste aux zéros)."""
    t, p = _align(y_true, y_pred)
    denom = float(np.sum(np.abs(t)))
    if denom < epsilon:
        return float("nan")
    return float(np.sum(np.abs(t - p)) / denom * 100.0)


def evaluate_forecast(y_true, y_pred) -> Dict[str, float]:
    return {
        "mae": mae(y_true, y_pred),
        "rmse": rmse(y_true, y_pred),
        "mape": mape(y_true, y_pred),
        "wape": wape(y_true, y_pred),
    }


def chronological_split(
    series: pd.Series, validation_size: int, test_size: int
) -> Tuple[pd.Series, pd.Series, pd.Series]:
    """Split temporel strict : train | validation | test (jamais aléatoire)."""
    if validation_size <= 0 or test_size <= 0:
        raise ValueError("validation_size et test_size doivent être > 0")
    n = len(series)
    if n <= validation_size + test_size + 1:
        raise ValueError(
            f"Série trop courte ({n}) pour val={validation_size} + test={test_size}"
        )
    train_end = n - validation_size - test_size
    val_end = n - test_size
    return series.iloc[:train_end], series.iloc[train_end:val_end], series.iloc[val_end:]


def walk_forward_splits(
    series: pd.Series, n_splits: int = 3, horizon: int = 7, gap: int = 0
) -> Iterator[Tuple[pd.Series, pd.Series]]:
    """Validation glissante (le `gap` évite la fuite sur les features ML)."""
    n = len(series)
    needed = horizon * n_splits + gap + 1
    if n < needed:
        raise ValueError(f"Série trop courte ({n}) pour n_splits={n_splits}")
    start = n - horizon * n_splits
    for i in range(n_splits):
        train_end = start + i * horizon
        val_start = train_end + gap
        yield series.iloc[:train_end], series.iloc[val_start : val_start + horizon]


def select_best_model(
    results: pd.DataFrame, primary: str = "wape", tie_breaker: str = "mae"
) -> str:
    """Sélectionne le modèle au meilleur score (WAPE puis MAE)."""
    if results.empty:
        raise ValueError("Aucun résultat de modèle")
    ranked = results.dropna(subset=[primary]).copy()
    if ranked.empty:
        ranked = results.dropna(subset=[tie_breaker]).copy()
    if ranked.empty:
        raise ValueError(f"Aucune métrique exploitable ({primary}/{tie_breaker})")
    ranked = ranked.sort_values([primary, tie_breaker], ascending=True)
    return str(ranked.iloc[0]["model"])
```

### `forecasting/models/base.py`

```python
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

import pandas as pd


@dataclass
class ForecastOutput:
    """Sortie commune à tous les modèles de prévision."""

    mean: pd.Series
    lower: Optional[pd.Series] = None
    upper: Optional[pd.Series] = None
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
    """Interface commune (permet d'ajouter de nouveaux modèles — évolutivité)."""

    name: str = "base"

    @classmethod
    def supports(cls, y: pd.Series) -> bool:
        """Le modèle est-il applicable à cette série ?"""
        return len(y.dropna()) >= 10

    @abstractmethod
    def fit(self, y: pd.Series) -> "ForecastModel":
        ...

    @abstractmethod
    def predict(self, horizon: int, alpha: float = 0.05) -> ForecastOutput:
        """alpha = risque de l'intervalle de confiance (0.05 => IC 95 %)."""
        ...
```

### `forecasting/baseline.py`

```python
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
```

### `forecasting/models/statistical.py`

```python
from __future__ import annotations

import pandas as pd
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from statsmodels.tsa.statespace.sarimax import SARIMAX

from forecasting.models.base import ForecastModel, ForecastOutput
from forecasting.utils import infer_frequency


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
        self.model_ = ExponentialSmoothing(
            self.y_,
            trend=self.trend,
            seasonal=self.seasonal if len(self.y_) >= 2 * self.seasonal_periods else None,
            seasonal_periods=self.seasonal_periods,
            damped_trend=self.damped_trend,
        ).fit(optimized=True)
        return self

    def predict(self, horizon: int, alpha: float = 0.05) -> ForecastOutput:
        fc = self.model_.get_forecast(horizon)
        ci = fc.conf_int(alpha=alpha)
        return ForecastOutput(
            mean=fc.predicted_mean,
            lower=ci.iloc[:, 0],
            upper=ci.iloc[:, 1],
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
```

### `forecasting/models/ml.py`

```python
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
    cal["dayofweek"] = dates.dayofweek
    cal["day"] = dates.day
    cal["month"] = dates.month
    cal["weekofyear"] = dates.isocalendar().week.to_numpy().astype(int)
    cal["is_weekend"] = (dates.dayofweek >= 5).astype(int)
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

    def __init__(self, n_estimators: int = 300, max_depth: int | None = None,
                 random_state: int = 42) -> None:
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

    def __init__(self, n_estimators: int = 300, learning_rate: float = 0.05,
                 max_depth: int = 3, random_state: int = 42) -> None:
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
```

### `forecasting/config.py`

```python
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class TrainingConfig:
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
```

### `forecasting/train.py`

```python
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import pandas as pd

from forecasting import evaluation
from forecasting.baseline import (
    MovingAverageModel,
    NaiveModel,
    SeasonalNaiveModel,
)
from forecasting.config import TrainingConfig
from forecasting.models.base import ForecastModel
from forecasting.models.ml import GradientBoostingModel, RandomForestModel
from forecasting.models.statistical import ExponentialSmoothingModel, SarimaModel
from forecasting.utils import as_series


@dataclass
class TrainingResult:
    product_id: str
    model_name: str
    validation: dict[str, float]
    test: dict[str, float]
    n_train: int
    n_test: int
    metadata: dict[str, Any]


def build_candidates(y: pd.Series, cfg: TrainingConfig) -> dict[str, ForecastModel]:
    candidates: dict[str, ForecastModel] = {
        "naive": NaiveModel(),
        "seasonal_naive": SeasonalNaiveModel(cfg.season_length),
        f"sma_{cfg.ma_window}": MovingAverageModel(cfg.ma_window, "sma"),
        f"ema_{cfg.ma_window}": MovingAverageModel(cfg.ma_window, "ema"),
        "exp_smoothing": ExponentialSmoothingModel(seasonal_periods=cfg.season_length),
        "sarima": SarimaModel(seasonal_order=(0, 1, 1, cfg.season_length)),
        "random_forest": RandomForestModel(random_state=cfg.random_state),
        "gradient_boosting": GradientBoostingModel(random_state=cfg.random_state),
    }
    return {name: model for name, model in candidates.items() if model.supports(y)}


def _fit_predict_metrics(
    model: ForecastModel, train: pd.Series, truth: pd.Series, alpha: float
) -> dict[str, float]:
    model.fit(train)
    output = model.predict(len(truth), alpha=alpha)
    return evaluation.evaluate_forecast(truth.to_numpy(), output.mean.to_numpy())


def train_product(series: pd.Series, cfg: TrainingConfig) -> TrainingResult:
    """Entraîne, compare et sélectionne le meilleur modèle pour 1 produit."""
    y = series.astype(float).dropna()
    train, val, test = evaluation.chronological_split(
        y, cfg.validation_size, cfg.test_size
    )

    rows: list[dict[str, Any]] = []
    fitted: dict[str, ForecastModel] = {}
    for name, model in build_candidates(y, cfg).items():
        try:
            metrics = _fit_predict_metrics(model, train, val, cfg.alpha)
            rows.append({"model": name, **metrics})
            fitted[name] = model
        except Exception as exc:  # un modèle peut échouer sur une série courte
            rows.append({"model": name, "mae": None, "rmse": None,
                         "mape": None, "wape": None, "error": str(exc)})

    results = pd.DataFrame(rows)
    best_name = evaluation.select_best_model(
        results, cfg.primary_metric, cfg.tie_breaker
    )
    if best_name not in fitted:
        raise RuntimeError(f"Modèle sélectionné non entraîné : {best_name}")

    best_model = fitted[best_name]
    test_metrics = _fit_predict_metrics(best_model, pd.concat([train, val]), test, cfg.alpha)

    # Réentraînement final sur tout l'historique
    final_model = build_candidates(y, cfg)[best_name]
    final_model.fit(y)

    metadata = {
        "product_id": str(series.name) if series.name is not None else None,
        "model": best_name,
        "freq": cfg.freq,
        "season_length": cfg.season_length,
        "alpha": cfg.alpha,
        "trained_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
        "n_obs": int(len(y)),
        "validation_size": cfg.validation_size,
        "test_size": cfg.test_size,
        "validation_metrics": results.set_index("model")[list(evaluation.METRIC_KEYS)]
        .dropna(how="all")
        .to_dict(orient="index"),
        "test_metrics": test_metrics,
        "config": asdict(cfg),
    }
    save_model(final_model, metadata, cfg.artifacts_dir / str(metadata["product_id"]))
    return TrainingResult(
        product_id=str(metadata["product_id"]),
        model_name=best_name,
        validation=results.set_index("model").loc[best_name, list(evaluation.METRIC_KEYS)].to_dict(),
        test=test_metrics,
        n_train=int(len(train)),
        n_test=int(len(test)),
        metadata=metadata,
    )


def save_model(model: ForecastModel, metadata: dict[str, Any], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": model, "metadata": metadata}, out_dir / "model.joblib")
    (out_dir / "metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )


def train_all(demand_df: pd.DataFrame, cfg: TrainingConfig) -> pd.DataFrame:
    """Traitement par lots de tout le catalogue (performance — CDC §4)."""
    product_ids = sorted(demand_df["product_id"].unique())
    summaries: list[dict[str, Any]] = []
    for product_id in product_ids:
        try:
            series = as_series(demand_df, product_id=str(product_id), freq=cfg.freq)
            series.name = str(product_id)
            result = train_product(series, cfg)
            summaries.append({
                "product_id": result.product_id,
                "model": result.model_name,
                "status": "ok",
                **{f"test_{k}": v for k, v in result.test.items()},
            })
        except Exception as exc:
            summaries.append({"product_id": str(product_id), "status": "error",
                              "error": str(exc)})
    return pd.DataFrame(summaries)
```

### `forecasting/predict.py`

```python
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

import joblib
import pandas as pd


class ForecastService:
    """Service de prévision réutilisable par l'API (M3.9)."""

    def __init__(self, registry_dir: str | Path) -> None:
        self.registry_dir = Path(registry_dir)

    # ---------- chargement ----------
    def list_products(self) -> list[str]:
        if not self.registry_dir.exists():
            return []
        return sorted(
            p.name for p in self.registry_dir.iterdir()
            if p.is_dir() and (p / "model.joblib").exists()
        )

    def _load(self, product_id: str) -> tuple[object, dict]:
        path = self.registry_dir / str(product_id) / "model.joblib"
        if not path.exists():
            raise FileNotFoundError(f"Modèle introuvable pour {product_id!r}")
        payload = joblib.load(path)
        return payload["model"], payload["metadata"]

    # ---------- génération ----------
    def generate(
        self,
        product_id: str,
        horizon: int = 30,
        alpha: float | None = None,
    ) -> pd.DataFrame:
        """Retourne un DataFrame au format exact de la table `prévisions`."""
        model, metadata = self._load(product_id)
        alpha = alpha if alpha is not None else float(metadata.get("alpha", 0.05))
        output = model.predict(horizon, alpha=alpha)

        mean = output.mean.clip(lower=0.0)
        lower = output.lower.clip(lower=0.0) if output.lower is not None else None
        upper = output.upper.clip(lower=0.0) if output.upper is not None else None
        computed_at = datetime.now(timezone.utc).replace(tzinfo=None)

        return pd.DataFrame({
            "id_produit": str(product_id),
            "date_prevue": mean.index,
            "quantite_prevue": mean.to_numpy(),
            "borne_inf": lower.to_numpy() if lower is not None else None,
            "borne_sup": upper.to_numpy() if upper is not None else None,
            "modele": output.model_name,
            "date_calcul": computed_at,
        })

    def generate_batch(
        self,
        product_ids: Iterable[str] | None = None,
        horizon: int = 30,
        alpha: float | None = None,
    ) -> tuple[pd.DataFrame, list[dict]]:
        """Génère les prévisions de tout le catalogue ; retourne (data, erreurs)."""
        ids = list(product_ids) if product_ids is not None else self.list_products()
        frames: list[pd.DataFrame] = []
        errors: list[dict] = []
        for product_id in ids:
            try:
                frames.append(self.generate(product_id, horizon=horizon, alpha=alpha))
            except Exception as exc:
                errors.append({"product_id": str(product_id), "error": str(exc)})
        data = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
        return data, errors

    # ---------- aide M4 (F13) ----------
    def cumulative_demand(self, product_id: str, lead_time: int) -> float:
        """Demande cumulée sur le délai de livraison (stock de sécurité / ROP)."""
        forecasts = self.generate(product_id, horizon=lead_time)
        return float(forecasts["quantite_prevue"].sum())
```

### `backend/app/schemas/forecast.py`

```python
from __future__ import annotations

from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field


class ForecastGenerateRequest(BaseModel):
    product_ids: Optional[list[str]] = Field(
        default=None, description="None = tout le catalogue"
    )
    horizon: int = Field(default=30, ge=1, le=365)
    freq: Literal["D", "W", "MS"] = "D"
    alpha: float = Field(default=0.05, gt=0.0, lt=1.0)
    force_retrain: bool = False


class ForecastPoint(BaseModel):
    date_prevue: date
    quantite_prevue: float = Field(ge=0.0)
    borne_inf: Optional[float] = None
    borne_sup: Optional[float] = None


class ProductForecast(BaseModel):
    id_produit: str
    modele: str
    date_calcul: datetime
    points: list[ForecastPoint]


class ForecastGenerateResponse(BaseModel):
    generated_at: datetime
    horizon: int
    forecasts: list[ProductForecast]
    errors: list[dict] = Field(default_factory=list)


class ForecastMetrics(BaseModel):
    id_produit: str
    modele: str
    mae: float
    rmse: float
    mape: Optional[float] = None
    wape: float
    n_train: int
    n_test: int
    trained_at: datetime
```

### `backend/app/api/forecasts.py`

```python
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from backend.app.schemas.forecast import (
    ForecastGenerateRequest,
    ForecastGenerateResponse,
    ForecastMetrics,
    ProductForecast,
)

router = APIRouter(prefix="/api/forecasts", tags=["forecasts"])


@router.post("/generate", response_model=ForecastGenerateResponse)
def generate_forecasts(payload: ForecastGenerateRequest) -> ForecastGenerateResponse:
    # TODO M5 : injecter ForecastService + persister dans la table `prévisions`.
    raise HTTPException(status_code=501, detail="Implémentation M5")


@router.get("/metrics", response_model=list[ForecastMetrics])
def get_forecast_metrics(
    product_id: str | None = Query(default=None),
) -> list[ForecastMetrics]:
    raise HTTPException(status_code=501, detail="Implémentation M5")


# IMPORTANT : cette route doit être déclarée APRÈS /metrics
@router.get("/{product_id}", response_model=ProductForecast)
def get_product_forecast(
    product_id: str,
    horizon: int = Query(default=30, ge=1, le=365),
) -> ProductForecast:
    raise HTTPException(status_code=501, detail="Implémentation M5")
```

### `tests/unit/test_evaluation.py`

```python
import pandas as pd
import pytest

from forecasting import evaluation


def test_mae_and_rmse():
    assert evaluation.mae([1, 2, 3], [1, 2, 4]) == pytest.approx(1 / 3)
    assert evaluation.rmse([0, 0], [3, 4]) == pytest.approx((12.5) ** 0.5)


def test_wape_robust_to_zeros():
    assert evaluation.wape([0, 0, 10], [1, 1, 10]) == pytest.approx(20.0)


def test_mape_ignores_zero_targets():
    assert evaluation.mape([0, 100], [10, 110]) == pytest.approx(10.0)


def test_mape_all_zeros_returns_nan():
    import math
    assert math.isnan(evaluation.mape([0, 0], [1, 1]))


def test_chronological_split_order():
    series = pd.Series(range(10), index=pd.date_range("2024-01-01", periods=10))
    train, val, test = evaluation.chronological_split(series, 3, 2)
    assert list(train.index) < list(val.index) < list(test.index)
    assert len(train) == 5 and len(val) == 3 and len(test) == 2


def test_walk_forward_no_future_leakage():
    series = pd.Series(range(30), index=pd.date_range("2024-01-01", periods=30))
    for train, val in evaluation.walk_forward_splits(series, n_splits=2, horizon=5):
        assert train.index.max() < val.index.min()
```

---

## 6. Branche `feature/forecasting`

```bash
# depuis le dossier Projects
mkdir -p smart-inventory-assistant && cd smart-inventory-assistant
git init -b main

# arborescence + fichiers ci-dessus, puis :
git add .
git commit -m "chore: initialisation du dépôt et contrats M3 (S1)"

git switch -c develop
git switch -c feature/forecasting

# travail M3...
git add .
git commit -m "feat(forecasting): contrats API + format de données + squelettes des modèles"
```

Flux ensuite : `feature/forecasting` → PR → `develop` → `main`.

---

## 7. Checklist S1

Critères J1 + J3 partiels :

- [ ] Dépôt `main` / `develop` / `feature/forecasting` créé
- [ ] Contrat de données M2→M3 validé par l'équipe (`product_id`, `date`, `demand`)
- [ ] Format de sortie aligné sur la table `prévisions`
- [ ] Schémas Pydantic `forecast.py` figés
- [ ] Contrat des 3 endpoints M3 validé avec M5
- [ ] Squelettes `evaluation.py`, `baseline.py`, `train.py`, `predict.py` en place
- [ ] Tests unitaires des métriques qui passent (`pytest tests/unit`)
- [ ] `requirements.txt` : `pandas`, `numpy`, `scikit-learn`, `statsmodels`, `joblib`, `pydantic`, `pytest`

---

## 8. Points d'attention

1. **Ordre des routes FastAPI** : `/metrics` avant `/{product_id}`, sinon `metrics` est capturé comme `product_id`.
2. **Split chronologique obligatoire** : jamais de `train_test_split` aléatoire (CDC §6.4).
3. **MAPE** : retourne `NaN` quand la demande est nulle → utiliser `WAPE` comme métrique principale.
4. **Sortie** : toujours au format exact de la table `prévisions` (`id_produit`, `date_prevue`, `quantite_prevue`, `borne_inf`, `borne_sup`, `modele`, `date_calcul`).
5. **Traitement par lots** pour respecter la contrainte de performance (tout le catalogue).
