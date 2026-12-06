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
    """Construit les modèles candidats applicables à la série."""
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

    results = pd.DataFrame(rows)
    best_name = evaluation.select_best_model(
        results, cfg.primary_metric, cfg.tie_breaker
    )
    if best_name not in fitted:
        raise RuntimeError(f"Modèle sélectionné non entraîné : {best_name}")

    # Évaluation finale sur le test (train + validation)
    best_model = fitted[best_name]
    test_metrics = _fit_predict_metrics(
        best_model, pd.concat([train, val]), test, cfg.alpha
    )

    # Réentraînement final sur tout l'historique
    final_model = build_candidates(y, cfg)[best_name]
    final_model.fit(y)

    product_id = str(series.name) if series.name is not None else None
    metadata = {
        "product_id": product_id,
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
    save_model(final_model, metadata, cfg.artifacts_dir / str(product_id))
    return TrainingResult(
        product_id=str(product_id),
        model_name=best_name,
        validation=results.set_index("model")
        .loc[best_name, list(evaluation.METRIC_KEYS)]
        .to_dict(),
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
            summaries.append(
                {
                    "product_id": result.product_id,
                    "model": result.model_name,
                    "status": "ok",
                    **{f"test_{k}": v for k, v in result.test.items()},
                }
            )
        except Exception as exc:
            summaries.append(
                {"product_id": str(product_id), "status": "error", "error": str(exc)}
            )
    return pd.DataFrame(summaries)
