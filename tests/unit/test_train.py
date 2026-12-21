import numpy as np
import pandas as pd
import pytest

from forecasting.baseline import CrostonModel
from forecasting.data import prepare_series
from forecasting.models.ml import RandomForestModel
from forecasting.train import TrainConfig, TrainingResult, train_all, train_product


def make_regular_data(periods: int = 220, products: tuple[str, ...] = ("P1",)) -> pd.DataFrame:
    rng = np.random.default_rng(0)
    dates = pd.date_range("2023-01-01", periods=periods, freq="D")
    frames = []
    for offset, product_id in enumerate(products):
        demand = np.clip(
            20 + 5 * np.sin(2 * np.pi * dates.day_of_week / 7) + rng.normal(0, 2, periods),
            0,
            None,
        )
        frames.append(
            pd.DataFrame(
                {
                    "product_id": product_id,
                    "date": dates,
                    "demand": demand + offset,
                    "promo": (rng.random(periods) < 0.1).astype(int),
                    "is_holiday": 0,
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


def test_train_product_end_to_end(tmp_path):
    frame = make_regular_data()
    series = prepare_series(frame, product_id="P1")
    series.name = "P1"

    config = TrainConfig(
        test_size=20,
        validation_size=20,
        walk_forward_folds=2,
        walk_forward_horizon=20,
        artifacts_dir=tmp_path / "artifacts",
        results_dir=tmp_path / "results",
    )
    result = train_product(series, config=config)

    assert result.model
    assert not result.comparison.empty
    assert result.validation["wape"] >= 0
    assert (tmp_path / "artifacts" / "P1" / "model.joblib").exists()
    assert (tmp_path / "artifacts" / "P1" / "metadata.json").exists()


def test_train_all_multi_product_writes_results(tmp_path):
    frame = make_regular_data(products=("P1", "P2"))
    config = TrainConfig(
        test_size=15,
        validation_size=15,
        walk_forward_folds=1,  # holdout simple : test rapide
        artifacts_dir=tmp_path / "artifacts",
        results_dir=tmp_path / "results",
    )
    report = train_all(frame, config)

    assert set(report.summary["status"]) == {"ok"}
    assert set(report.summary["product_id"]) == {"P1", "P2"}
    assert "selected" in report.comparison.columns
    assert report.comparison.groupby("product_id")["selected"].sum().eq(1).all()
    assert (tmp_path / "results" / "metrics.csv").exists()
    assert (tmp_path / "results" / "model_comparison.csv").exists()


def test_train_all_merges_mixed_product_id_types(tmp_path, monkeypatch):
    frame = pd.DataFrame(
        {
            "product_id": [10002, 10002, "10002", "15044A"],
            "date": [
                "2024-01-01",
                "2024-01-02",
                "2024-01-03",
                "2024-01-01",
            ],
            "demand": [1.0, 2.0, 3.0, 4.0],
        }
    )
    calls: list[tuple[str, int, float]] = []

    def fake_train_product(series, exog=None, config=None, **kwargs):
        calls.append((series.name, len(series), float(series.sum())))
        return TrainingResult(
            product_id=series.name,
            model="naive",
            validation={"wape": 0.0},
            test={"mape": 0.0, "wape": 0.0},
            n_train=len(series),
            n_test=1,
            strategy="holdout",
            comparison=pd.DataFrame({"model": ["naive"], "wape": [0.0]}),
            metadata={},
        )

    monkeypatch.setattr("forecasting.train.train_product", fake_train_product)
    config = TrainConfig(
        artifacts_dir=tmp_path / "artifacts",
        results_dir=tmp_path / "results",
    )

    report = train_all(frame, config)

    assert [name for name, _, _ in calls] == ["10002", "15044A"]
    assert calls[0][1:] == (3, 6.0)  # les deux types de 10002 sont fusionnés
    assert set(report.summary["product_id"]) == {"10002", "15044A"}


def test_croston_only_for_intermittent_demand():
    dates = pd.date_range("2023-01-01", periods=60, freq="D")
    intermittent = pd.Series(
        np.where(np.arange(60) % 5 == 0, 3.0, 0.0), index=dates
    )
    regular = pd.Series(2.0, index=dates)

    assert CrostonModel.supports(intermittent)
    assert not CrostonModel.supports(regular)

    output = CrostonModel().fit(intermittent).predict(7)
    assert len(output.mean) == 7
    assert (output.mean >= 0).all()
    assert output.mean.nunique() == 1


def test_train_product_rejects_short_history():
    frame = make_regular_data(periods=30)
    series = prepare_series(frame, product_id="P1")
    with pytest.raises(ValueError, match="Historique insuffisant"):
        train_product(series, config=TrainConfig(test_size=25))


def test_ml_model_accepts_exogenous_variables():
    frame = make_regular_data()
    series = prepare_series(frame, product_id="P1")
    exog = frame.set_index("date")[["promo", "is_holiday"]]

    model = RandomForestModel(n_estimators=20).fit(series, exog)
    future_index = pd.date_range(
        start=series.index[-1] + pd.Timedelta(days=1), periods=7, freq="D"
    )
    future_exog = pd.DataFrame(
        {"promo": 1.0, "is_holiday": 0.0}, index=future_index
    )

    output = model.predict(7, future_exog=future_exog)

    assert model.exog_columns_ == ("promo", "is_holiday")
    assert len(output.mean) == 7
    assert (output.mean >= 0).all()

