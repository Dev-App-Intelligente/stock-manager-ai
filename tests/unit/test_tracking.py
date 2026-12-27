import json

import pandas as pd

from forecasting.baseline import NaiveModel
from forecasting.mlflow_tracking import (
    DEFAULT_MODEL_ALIAS,
    load_registered_model,
    log_training_run,
    promote_model_version,
    registered_model_name,
)
from forecasting.train import TrainConfig, TrainingResult, save_model, train_all


def test_registered_model_name_sanitizes_invalid_chars():
    assert registered_model_name("15044A", prefix="m3_forecast") == "m3_forecast_15044A"
    name = registered_model_name("A/B", prefix="m3_forecast")
    assert name.startswith("m3_forecast_A_B_")
    assert "/" not in name


def test_log_training_run_registers_and_serves_model(tmp_path):
    import mlflow

    dates = pd.date_range("2024-01-01", periods=40, freq="D")
    series = pd.Series(range(40), index=dates, dtype=float, name="10002")
    model = NaiveModel().fit(series)
    metadata = {
        "product_id": "10002",
        "model": "naive",
        "alpha": 0.05,
        "selection_strategy": "holdout",
        "primary_metric_used": "wape",
        "trained_at": "2026-12-19T00:00:00",
        "n_obs": 40,
        "n_train": 30,
        "n_test": 10,
        "zero_ratio": 0.0,
        "validation_scores": {"mae": 1.0, "rmse": 1.2, "mape": 5.0, "wape": 5.0},
        "test_metrics": {"mae": 1.1, "rmse": 1.3, "mape": 5.5, "wape": 5.5},
        "dataset_source": "data/train.csv",
        "dataset_sha256": "abc123",
        "config": {},
    }
    model_dir = tmp_path / "model"
    save_model(model, metadata, model_dir)
    config = TrainConfig(
        artifacts_dir=tmp_path / "artifacts",
        results_dir=tmp_path / "results",
        mlflow_enabled=True,
        mlflow_tracking_uri=f"sqlite:///{tmp_path / 'mlflow.db'}",
        mlflow_experiment="test-m3",
        mlflow_model_prefix="m3_test",
    )
    comparison = pd.DataFrame(
        {
            "model": ["naive"],
            "strategy": ["holdout"],
            "mae": [1.0],
            "rmse": [1.2],
            "mape": [5.0],
            "wape": [5.0],
        }
    )

    first = log_training_run(
        product_id="10002",
        metadata=metadata,
        comparison=comparison,
        model_dir=model_dir,
        config=config,
    )
    second = log_training_run(
        product_id="10002",
        metadata=metadata,
        comparison=comparison,
        model_dir=model_dir,
        config=config,
    )

    assert first["run_id"]
    assert first["model_version"] == "1"
    assert second["model_version"] == "2"

    mlflow.set_tracking_uri(config.mlflow_tracking_uri)
    client = mlflow.MlflowClient()
    experiment = client.get_experiment_by_name("test-m3")
    runs = client.search_runs([experiment.experiment_id])
    assert len(runs) == 2
    assert all(run.data.metrics["test_mape"] == 5.5 for run in runs)
    assert all(run.data.tags["product_id"] == "10002" for run in runs)
    assert all(run.data.tags["dataset_sha256"] == "abc123" for run in runs)

    versions = client.search_model_versions("name='m3_test_10002'")
    assert {str(version.version) for version in versions} == {"1", "2"}

    # Chaque nouvelle version est automatiquement promue alias champion.
    champion = client.get_model_version_by_alias("m3_test_10002", DEFAULT_MODEL_ALIAS)
    assert str(champion.version) == "2"

    loaded = mlflow.pyfunc.load_model("models:/m3_test_10002/2")
    forecast = loaded.predict(pd.DataFrame({"horizon": [3]}))
    assert len(forecast) == 3
    assert (forecast["id_produit"] == "10002").all()
    assert (forecast["modele"] == "naive").all()
    assert forecast["date_prevue"].iloc[0] == pd.Timestamp("2024-02-10")

    # Promotion explicite d'une version antérieure puis chargement par alias.
    promoted = promote_model_version(
        "10002",
        version=1,
        prefix="m3_test",
        tracking_uri=config.mlflow_tracking_uri,
    )
    assert promoted["model_name"] == "m3_test_10002"
    assert promoted["version"] == "1"
    assert promoted["alias"] == "champion"
    champion = client.get_model_version_by_alias("m3_test_10002", "champion")
    assert str(champion.version) == "1"

    by_alias = load_registered_model(
        "10002",
        alias="champion",
        prefix="m3_test",
        tracking_uri=config.mlflow_tracking_uri,
    )
    alias_forecast = by_alias.predict(pd.DataFrame({"horizon": [2]}))
    assert len(alias_forecast) == 2
    assert (alias_forecast["id_produit"] == "10002").all()


def test_train_all_creates_mlflow_batch_run(tmp_path, monkeypatch):
    import mlflow

    frame = pd.DataFrame(
        {"product_id": ["P1"], "date": ["2024-01-01"], "demand": [1.0]}
    )

    def fake_train_product(series, exog=None, config=None, **kwargs):
        model_dir = config.artifacts_dir / series.name
        model_dir.mkdir(parents=True, exist_ok=True)
        (model_dir / "metadata.json").write_text(
            json.dumps({"product_id": series.name, "model": "naive"})
        )
        (model_dir / "model.joblib").write_bytes(b"stub")
        return TrainingResult(
            product_id=series.name,
            model="naive",
            validation={"wape": 1.0},
            test={"mape": 2.0, "wape": 2.0},
            n_train=1,
            n_test=1,
            strategy="holdout",
            comparison=pd.DataFrame(
                {
                    "model": ["naive"],
                    "strategy": ["holdout"],
                    "mae": [1.0],
                    "rmse": [1.0],
                    "mape": [2.0],
                    "wape": [2.0],
                }
            ),
            metadata={"model": "naive"},
        )

    monkeypatch.setattr("forecasting.train.train_product", fake_train_product)
    config = TrainConfig(
        artifacts_dir=tmp_path / "artifacts",
        results_dir=tmp_path / "results",
        mlflow_enabled=True,
        mlflow_tracking_uri=f"sqlite:///{tmp_path / 'mlflow.db'}",
        mlflow_experiment="test-batch",
        mlflow_run_name="batch-test",
    )

    report = train_all(frame, config)

    assert set(report.summary["status"]) == {"ok"}
    mlflow.set_tracking_uri(config.mlflow_tracking_uri)
    client = mlflow.MlflowClient()
    experiment = client.get_experiment_by_name("test-batch")
    runs = client.search_runs([experiment.experiment_id])
    assert len(runs) == 2
    batch = next(run for run in runs if run.data.tags["run_type"] == "batch")
    product = next(run for run in runs if run.data.tags["run_type"] == "product")
    assert product.data.tags["mlflow.parentRunId"] == batch.info.run_id
    assert batch.data.tags["mlflow.runName"] == "batch-test"
    assert batch.data.metrics["n_products"] == 1.0
    artifacts = client.list_artifacts(batch.info.run_id, "results")
    assert {artifact.path.split("/")[-1] for artifact in artifacts} == {
        "metrics.csv",
        "model_comparison.csv",
    }
