"""Tests unitaires du moteur de recommandations (M4.7, F17-F19)."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from inventory_intelligence.config import Thresholds
from inventory_intelligence.replenishment import (
    build_recommendation,
    recommendations_to_csv,
)
from inventory_intelligence.schemas import RecommendationStatus, StockStatus, Urgency
from inventory_intelligence.stock_analysis import analyze_product
from support import AS_OF, make_forecasts, make_movements, make_product

CFG = Thresholds()
NOW = datetime(2026, 6, 1, 8, 0, tzinfo=timezone.utc)


def _recommendation(stock: float, daily: float, **product_overrides):
    product = make_product(current_stock=stock, unit_price=100.0, **product_overrides)
    movements = make_movements(daily)
    forecasts = make_forecasts(daily)
    analysis = analyze_product(product, movements, forecasts, CFG, AS_OF)
    recommendation = build_recommendation(analysis, product, forecasts, CFG, NOW)
    return analysis, recommendation


def test_no_recommendation_for_healthy_product() -> None:
    analysis, recommendation = _recommendation(200, 10, lead_time_days=5)
    assert analysis.status is StockStatus.OK
    assert recommendation is None


def test_no_recommendation_for_overstock() -> None:
    _, recommendation = _recommendation(900, 2)
    assert recommendation is None


def test_rupture_recommendation_quantity_and_date() -> None:
    analysis, recommendation = _recommendation(
        0,
        10,
        lead_time_days=7,
        pack_size=6,
        min_order_qty=12,
        ordering_cost=60,
        holding_rate=0.2,
        lead_time_std_days=0.0,
    )
    assert analysis.status is StockStatus.RUPTURE
    assert recommendation is not None
    # Besoin net 140, EOQ 148 -> arrondi au lot de 6 superieur
    assert recommendation.recommended_quantity == 150
    assert recommendation.order_date == AS_OF
    assert recommendation.urgency is Urgency.IMMEDIATE
    assert recommendation.eoq == pytest.approx(147.99, abs=0.05)
    assert recommendation.estimated_cost == pytest.approx(15_000.0)
    assert recommendation.status is RecommendationStatus.PROPOSEE
    assert "EOQ" in recommendation.justification
    assert recommendation.explanation["protection_window_days"] == 14
    assert recommendation.link_alert_id is not None


def test_recommendation_respects_min_order_quantity() -> None:
    _, recommendation = _recommendation(
        58, 10, lead_time_days=5, min_order_qty=25, pack_size=1
    )
    assert recommendation is not None
    assert recommendation.recommended_quantity >= 25


def test_recommendation_capped_by_max_stock() -> None:
    _, recommendation = _recommendation(
        0, 10, lead_time_days=7, max_stock=100, pack_size=1, min_order_qty=1
    )
    assert recommendation is not None
    assert recommendation.recommended_quantity == 100
    assert recommendation.explanation["max_stock_cap_applied"] is True


def test_max_stock_cap_ignored_for_critical_case() -> None:
    # 100 unites en commande (stock projete au maximum) mais rupture avant le
    # delai de livraison : on ne bloque pas la commande.
    _, recommendation = _recommendation(
        0,
        10,
        lead_time_days=20,
        on_order_qty=100,
        max_stock=100,
        pack_size=1,
        min_order_qty=1,
    )
    assert recommendation is not None
    assert recommendation.explanation["max_stock_cap_ignored_for_critical"] is True
    assert recommendation.recommended_quantity > 0


def test_order_date_is_planned_when_stock_is_above_reorder_point() -> None:
    analysis, recommendation = _recommendation(60, 10, lead_time_days=5, pack_size=1)
    # ROP = 50 : des demain le stock projete passe sous le seuil
    assert analysis.status is StockStatus.SOUS_SEUIL
    assert recommendation is not None
    assert recommendation.order_date == AS_OF.replace(day=2)
    assert recommendation.urgency is Urgency.CETTE_SEMAINE


def test_forecast_shortfall_falls_back_to_mean_demand() -> None:
    product = make_product(current_stock=0, lead_time_days=7)
    movements = make_movements(10)
    forecasts = make_forecasts(10, days=2)  # previsions trop courtes
    analysis = analyze_product(product, movements, forecasts, CFG, AS_OF)
    recommendation = build_recommendation(analysis, product, forecasts, CFG, NOW)
    assert recommendation is not None
    assert recommendation.explanation["forecast_complete"] is False


def test_csv_export_contains_french_headers_and_rows() -> None:
    _, recommendation = _recommendation(0, 10, lead_time_days=7, pack_size=1)
    assert recommendation is not None
    csv_text = recommendations_to_csv([recommendation], {"P-001": make_product()})
    assert csv_text.startswith("\ufeff")
    lines = [line for line in csv_text.lstrip("\ufeff").splitlines() if line.strip()]
    assert lines[0] == (
        "reference;designation;fournisseur;quantite_recommandee;date_commande;"
        "urgence;prix_unitaire;cout_estime;statut;justification"
    )
    assert len(lines) == 2
    assert "REF-001" in lines[1]
