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
