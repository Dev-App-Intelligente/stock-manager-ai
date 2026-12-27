import pandas as pd
import pytest

from forecasting.data import prepare_exog, prepare_series


def test_prepare_series_fills_missing_dates_with_zero():
    frame = pd.DataFrame(
        {
            "product_id": ["P1", "P1"],
            "date": ["2024-01-01", "2024-01-03"],
            "demand": [10.0, 30.0],
        }
    )

    series = prepare_series(frame, product_id="P1")

    assert len(series) == 3
    assert series.loc["2024-01-02"] == 0.0
    assert series.index.is_monotonic_increasing


def test_prepare_series_removes_duplicates():
    frame = pd.DataFrame(
        {
            "product_id": ["P1", "P1"],
            "date": ["2024-01-01", "2024-01-01"],
            "demand": [10.0, 12.0],
        }
    )

    series = prepare_series(frame, product_id="P1")

    assert len(series) == 1
    assert series.iloc[0] == 12.0  # la dernière valeur gagne


def test_prepare_series_rejects_missing_contract_columns():
    with pytest.raises(ValueError, match="Colonnes manquantes"):
        prepare_series(pd.DataFrame({"date": [], "demand": []}), product_id="P1")


def test_prepare_series_rejects_unknown_product():
    frame = pd.DataFrame(
        {"product_id": ["P1"], "date": ["2024-01-01"], "demand": [1.0]}
    )
    with pytest.raises(ValueError, match="Aucune donnée"):
        prepare_series(frame, product_id="P2")


def test_prepare_series_marks_stockout_days_as_missing():
    frame = pd.DataFrame(
        {
            "product_id": ["P1", "P1", "P1"],
            "date": ["2024-01-01", "2024-01-02", "2024-01-03"],
            "demand": [10.0, 0.0, 30.0],
            "stockout_flag": [0, 1, 0],
        }
    )

    series = prepare_series(frame, product_id="P1", drop_stockouts=True)

    assert series.loc["2024-01-01"] == 10.0
    assert pd.isna(series.loc["2024-01-02"])  # demande censurée
    assert series.loc["2024-01-03"] == 30.0


def test_prepare_exog_aligns_and_fills_missing_dates():
    frame = pd.DataFrame(
        {
            "product_id": ["P1", "P1"],
            "date": ["2024-01-01", "2024-01-03"],
            "demand": [10.0, 30.0],
            "promo": [1, 0],
            "is_holiday": [0, 1],
        }
    )
    index = pd.date_range("2024-01-01", periods=3, freq="D")

    exog = prepare_exog(frame, product_id="P1", index=index)

    assert exog is not None
    assert list(exog.columns) == ["promo", "is_holiday"]
    assert exog.loc["2024-01-01", "promo"] == 1.0
    assert exog.loc["2024-01-02", "promo"] == 0.0  # date absente neutralisée


def test_prepare_series_normalizes_mixed_product_id_types():
    frame = pd.DataFrame(
        {
            "product_id": [10002, "10002", "15044A"],
            "date": ["2024-01-01", "2024-01-02", "2024-01-01"],
            "demand": [1.0, 2.0, 3.0],
        }
    )

    series = prepare_series(frame, product_id="10002")

    assert len(series) == 2
    assert series.sum() == 3.0


def test_prepare_exog_returns_none_without_optional_columns():
    frame = pd.DataFrame(
        {"product_id": ["P1"], "date": ["2024-01-01"], "demand": [1.0]}
    )
    assert prepare_exog(frame, "P1", pd.date_range("2024-01-01", periods=1)) is None



def test_prepare_series_weekly_aggregates_sum_not_reindex():
    # Semaine complète du lundi 2024-01-01 au dimanche 2024-01-07 : 1 unité par jour.
    dates = pd.date_range("2024-01-01", periods=7, freq="D")
    frame = pd.DataFrame({"product_id": "P1", "date": dates, "demand": 1.0})
    series = prepare_series(frame, product_id="P1", freq="W")
    assert len(series) == 1
    assert series.iloc[0] == 7.0  # somme des 7 jours, pas 1 seul jour


def test_prepare_series_monthly_aggregates_sum():
    dates = pd.date_range("2024-01-01", periods=4, freq="D").append(
        pd.DatetimeIndex([pd.Timestamp("2024-02-01")])
    )
    frame = pd.DataFrame({"product_id": "P1", "date": dates, "demand": [1, 1, 1, 1, 5]})
    series = prepare_series(frame, product_id="P1", freq="MS")
    assert list(series.index.month) == [1, 2]
    assert series.iloc[0] == 4.0
    assert series.iloc[1] == 5.0
