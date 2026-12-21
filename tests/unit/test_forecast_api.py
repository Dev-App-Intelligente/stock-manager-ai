"""Tests unitaires des conversions de l'API prévisions (sans base ni modèle)."""

import pandas as pd

from app.api.forecasts import _apply_frequency, _to_product_forecast


def _daily_frame():
    return pd.DataFrame(
        {
            "id_produit": ["10002"] * 4,
            "date_prevue": pd.to_datetime(
                ["2026-12-21", "2026-12-22", "2026-12-28", "2026-12-29"]
            ),
            "quantite_prevue": [2.0, 3.0, 4.0, 5.0],
            "borne_inf": [1.0, 2.0, 3.0, 4.0],
            "borne_sup": [4.0, 5.0, 6.0, 7.0],
            "modele": ["naive"] * 4,
            "date_calcul": [pd.Timestamp("2026-12-21T10:00:00")] * 4,
        }
    )


def test_apply_frequency_daily_is_unchanged():
    frame = _daily_frame()
    assert _apply_frequency(frame, "D") is frame


def test_apply_frequency_weekly_aggregates_points():
    aggregated = _apply_frequency(_daily_frame(), "W")
    assert len(aggregated) == 2
    assert aggregated["quantite_prevue"].tolist() == [5.0, 9.0]
    assert aggregated["borne_inf"].tolist() == [3.0, 7.0]
    assert aggregated["borne_sup"].tolist() == [9.0, 13.0]
    assert aggregated["id_produit"].tolist() == ["10002", "10002"]


def test_apply_frequency_monthly_aggregates_points():
    aggregated = _apply_frequency(_daily_frame(), "MS")
    assert len(aggregated) == 1
    assert aggregated["quantite_prevue"].tolist() == [14.0]


def test_to_product_forecast_clamps_negative_mean_to_zero():
    frame = _daily_frame().iloc[:1].copy()
    frame["quantite_prevue"] = [-3.0]
    result = _to_product_forecast("10002", frame)
    assert result.id_produit == "10002"
    assert result.modele == "naive"
    assert result.points[0].quantite_prevue == 0.0
    assert result.points[0].borne_inf == 1.0
    assert str(result.points[0].date_prevue) == "2026-12-21"
