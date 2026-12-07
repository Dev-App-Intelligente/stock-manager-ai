import pandas as pd
import pytest

from forecasting.data import prepare_series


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
