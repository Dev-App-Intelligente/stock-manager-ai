"""Entraînement, comparaison et sélection des modèles de prévision (M3.2 → M3.8).

Pipeline pour un produit :
    1. séparation d'un jeu de test final (les derniers jours observés) ;
    2. validation **walk-forward** sur l'historique restant (ou holdout simple
       si l'historique est trop court) ;
    3. entraînement de tous les modèles candidats ;
    4. évaluation MAE / RMSE / MAPE / WAPE ;
    5. sélection du meilleur modèle (WAPE puis MAE) ;
    6. évaluation finale sur le test ;
    7. réentraînement sur tout l'historique ;
    8. sauvegarde du modèle et des métriques.

``train_all`` applique ce pipeline à tout le catalogue et persiste les
résultats dans ``results/metrics.csv`` et ``results/model_comparison.csv``.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from forecasting import evaluation, mlflow_tracking
from forecasting.baseline import (
    CrostonModel,
    MovingAverageModel,
    NaiveModel,
    SeasonalNaiveModel,
)
from forecasting.data import EXOG_COLUMNS, prepare_exog, prepare_series
from forecasting.models.base import ForecastModel
from forecasting.models.ml import GradientBoostingModel, RandomForestModel
from forecasting.models.statistical import ExponentialSmoothingModel, SarimaModel


@dataclass
class TrainConfig:
    """Paramètres d'entraînement regroupés en un seul endroit."""

    freq: str = "D"
    season_length: int = 7
    test_size: int = 30
    validation_size: int = 30
    walk_forward_folds: int = 3
    walk_forward_horizon: int = 30
    ma_window: int = 7
    alpha: float = 0.05
    random_state: int = 42
    primary_metric: str = "wape"
    tie_breaker: str = "mae"
    sarima_auto: bool = False
    drop_stockouts: bool = False
    exog_columns: Sequence[str] = EXOG_COLUMNS
    artifacts_dir: Path = Path("artifacts/forecasting")
    results_dir: Path = Path("results")
    # Suivi MLflow : désactivé par défaut en API, activé par la CLI.
    mlflow_enabled: bool = False
    mlflow_tracking_uri: str | None = None
    mlflow_experiment: str = mlflow_tracking.DEFAULT_EXPERIMENT
    mlflow_register_models: bool = True
    mlflow_model_prefix: str = mlflow_tracking.DEFAULT_MODEL_PREFIX
    mlflow_model_alias: str | None = mlflow_tracking.DEFAULT_MODEL_ALIAS
    mlflow_run_name: str | None = None
    # Parallélisme par produit pour ``train_all`` (1 = séquentiel).
    n_jobs: int = 1
    # Empreinte du dataset d'entraînement (renseignée par la CLI ou l'appelant).
    dataset_source: str = ""
    dataset_sha256: str = ""
    dataset_size_bytes: int = 0


@dataclass
class TrainingResult:
    """Résultat complet de l'entraînement d'un produit."""

    product_id: str
    model: str
    validation: dict[str, float]
    test: dict[str, float]
    n_train: int
    n_test: int
    strategy: str
    comparison: pd.DataFrame
    metadata: dict[str, Any]
    mlflow_run_id: str | None = None
    mlflow_model_version: str | None = None

    def summary_row(self) -> dict[str, Any]:
        """Ligne de synthèse pour ``results/metrics.csv``."""
        return {
            "product_id": self.product_id,
            "model": self.model,
            "status": "ok",
            "selection_strategy": self.strategy,
            "n_train": self.n_train,
            "n_test": self.n_test,
            **{f"test_{key}": value for key, value in self.test.items()},
            "zero_ratio": (self.metadata or {}).get("zero_ratio"),
            "primary_metric_used": (self.metadata or {}).get("primary_metric_used"),
            "mlflow_run_id": self.mlflow_run_id,
            "mlflow_model_version": self.mlflow_model_version,
        }


@dataclass
class TrainingReport:
    """Résultat de ``train_all`` : une synthèse et le détail par modèle."""

    summary: pd.DataFrame
    comparison: pd.DataFrame


def build_candidates(y: pd.Series, config: TrainConfig) -> dict[str, ForecastModel]:
    """Construit les modèles candidats applicables à la série.

    Chaque modèle déclare sa propre condition ``supports`` : les modèles qui
    ne peuvent pas s'entraîner sur une série trop courte, ou Croston sur une
    demande régulière, sont écartés automatiquement.
    """
    candidates: dict[str, ForecastModel] = {
        "naive": NaiveModel(),
        "seasonal_naive": SeasonalNaiveModel(config.season_length),
        f"sma_{config.ma_window}": MovingAverageModel(config.ma_window, "sma"),
        f"ema_{config.ma_window}": MovingAverageModel(config.ma_window, "ema"),
        "exp_smoothing": ExponentialSmoothingModel(
            seasonal_periods=config.season_length
        ),
        "sarima": SarimaModel(
            seasonal_order=(0, 1, 1, config.season_length),
            auto=config.sarima_auto,
        ),
        "croston": CrostonModel(),
        "random_forest": RandomForestModel(random_state=config.random_state),
        "gradient_boosting": GradientBoostingModel(random_state=config.random_state),
    }
    return {
        name: model for name, model in candidates.items() if model.supports(y)
    }


def _exog_slice(
    exog: pd.DataFrame | None, index: pd.Index
) -> pd.DataFrame | None:
    """Aligne les variables externes sur un sous-ensemble de dates."""
    if exog is None:
        return None
    return exog.reindex(index)


def _score(
    model: ForecastModel,
    y_train: pd.Series,
    exog_train: pd.DataFrame | None,
    y_truth: pd.Series,
    exog_truth: pd.DataFrame | None,
    alpha: float,
) -> dict[str, float]:
    """Entraîne un modèle puis l'évalue sur des données postérieures."""
    model.fit(y_train.dropna(), exog_train)
    output = model.predict(len(y_truth), alpha=alpha, future_exog=exog_truth)

    predictions = output.mean.reindex(y_truth.index)
    valid = y_truth.notna() & predictions.notna()
    if not valid.any():
        raise ValueError("Aucune prédiction alignée avec la vérité")
    return evaluation.evaluate_forecast(
        y_truth[valid].to_numpy(), predictions[valid].to_numpy()
    )


def _walk_forward_score(
    model: ForecastModel,
    y: pd.Series,
    exog: pd.DataFrame | None,
    config: TrainConfig,
) -> dict[str, float] | None:
    """Score moyen sur plusieurs fenêtres glissantes chronologiques."""
    if config.walk_forward_folds < 2:
        return None
    try:
        splits = list(
            evaluation.walk_forward_splits(
                y,
                n_splits=config.walk_forward_folds,
                horizon=config.walk_forward_horizon,
            )
        )
    except ValueError:
        return None

    scores: list[dict[str, float]] = []
    for train_part, validation_part in splits:
        try:
            scores.append(
                _score(
                    model,
                    train_part,
                    _exog_slice(exog, train_part.index),
                    validation_part,
                    _exog_slice(exog, validation_part.index),
                    config.alpha,
                )
            )
        except Exception:
            return None

    averaged: dict[str, float] = {}
    for key in evaluation.METRIC_KEYS:
        values = np.asarray([score[key] for score in scores], dtype=float)
        finite = values[np.isfinite(values)]
        averaged[key] = float(finite.mean()) if finite.size else float("nan")
    return averaged


def _holdout_score(
    model: ForecastModel,
    y: pd.Series,
    exog: pd.DataFrame | None,
    config: TrainConfig,
) -> dict[str, float] | None:
    """Score de secours sur un unique découpage train/validation."""
    if len(y) <= config.validation_size + 1:
        return None
    train_part = y.iloc[: -config.validation_size]
    validation_part = y.iloc[-config.validation_size :]
    try:
        return _score(
            model,
            train_part,
            _exog_slice(exog, train_part.index),
            validation_part,
            _exog_slice(exog, validation_part.index),
            config.alpha,
        )
    except Exception:
        return None


def train_product(
    series: pd.Series,
    exog: pd.DataFrame | None = None,
    config: TrainConfig | None = None,
    *,
    log_mlflow: bool = True,
) -> TrainingResult:
    """Entraîne, compare et sélectionne le meilleur modèle pour un produit.

    ``log_mlflow=False`` prépare le modèle local pour le worker parallèle ;
    le processus principal journalise ensuite le run MLflow.
    """
    config = config or TrainConfig()
    y = series.astype(float)
    clean = y.dropna()

    if len(clean) <= config.test_size + 10:
        raise ValueError(
            f"Historique insuffisant ({len(clean)}) pour test_size={config.test_size}"
        )

    # 1) Le test final est la partie la plus récente de l'historique.
    history = y.iloc[: -config.test_size]
    test = y.iloc[-config.test_size :]
    exog_history = _exog_slice(exog, history.index)
    exog_test = _exog_slice(exog, test.index)

    # Le taux de zéros est mesuré sur le passé uniquement (pas sur le test)
    # pour éviter toute fuite dans le choix de la métrique de sélection.
    # Sur une demande très intermittente, les erreurs relatives (MAPE/WAPE)
    # explosent : on sélectionne alors sur la MAE, plus stable.
    history_clean = history.dropna()
    zero_ratio = (
        float((history_clean == 0).mean()) if len(history_clean) else 0.0
    )
    primary_metric = "mae" if zero_ratio > 0.5 else config.primary_metric

    # 2) Comparaison des candidats (walk-forward prioritaire, holdout sinon).
    rows: list[dict[str, Any]] = []
    fitted: dict[str, ForecastModel] = {}
    strategy = "walk_forward" if config.walk_forward_folds >= 2 else "holdout"

    for name, model in build_candidates(history, config).items():
        scores = _walk_forward_score(model, history, exog_history, config)
        if scores is None:
            strategy_for_model = "holdout"
            scores = _holdout_score(model, history, exog_history, config)
        else:
            strategy_for_model = "walk_forward"

        if scores is None:
            rows.append(
                {
                    "model": name,
                    "mae": None,
                    "rmse": None,
                    "mape": None,
                    "wape": None,
                    "strategy": "failed",
                    "error": "évaluation impossible",
                }
            )
            continue

        rows.append({"model": name, "strategy": strategy_for_model, **scores})
        fitted[name] = model

    comparison = pd.DataFrame(rows)
    best = evaluation.select_best_model(
        comparison,
        primary=primary_metric,
        tie_breaker=config.tie_breaker,
    )
    if best not in fitted:
        raise RuntimeError(f"Modèle sélectionné non entraîné : {best}")

    # 3) Évaluation finale sur le test.
    best_model = fitted[best]
    test_scores = _score(
        best_model,
        history,
        exog_history,
        test,
        exog_test,
        config.alpha,
    )

    # 4) Modèle final réentraîné sur tout l'historique disponible.
    exog_clean = _exog_slice(exog, clean.index)
    best_model.fit(clean, exog_clean)

    validation_scores = (
        comparison.set_index("model")
        .loc[best, list(evaluation.METRIC_KEYS)]
        .to_dict()
    )
    strategy = str(
        comparison.set_index("model").loc[best, "strategy"]
    )

    product_id = str(series.name) if series.name is not None else ""
    metadata = {
        "product_id": product_id,
        "model": best,
        "freq": config.freq,
        "season_length": config.season_length,
        "alpha": config.alpha,
        "trained_at": datetime.now(UTC).replace(tzinfo=None).isoformat(),
        "n_obs": int(len(clean)),
        "n_train": int(len(clean) - config.test_size),
        "n_test": int(config.test_size),
        "selection_strategy": strategy,
        "primary_metric_used": primary_metric,
        "zero_ratio": zero_ratio,
        "walk_forward_folds": config.walk_forward_folds,
        "exog_columns": list(config.exog_columns) if exog is not None else [],
        "validation_metrics": comparison.set_index("model")[
            list(evaluation.METRIC_KEYS)
        ]
        .dropna(how="all")
        .to_dict(orient="index"),
        "validation_scores": validation_scores,
        "test_metrics": test_scores,
        "dataset_source": config.dataset_source,
        "dataset_sha256": config.dataset_sha256,
        "dataset_size_bytes": config.dataset_size_bytes,
        "config": asdict(config),
    }
    model_dir = config.artifacts_dir / product_id
    save_model(best_model, metadata, model_dir)

    mlflow_run_id: str | None = None
    mlflow_model_version: str | None = None
    if config.mlflow_enabled and log_mlflow:
        tracking = mlflow_tracking.log_training_run(
            product_id=product_id,
            metadata=metadata,
            comparison=comparison,
            model_dir=model_dir,
            config=config,
        )
        mlflow_run_id = tracking["run_id"]
        mlflow_model_version = tracking["model_version"]

    return TrainingResult(
        product_id=product_id,
        model=best,
        validation=validation_scores,
        test=test_scores,
        n_train=int(len(clean) - config.test_size),
        n_test=int(config.test_size),
        strategy=strategy,
        comparison=comparison,
        metadata=metadata,
        mlflow_run_id=mlflow_run_id,
        mlflow_model_version=mlflow_model_version,
    )


def save_model(model: ForecastModel, metadata: dict[str, Any], out_dir: Path) -> None:
    """Sauvegarde le modèle et ses métadonnées dans ``out_dir``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    # Compression : un Random Forest complet peut peser ~30 Mo ; compressé
    # il reste petit, tout comme la copie journalisée dans MLflow.
    joblib.dump(
        {"model": model, "metadata": metadata},
        out_dir / "model.joblib",
        compress=3,
    )
    (out_dir / "metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )


def _train_one_product(
    product_id: str,
    product_df: pd.DataFrame,
    config: TrainConfig,
) -> TrainingResult:
    """Prépare et entraîne un produit (fonction exécutable en worker)."""
    series = prepare_series(
        product_df,
        product_id=product_id,
        freq=config.freq,
        drop_stockouts=config.drop_stockouts,
    )
    series.name = product_id
    exog = prepare_exog(
        product_df,
        product_id=product_id,
        index=series.index,
        columns=config.exog_columns,
    )
    return train_product(series, exog=exog, config=config, log_mlflow=False)


def _log_result(result: TrainingResult, config: TrainConfig) -> None:
    """Journalise dans MLflow un résultat entraîné dans le processus courant."""
    if not config.mlflow_enabled or result.mlflow_run_id is not None:
        return
    tracking = mlflow_tracking.log_training_run(
        product_id=result.product_id,
        metadata=result.metadata,
        comparison=result.comparison,
        model_dir=config.artifacts_dir / result.product_id,
        config=config,
    )
    result.mlflow_run_id = tracking["run_id"]
    result.mlflow_model_version = tracking["model_version"]


def train_all(
    demand_df: pd.DataFrame, config: TrainConfig | None = None
) -> TrainingReport:
    """Entraîne tous les produits et persiste les résultats comparatifs.

    Un produit en échec est marqué ``status="error"`` dans la synthèse sans
    interrompre le traitement des autres (traitement par lots). Avec
    ``n_jobs > 1``, les produits sont entraînés dans des processus parallèles
    et journalisés dans MLflow par le processus principal (run parent actif).
    """
    config = config or TrainConfig()
    work = demand_df.loc[demand_df["product_id"].notna()].copy()
    work["product_id"] = work["product_id"].astype(str)
    product_ids = sorted(work["product_id"].unique())
    groups = {
        product_id: group for product_id, group in work.groupby("product_id")
    }

    summary_by_product: dict[str, dict[str, Any]] = {}
    comparison_by_product: dict[str, pd.DataFrame] = {}
    done = 0
    errors = 0
    total = len(product_ids)

    def record_error(product_id: str, exc: Exception) -> None:
        nonlocal errors
        errors += 1
        summary_by_product[product_id] = {
            "product_id": product_id,
            "status": "error",
            "error": str(exc),
        }

    def record_success(result: TrainingResult) -> None:
        _log_result(result, config)
        summary_by_product[result.product_id] = result.summary_row()
        table = result.comparison.copy()
        table.insert(0, "product_id", result.product_id)
        table["selected"] = table["model"].eq(result.model)
        comparison_by_product[result.product_id] = table

    def progress() -> None:
        nonlocal done
        done += 1
        if total >= 25 and (done % 25 == 0 or done == total):
            print(
                f"[train_all] {done}/{total} produits traités "
                f"({done - errors} ok, {errors} erreurs)",
                flush=True,
            )

    with mlflow_tracking.batch_run(config) as batch_run_id:
        workers = config.n_jobs if config.n_jobs > 1 else 1
        if workers == 1 or total <= 1:
            for product_id in product_ids:
                try:
                    result = _train_one_product(
                        product_id, groups[product_id], config
                    )
                    record_success(result)
                except Exception as exc:
                    record_error(product_id, exc)
                progress()
        else:
            # ``spawn`` : les workers neufs n'héritent pas de la connexion
            # MLflow SQLite du processus principal.
            mp_context = multiprocessing.get_context("spawn")
            with ProcessPoolExecutor(
                max_workers=min(workers, total), mp_context=mp_context
            ) as executor:
                futures = {
                    executor.submit(
                        _train_one_product, product_id, groups[product_id], config
                    ): product_id
                    for product_id in product_ids
                }
                for future in as_completed(futures):
                    product_id = futures[future]
                    try:
                        result = future.result()
                        record_success(result)
                    except Exception as exc:
                        record_error(product_id, exc)
                    progress()

        summary = pd.DataFrame(
            [
                summary_by_product[product_id]
                for product_id in product_ids
                if product_id in summary_by_product
            ]
        )
        comparison_tables = [
            comparison_by_product[product_id]
            for product_id in product_ids
            if product_id in comparison_by_product
        ]
        comparison = (
            pd.concat(comparison_tables, ignore_index=True)
            if comparison_tables
            else pd.DataFrame()
        )
        _save_results(summary, comparison, config.results_dir)
        if batch_run_id is not None:
            mlflow_tracking.log_batch_results(summary, comparison, config)

    return TrainingReport(summary=summary, comparison=comparison)

def _save_results(
    summary: pd.DataFrame, comparison: pd.DataFrame, results_dir: Path
) -> None:
    """Persiste les résultats pour l'analyse et le dashboard (M5)."""
    results_dir.mkdir(parents=True, exist_ok=True)
    summary.to_csv(results_dir / "metrics.csv", index=False)
    comparison.to_csv(results_dir / "model_comparison.csv", index=False)


def main(argv: Sequence[str] | None = None) -> None:
    """Point d'entrée CLI : ``python -m forecasting.train --input data.csv``."""
    parser = argparse.ArgumentParser(description="Entraînement des prévisions M3")
    parser.add_argument("--input", required=True, help="CSV au format du contrat M3")
    parser.add_argument("--freq", default="D", help="Fréquence (D, W, MS)")
    parser.add_argument("--test-size", type=int, default=30)
    parser.add_argument("--validation-size", type=int, default=30)
    parser.add_argument("--folds", type=int, default=3)
    parser.add_argument("--fold-horizon", type=int, default=30)
    parser.add_argument("--artifacts", default="artifacts/forecasting")
    parser.add_argument("--results", default="results")
    parser.add_argument("--sarima-auto", action="store_true")
    parser.add_argument("--drop-stockouts", action="store_true")
    parser.add_argument(
        "--mlflow",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Active le suivi MLflow (activé par défaut, désactiver avec --no-mlflow)",
    )
    parser.add_argument(
        "--mlflow-tracking-uri",
        default=None,
        help=(
            "URI de tracking MLflow (défaut : $MLFLOW_TRACKING_URI ou "
            "sqlite:///mlflow.db)"
        ),
    )
    parser.add_argument(
        "--mlflow-experiment",
        default=mlflow_tracking.DEFAULT_EXPERIMENT,
        help="Nom de l'expérience MLflow",
    )
    parser.add_argument(
        "--mlflow-register-models",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Enregistre chaque modèle dans le Model Registry",
    )
    parser.add_argument(
        "--mlflow-model-prefix",
        default=mlflow_tracking.DEFAULT_MODEL_PREFIX,
        help="Préfixe des modèles enregistrés (m3_forecast_<product_id>)",
    )
    parser.add_argument(
        "--mlflow-model-alias",
        default=mlflow_tracking.DEFAULT_MODEL_ALIAS,
        help=(
            "Alias MLflow attribué à chaque nouvelle version enregistrée "
            "(défaut : champion ; chaîne vide pour désactiver)"
        ),
    )
    parser.add_argument(
        "--mlflow-run-name",
        default=None,
        help="Nom du run parent (défaut : train_all-<horodatage>)",
    )
    parser.add_argument(
        "--n-jobs",
        type=int,
        default=1,
        help="Nombre de produits traités en parallèle (1 = séquentiel)",
    )
    args = parser.parse_args(argv)

    dataset_info = mlflow_tracking.dataset_fingerprint(args.input)
    config = TrainConfig(
        freq=args.freq,
        test_size=args.test_size,
        validation_size=args.validation_size,
        walk_forward_folds=args.folds,
        walk_forward_horizon=args.fold_horizon,
        artifacts_dir=Path(args.artifacts),
        results_dir=Path(args.results),
        sarima_auto=args.sarima_auto,
        drop_stockouts=args.drop_stockouts,
        mlflow_enabled=args.mlflow,
        mlflow_tracking_uri=args.mlflow_tracking_uri,
        mlflow_experiment=args.mlflow_experiment,
        mlflow_register_models=args.mlflow_register_models,
        mlflow_model_prefix=args.mlflow_model_prefix,
        mlflow_model_alias=args.mlflow_model_alias or None,
        mlflow_run_name=args.mlflow_run_name,
        n_jobs=args.n_jobs,
        dataset_source=dataset_info["dataset_source"],
        dataset_sha256=dataset_info["dataset_sha256"],
        dataset_size_bytes=int(dataset_info["dataset_size_bytes"]),
    )
    demand_df = pd.read_csv(args.input, dtype={"product_id": str})
    report = train_all(demand_df, config)
    print(report.summary.to_string(index=False))


if __name__ == "__main__":
    main()
