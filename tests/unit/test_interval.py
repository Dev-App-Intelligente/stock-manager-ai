"""Tests des intervalles de confiance (M3) — garantie d'inclusion de la prévision."""

import numpy as np
import pandas as pd

from forecasting.baseline import CrostonModel, NaiveModel
from forecasting.interval import quantile_interval


def test_naive_spike_interval_contains_point_forecast():
    """Résidus tous négatifs (pic final) : l'intervalle ne doit pas être
    entièrement sous la prévision."""
    y = pd.Series([0.0, 0.0, 0.0, 50.0], index=pd.date_range("2024-01-01", periods=4))
    model = NaiveModel().fit(y)
    output = model.predict(horizon=10, alpha=0.05)
    assert (output.lower <= output.mean).all()
    assert (output.mean <= output.upper).all()
    assert (output.lower >= 0.0).all()
    assert (output.upper >= output.lower).all()


def test_constant_series_interval_is_tight():
    y = pd.Series([7.0] * 10, index=pd.date_range("2024-01-01", periods=10))
    model = NaiveModel().fit(y)
    output = model.predict(horizon=5)
    np.testing.assert_allclose(output.lower, output.mean)
    np.testing.assert_allclose(output.upper, output.mean)


def test_croston_interval_contains_point_forecast():
    values = [10.0, 0.0, 0.0, 0.0, 25.0, 0.0, 0.0, 0.0, 14.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0,
              18.0, 0.0, 0.0, 9.0, 0.0, 0.0, 0.0]
    series = pd.Series(values, index=pd.date_range("2024-01-01", periods=len(values)))
    if not CrostonModel.supports(series):
        series = series.rename("x")
    model = CrostonModel().fit(series)
    output = model.predict(horizon=8, alpha=0.05)
    assert (output.lower <= output.mean).all()
    assert (output.mean <= output.upper).all()


def test_quantile_interval_keeps_mean_inside():
    residuals = np.array([-40.0, -30.0, -20.0, -10.0, 0.0])
    lower, upper = quantile_interval(50.0, residuals, alpha=0.05)
    assert lower <= 50.0 <= upper
    assert lower >= 0.0


def test_quantile_interval_returns_none_for_single_residual():
    assert quantile_interval(pd.Series([5.0]), np.array([1.0])) == (None, None)