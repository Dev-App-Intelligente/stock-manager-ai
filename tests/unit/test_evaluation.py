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


def test_select_best_model_prefers_lowest_wape():
    results = pd.DataFrame(
        {
            "model": ["naive", "sarima", "random_forest"],
            "mae": [5.0, 3.0, 2.5],
            "wape": [20.0, 10.0, 12.0],
        }
    )
    assert evaluation.select_best_model(results) == "sarima"
