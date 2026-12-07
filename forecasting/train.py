"""Entraînement, comparaison et sélection des modèles de prévision (M3.2 → M3.8).

Pipeline pour un produit :
    1. découpage chronologique train / validation / test ;
    2. entraînement de tous les modèles candidats ;
    3. évaluation sur la validation (MAE, RMSE, MAPE, WAPE) ;
    4. sélection du meilleur modèle (WAPE puis MAE) ;
    5. évaluation finale sur le test ;
    6. réentraînement sur tout l'historique ;
    7. sauvegarde du modèle et des métriques.

``train_all`` applique ce pipeline à tout le catalogue et persiste les
résultats dans ``results/metrics.csv`` et ``results/model_comparison.csv``.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import pandas as pd

from forecasting import evaluation
from forecasting.baseline import MovingAverageModel, NaiveModel, SeasonalNaiveModel
from forecasting.data import prepare_series
from forecasting.models.base import ForecastModel
from forecasting.models.ml import GradientBoostingModel, RandomForestModel
from forecasting.models.statistical import ExponentialSmoothingModel, SarimaModel


@dataclass
class TrainConfig:
    """Paramètres d'entraînement regroupés en un seul endroit."""

    freq: str = "D"
    season_length: int = 7
    validation_size: int = 30
    test_size: int = 30
    ma_window: int = 7
    alpha: float = 0.05
    random_state: int = 42
    primary_metric: str = "wape"
    tie_breaker: str = "mae"
    artifacts_dir: Path = Path("artifacts/forecasting")
    results_dir: Path = Path("results")


@dataclass
class TrainingResult:
    """Résultat complet de l'entraînement d'un produit."""

    product_id: str
    model: str
    validation: dict[str, float]
    test: dict[str, float]
    n_train: int
    n_test: int
    comparison: pd.DataFrame
    metadata: dict[str, Any]

    def summary_row(self) -> dict[str, Any]:
        """Ligne de synthèse pour ``results/metrics.csv``."""
        return {
            "product_id": self.product_id,
            "model": self.model,
            "status": "ok",
            "n_train": self.n_train,
            "n_test": self.n_test,
            **{f"test_{key}": value for key, value in self.test.items()},
        }


@dataclass
class TrainingReport:
    """Résultat de ``train_all`` : une synthèse et le détail par modèle."""

    summary: pd.DataFrame
    comparison: pd.DataFrame


def build_candidates(y: pd.Series, config: TrainConfig) -> dict[str, ForecastModel]:
    """Construit les modèles candidats applicables à la série.

    Chaque modèle déclare sa propre condition ``supports`` : les modèles qui
    ne peuvent pas s'entraîner sur une série trop courte sont écartés.
    """
    candidates: dict[str, ForecastModel] = {
        "naive": NaiveModel(),
        "seasonal_naive": SeasonalNaiveModel(config.season_length),
        f"sma_{config.ma_window}": MovingAverageModel(config.ma_window, "sma"),
        f"ema_{config.ma_window}": MovingAverageModel(config.ma_window, "ema"),
        "exp_smoothing": ExponentialSmoothingModel(
            seasonal_periods=config.season_length
        ),
        "sarima": SarimaModel(seasonal_order=(0, 1, 1, config.season_length)),
        "random_forest": RandomForestModel(random_state=config.random_state),
        "gradient_boosting": GradientBoostingModel(random_state=config.random_state),
    }
    return {
        name: model for name, model in candidates.items() if model.supports(y)
    }


def _score(
    model: ForecastModel, train: pd.Series, truth: pd.Series, alpha: float
) -> dict[str, float]:
    """Entraîne un modèle puis l'évalue sur des données postérieures."""
    model.fit(train)
    predictions = model.predict(len(truth), alpha=alpha).mean
    return evaluation.evaluate_forecast(truth.to_numpy(), predictions.to_numpy())


def train_product(series: pd.Series, config: TrainConfig | None = None) -> TrainingResult:
    """Entraîne, compare et sélectionne le meilleur modèle pour un produit."""
    config = config or TrainConfig()
    y = series.astype(float).dropna()

    train, validation, test = evaluation.chronological_split(
        y, config.validation_size, config.test_size
    )

    # 1) Comparaison des candidats sur la validation.
    rows: list[dict[str, Any]] = []
    fitted: dict[str, ForecastModel] = {}
    for name, model in build_candidates(y, config).items():
        try:
            scores = _score(model, train, validation, config.alpha)
            rows.append({"model": name, **scores})
            fitted[name] = model
        except Exception as exc:
            # Un modèle peut échouer (série courte, convergence) : on le note
            # en échec sans interrompre les autres.
            rows.append(
                {
                    "model": name,
                    "mae": None,
                    "rmse": None,
                    "mape": None,
                    "wape": None,
                    "error": str(exc),
                }
            )

    comparison = pd.DataFrame(rows)
    best = evaluation.select_best_model(
        comparison,
        primary=config.primary_metric,
        tie_breaker=config.tie_breaker,
    )
    if best not in fitted:
        raise RuntimeError(f"Modèle sélectionné non entraîné : {best}")

    # 2) Évaluation finale sur le jeu de test (train + validation).
    best_model = fitted[best]
    test_scores = _score(best_model, pd.concat([train, validation]), test, config.alpha)

    # 3) Modèle final réentraîné sur tout l'historique.
    best_model.fit(y)

    validation_scores = (
        comparison.set_index("model").loc[best, list(evaluation.METRIC_KEYS)].to_dict()
    )

    product_id = str(series.name) if series.name is not None else ""
    metadata = {
        "product_id": product_id,
        "model": best,
        "freq": config.freq,
        "season_length": config.season_length,
        "alpha": config.alpha,
        "trained_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
        "n_obs": int(len(y)),
        "n_train": int(len(train)),
        "n_test": int(len(test)),
        "validation_metrics": comparison.set_index("model")[
            list(evaluation.METRIC_KEYS)
        ]
        .dropna(how="all")
        .to_dict(orient="index"),
        "test_metrics": test_scores,
        "config": asdict(config),
    }
    save_model(best_model, metadata, config.artifacts_dir / product_id)

    return TrainingResult(
        product_id=product_id,
        model=best,
        validation=validation_scores,
        test=test_scores,
        n_train=int(len(train)),
        n_test=int(len(test)),
        comparison=comparison,
        metadata=metadata,
    )


def save_model(model: ForecastModel, metadata: dict[str, Any], out_dir: Path) -> None:
    """Sauvegarde le modèle et ses métadonnées dans ``out_dir``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": model, "metadata": metadata}, out_dir / "model.joblib")
    (out_dir / "metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )


def train_all(
    demand_df: pd.DataFrame, config: TrainConfig | None = None
) -> TrainingReport:
    """Entraîne tous les produits et persiste les résultats comparatifs.

    Un produit en échec est marqué ``status="error"`` dans la synthèse sans
    interrompre le traitement des autres (traitement par lots).
    """
    config = config or TrainConfig()
    summaries: list[dict[str, Any]] = []
    comparisons: list[pd.DataFrame] = []
    raw_product_ids = sorted(demand_df["product_id"].dropna().unique(), key=str)

    for raw_product_id in raw_product_ids:
        try:
            series = prepare_series(
                demand_df, product_id=raw_product_id, freq=config.freq
            )
            series.name = str(raw_product_id)
            result = train_product(series, config)

            summaries.append(result.summary_row())
            table = result.comparison.copy()
            table.insert(0, "product_id", result.product_id)
            table["selected"] = table["model"].eq(result.model)
            comparisons.append(table)
        except Exception as exc:
            summaries.append(
                {
                    "product_id": str(raw_product_id),
                    "status": "error",
                    "error": str(exc),
                }
            )

    summary = pd.DataFrame(summaries)
    comparison = (
        pd.concat(comparisons, ignore_index=True)
        if comparisons
        else pd.DataFrame()
    )
    _save_results(summary, comparison, config.results_dir)
    return TrainingReport(summary=summary, comparison=comparison)


def _save_results(
    summary: pd.DataFrame, comparison: pd.DataFrame, results_dir: Path
) -> None:
    """Persiste les résultats pour l'analyse et le dashboard (M5)."""
    results_dir.mkdir(parents=True, exist_ok=True)
    summary.to_csv(results_dir / "metrics.csv", index=False)
    comparison.to_csv(results_dir / "model_comparison.csv", index=False)
