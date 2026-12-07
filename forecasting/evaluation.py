"""Évaluation des prévisions : métriques, découpage temporel et sélection.

Règles imposées par le cahier des charges :
    - validation **chronologique** (jamais de split aléatoire) ;
    - métriques MAE, RMSE, MAPE et WAPE ;
    - sélection automatique du meilleur modèle par produit.
"""

from __future__ import annotations

from typing import Dict, Iterator, Tuple

import numpy as np
import pandas as pd

EPS = 1e-9
METRIC_KEYS = ("mae", "rmse", "mape", "wape")


def _align(y_true, y_pred) -> Tuple[np.ndarray, np.ndarray]:
    """Convertit et vérifie que les deux vecteurs ont la même taille."""
    true = np.asarray(y_true, dtype=float).ravel()
    pred = np.asarray(y_pred, dtype=float).ravel()
    if true.shape != pred.shape:
        raise ValueError(f"Dimensions incompatibles : {true.shape} vs {pred.shape}")
    return true, pred


def mae(y_true, y_pred) -> float:
    """Mean Absolute Error : erreur moyenne en unités de demande."""
    true, pred = _align(y_true, y_pred)
    return float(np.mean(np.abs(true - pred)))


def rmse(y_true, y_pred) -> float:
    """Root Mean Squared Error : pénalise davantage les grosses erreurs."""
    true, pred = _align(y_true, y_pred)
    return float(np.sqrt(np.mean((true - pred) ** 2)))


def mape(y_true, y_pred, epsilon: float = EPS) -> float:
    """Mean Absolute Percentage Error en %.

    Les points où la demande réelle est nulle sont ignorés (division par zéro).
    Retourne ``NaN`` si tous les points sont nuls : utiliser WAPE dans ce cas.
    """
    true, pred = _align(y_true, y_pred)
    mask = np.abs(true) > epsilon
    if not mask.any():
        return float("nan")
    return float(np.mean(np.abs((true[mask] - pred[mask]) / true[mask])) * 100.0)


def wape(y_true, y_pred, epsilon: float = EPS) -> float:
    """Weighted Absolute Percentage Error en % (robuste aux zéros).

    C'est la métrique principale du module : elle reste définie même quand
    une partie de la demande est nulle.
    """
    true, pred = _align(y_true, y_pred)
    denominator = float(np.sum(np.abs(true)))
    if denominator < epsilon:
        return float("nan")
    return float(np.sum(np.abs(true - pred)) / denominator * 100.0)


def evaluate_forecast(y_true, y_pred) -> Dict[str, float]:
    """Calcule les quatre métriques du cahier des charges."""
    return {
        "mae": mae(y_true, y_pred),
        "rmse": rmse(y_true, y_pred),
        "mape": mape(y_true, y_pred),
        "wape": wape(y_true, y_pred),
    }


def chronological_split(
    series: pd.Series, validation_size: int, test_size: int
) -> Tuple[pd.Series, pd.Series, pd.Series]:
    """Découpe la série en ``train | validation | test`` dans l'ordre du temps.

    Le passé sert à entraîner, le futur à valider puis à tester : aucune
    observation future ne peut fuiter dans l'entraînement.
    """
    if validation_size <= 0 or test_size <= 0:
        raise ValueError("validation_size et test_size doivent être > 0")

    total = len(series)
    if total <= validation_size + test_size + 1:
        raise ValueError(
            f"Série trop courte ({total}) pour "
            f"validation={validation_size} + test={test_size}"
        )

    train_end = total - validation_size - test_size
    validation_end = total - test_size
    return (
        series.iloc[:train_end],
        series.iloc[train_end:validation_end],
        series.iloc[validation_end:],
    )


def walk_forward_splits(
    series: pd.Series, n_splits: int = 3, horizon: int = 7, gap: int = 0
) -> Iterator[Tuple[pd.Series, pd.Series]]:
    """Validation glissante (fenêtre qui avance dans le temps).

    ``gap`` laisse un intervalle entre l'entraînement et la validation pour
    éviter les fuites liées aux variables décalées (features ML).
    """
    total = len(series)
    needed = horizon * n_splits + gap + 1
    if total < needed:
        raise ValueError(f"Série trop courte ({total}) pour n_splits={n_splits}")

    start = total - horizon * n_splits
    for fold in range(n_splits):
        train_end = start + fold * horizon
        validation_start = train_end + gap
        yield (
            series.iloc[:train_end],
            series.iloc[validation_start : validation_start + horizon],
        )


def select_best_model(
    results: pd.DataFrame, primary: str = "wape", tie_breaker: str = "mae"
) -> str:
    """Retourne le nom du meilleur modèle (plus petit score).

    ``results`` doit contenir une colonne ``model`` et les métriques.
    Les modèles en échec (métriques ``NaN``) sont ignorés.
    """
    if results.empty:
        raise ValueError("Aucun résultat de modèle")

    ranked = results.dropna(subset=[primary]).copy()
    if ranked.empty:
        ranked = results.dropna(subset=[tie_breaker]).copy()
    if ranked.empty:
        raise ValueError(f"Aucune métrique exploitable ({primary}/{tie_breaker})")

    ranked = ranked.sort_values([primary, tie_breaker], ascending=True)
    return str(ranked.iloc[0]["model"])
