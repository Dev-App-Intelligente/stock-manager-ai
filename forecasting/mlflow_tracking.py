"""Suivi et versionnage MLflow des modèles M3.

Chaque produit entraîné est enregistré comme run enfant d'un run parent
``train_all``. Le meilleur modèle est journalisé comme modèle pyfunc et
enregistré dans le Model Registry sous ``m3_forecast_<product_id>``.
"""

from __future__ import annotations

import hashlib
import math
import os
import re
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, is_dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

DEFAULT_EXPERIMENT = "m3-demand-forecasting"
DEFAULT_TRACKING_URI = "sqlite:///mlflow.db"
DEFAULT_MODEL_PREFIX = "m3_forecast"

PYFUNC_REQUIREMENTS = [
    "pandas",
    "numpy",
    "scikit-learn",
    "statsmodels",
    "joblib",
]


def _mlflow():
    """Import paresseux pour ne pas ralentir les tests sans MLflow."""
    try:
        import mlflow
    except ImportError as exc:  # pragma: no cover - dépend de l'environnement
        raise RuntimeError(
            "MLflow n'est pas installé. Exécuter `pip install -r requirements.txt`."
        ) from exc
    return mlflow


def dataset_fingerprint(path: str | Path) -> dict[str, Any]:
    """Calcule l'empreinte SHA-256 et la taille d'un fichier de données."""
    source = Path(path)
    digest = hashlib.sha256()
    with source.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return {
        "dataset_source": str(source),
        "dataset_sha256": digest.hexdigest(),
        "dataset_size_bytes": source.stat().st_size,
    }


def registered_model_name(
    product_id: str, prefix: str = DEFAULT_MODEL_PREFIX
) -> str:
    """Nom de modèle MLflow stable et valide pour un produit."""
    original = str(product_id)
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", original).strip("_") or "product"
    if safe != original:
        suffix = hashlib.sha1(original.encode("utf-8")).hexdigest()[:8]
        safe = f"{safe}_{suffix}"
    return f"{prefix}_{safe}"


def _config_dict(config: Any) -> dict[str, Any]:
    if is_dataclass(config) and not isinstance(config, type):
        return asdict(config)
    if isinstance(config, dict):
        return dict(config)
    return dict(vars(config))


def _param_value(value: Any) -> Any:
    if isinstance(value, (list, tuple, set)):
        return ",".join(str(item) for item in value)
    if isinstance(value, Path):
        return str(value)
    return value


def _configure(mlflow, config: Any) -> None:
    """Configure l'URI de tracking, l'expérience et le stockage local."""
    tracking_uri = (
        getattr(config, "mlflow_tracking_uri", None)
        or os.getenv("MLFLOW_TRACKING_URI")
        or DEFAULT_TRACKING_URI
    )
    mlflow.set_tracking_uri(tracking_uri)

    registry_uri = os.getenv("MLFLOW_REGISTRY_URI")
    if registry_uri:
        mlflow.set_registry_uri(registry_uri)
    elif tracking_uri.startswith("sqlite://"):
        mlflow.set_registry_uri(tracking_uri)

    experiment_name = (
        getattr(config, "mlflow_experiment", None) or DEFAULT_EXPERIMENT
    )
    client = mlflow.MlflowClient()
    experiment = client.get_experiment_by_name(experiment_name)
    if experiment is None:
        artifact_location = None
        if tracking_uri.startswith("sqlite://"):
            artifact_root = Path(
                os.getenv("MLFLOW_ARTIFACT_ROOT", "mlartifacts")
            ).expanduser().resolve()
            artifact_root.mkdir(parents=True, exist_ok=True)
            artifact_location = artifact_root.as_uri()
        client.create_experiment(experiment_name, artifact_location=artifact_location)
    mlflow.set_experiment(experiment_name)


def _log_config_params(mlflow, config: Any) -> None:
    excluded = {
        "artifacts_dir",
        "results_dir",
        "dataset_source",
        "dataset_sha256",
        "dataset_size_bytes",
    }
    for key, value in _config_dict(config).items():
        if key.startswith("mlflow_") or key in excluded or value is None:
            continue
        mlflow.log_param(key, _param_value(value))


def _log_metrics(mlflow, prefix: str, values: dict[str, Any]) -> None:
    for key, value in values.items():
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(numeric):
            mlflow.log_metric(f"{prefix}_{key}", numeric)


def _log_dataset_tags(mlflow, metadata: dict[str, Any]) -> None:
    for key in ("dataset_source", "dataset_sha256", "dataset_size_bytes"):
        value = metadata.get(key)
        if value not in (None, ""):
            mlflow.set_tag(key, str(value))


def log_training_run(
    *,
    product_id: str,
    metadata: dict[str, Any],
    comparison: pd.DataFrame,
    model_dir: Path,
    config: Any,
) -> dict[str, str | None]:
    """Journalise un entraînement produit dans MLflow et retourne ses IDs."""
    mlflow = _mlflow()
    if mlflow.active_run() is None:
        _configure(mlflow, config)

    tags = {
        "run_type": "product",
        "product_id": str(product_id),
        "selected_model": str(metadata.get("model", "")),
        "selection_strategy": str(metadata.get("selection_strategy", "")),
        "primary_metric_used": str(metadata.get("primary_metric_used", "")),
    }
    for key in ("trained_at", "dataset_source", "dataset_sha256"):
        if metadata.get(key):
            tags[key] = str(metadata[key])

    nested = mlflow.active_run() is not None
    with mlflow.start_run(
        run_name=f"product-{product_id}", nested=nested, tags=tags
    ) as run:
        _log_config_params(mlflow, config)
        for key in (
            "model",
            "n_obs",
            "n_train",
            "n_test",
            "selection_strategy",
            "primary_metric_used",
            "zero_ratio",
        ):
            value = metadata.get(key)
            if value is not None and not isinstance(value, (dict, list, tuple)):
                mlflow.log_param(key, _param_value(value))
        _log_metrics(mlflow, "validation", metadata.get("validation_metrics", {}))
        _log_metrics(mlflow, "test", metadata.get("test_metrics", {}))
        _log_dataset_tags(mlflow, metadata)

        metadata_path = model_dir / "metadata.json"
        if metadata_path.exists():
            mlflow.log_artifact(str(metadata_path), artifact_path="reports")
        with tempfile.TemporaryDirectory() as tmp_dir:
            comparison_path = Path(tmp_dir) / "model_comparison.csv"
            comparison.to_csv(comparison_path, index=False)
            mlflow.log_artifact(str(comparison_path), artifact_path="reports")

        from forecasting.mlflow_model import ForecastPyFunc

        register = bool(getattr(config, "mlflow_register_models", True))
        model_name = None
        if register:
            prefix = (
                getattr(config, "mlflow_model_prefix", None) or DEFAULT_MODEL_PREFIX
            )
            model_name = registered_model_name(product_id, prefix=prefix)

        model_info = mlflow.pyfunc.log_model(
            name="model",
            python_model=ForecastPyFunc(),
            artifacts={"state": str(model_dir)},
            code_paths=[str(Path(__file__).resolve().parent)],
            pip_requirements=PYFUNC_REQUIREMENTS,
            registered_model_name=model_name,
            await_registration_for=30,
        )
        version = getattr(model_info, "registered_model_version", None)
        if model_name:
            mlflow.set_tag("registered_model_name", model_name)
            mlflow.set_tag("registered_model_version", str(version))

        return {
            "run_id": run.info.run_id,
            "model_version": str(version) if version is not None else None,
        }


@contextmanager
def batch_run(config: Any) -> Iterator[str | None]:
    """Ouvre le run parent ``train_all`` (ou ne fait rien si MLflow est désactivé)."""
    if not getattr(config, "mlflow_enabled", False):
        yield None
        return

    mlflow = _mlflow()
    _configure(mlflow, config)
    run_name = (
        getattr(config, "mlflow_run_name", None)
        or f"train_all-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}"
    )
    tags = {
        "run_type": "batch",
        "dataset_source": str(getattr(config, "dataset_source", "") or ""),
        "dataset_sha256": str(getattr(config, "dataset_sha256", "") or ""),
    }
    nested = mlflow.active_run() is not None
    with mlflow.start_run(run_name=run_name, nested=nested, tags=tags) as run:
        _log_config_params(mlflow, config)
        if getattr(config, "dataset_size_bytes", None):
            mlflow.log_metric("dataset_size_bytes", float(config.dataset_size_bytes))
        yield run.info.run_id


def log_batch_results(
    summary: pd.DataFrame, comparison: pd.DataFrame, config: Any
) -> None:
    """Ajoute au run parent le bilan et les CSV de résultats."""
    if not getattr(config, "mlflow_enabled", False):
        return
    mlflow = _mlflow()
    if mlflow.active_run() is None:
        return

    mlflow.log_metric("n_products", float(len(summary)))
    if "status" in summary.columns:
        mlflow.log_metric("n_products_ok", float(summary["status"].eq("ok").sum()))
        mlflow.log_metric("n_products_error", float(summary["status"].ne("ok").sum()))

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp = Path(tmp_dir)
        summary.to_csv(tmp / "metrics.csv", index=False)
        comparison.to_csv(tmp / "model_comparison.csv", index=False)
        mlflow.log_artifacts(str(tmp), artifact_path="results")
