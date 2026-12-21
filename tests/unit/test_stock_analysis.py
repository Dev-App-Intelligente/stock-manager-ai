"""Tests unitaires de l'analyse des stocks (M4.1 - M4.5)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from inventory_intelligence.config import Thresholds, z_score
from inventory_intelligence.schemas import Movement, StockStatus
from inventory_intelligence.stock_analysis import (
    analyze_product,
    build_daily_demand,
    compute_demand_stats,
    compute_eoq,
    compute_reorder_point,
    compute_safety_stock,
)
from support import AS_OF, make_forecasts, make_movements, make_product

CFG = Thresholds()


# ---------------------------------------------------------------------------
# Parametres et formules
# ---------------------------------------------------------------------------
def test_z_score_reference_values() -> None:
    assert z_score(0.95) == pytest.approx(1.645, abs=1e-3)
    assert z_score(0.99) == pytest.approx(2.326, abs=1e-3)
    with pytest.raises(ValueError):
        z_score(1.0)


def test_safety_stock_simple_formula() -> None:
    stock = compute_safety_stock(
        mean_daily=10.0, std_daily=2.0, lead_time_days=5, lead_time_std_days=0.0, service_level=0.95
    )
    assert stock == pytest.approx(1.645 * 2.0 * (5**0.5), abs=0.02)


def test_safety_stock_increases_with_lead_time_uncertainty() -> None:
    without = compute_safety_stock(10.0, 2.0, 5, 0.0, 0.95)
    with_uncertainty = compute_safety_stock(10.0, 2.0, 5, 1.0, 0.95)
    assert with_uncertainty > without


def test_safety_stock_zero_lead_time() -> None:
    assert compute_safety_stock(10.0, 2.0, 0, 1.0, 0.95) == 0.0


def test_reorder_point() -> None:
    assert compute_reorder_point(10.0, 7, 18.4) == pytest.approx(88.4)


def test_eoq_formula() -> None:
    eoq = compute_eoq(annual_demand=3650, ordering_cost=60, unit_price=50, holding_rate=0.2)
    assert eoq == pytest.approx((2 * 3650 * 60 / 10) ** 0.5, abs=0.01)


def test_eoq_undefined_without_demand() -> None:
    assert compute_eoq(0, 60, 50, 0.2) is None


# ---------------------------------------------------------------------------
# Demande historique
# ---------------------------------------------------------------------------
def test_build_daily_demand_includes_zero_days_and_ignores_entries() -> None:
    movements = [
        Movement(product_id="P-001", type="SORTIE", quantity=5, date=AS_OF - timedelta(days=2)),
        Movement(product_id="P-001", type="ENTREE", quantity=100, date=AS_OF - timedelta(days=1)),
        Movement(product_id="P-001", type="SORTIE", quantity=3, date=AS_OF),
    ]
    series = build_daily_demand(movements, "P-001", AS_OF, 3)
    assert list(series.values()) == [5.0, 0.0, 3.0]


def test_demand_stats_from_history() -> None:
    movements = make_movements(10.0, days=90)
    stats = compute_demand_stats("P-001", movements, [], CFG, AS_OF)
    assert stats.source == "HISTORY"
    assert stats.mean_daily == pytest.approx(10.0)
    assert stats.std_daily == pytest.approx(0.0)
    assert stats.observed_days == 90


def test_demand_stats_ignore_out_of_window_movements() -> None:
    movements = [
        Movement(
            product_id="P-001",
            type="SORTIE",
            quantity=500,
            date=AS_OF - timedelta(days=CFG.history_window_days + 30),
        ),
        *make_movements(10.0, days=90),
    ]
    stats = compute_demand_stats("P-001", movements, [], CFG, AS_OF)
    assert stats.mean_daily == pytest.approx(10.0)


def test_demand_stats_truncate_window_at_product_creation() -> None:
    movements = make_movements(10.0, days=30)
    stats = compute_demand_stats("P-001", movements, [], CFG, AS_OF)
    assert stats.source == "HISTORY"
    assert stats.mean_daily == pytest.approx(10.0)
    assert stats.window_start == AS_OF - timedelta(days=29)


def test_demand_stats_fallback_on_forecasts() -> None:
    forecasts = make_forecasts(4.0, days=30, sigma=1.0)
    stats = compute_demand_stats("P-001", [], forecasts, CFG, AS_OF)
    assert stats.source == "FORECAST"
    assert stats.mean_daily == pytest.approx(4.0)
    assert stats.std_daily == pytest.approx(1.0, abs=0.01)


def test_demand_stats_without_any_data() -> None:
    stats = compute_demand_stats("P-001", [], [], CFG, AS_OF)
    assert stats.source == "NONE"
    assert stats.mean_daily == 0.0


# ---------------------------------------------------------------------------
# Statuts (M4.4 / M4.5)
# ---------------------------------------------------------------------------
def _analysis(stock: float, daily: float, *, lead_time: int = 7, variation: float = 0.0):
    product = make_product(
        current_stock=stock, lead_time_days=lead_time, unit_price=100.0
    )
    return analyze_product(
        product,
        make_movements(daily, variation=variation),
        make_forecasts(daily),
        CFG,
        AS_OF,
    )


def test_status_rupture_when_stock_is_zero() -> None:
    analysis = _analysis(0, 10)
    assert analysis.status is StockStatus.RUPTURE
    assert analysis.priority_score > 0
    assert analysis.days_until_stockout is not None


def test_status_risk_when_stockout_before_lead_time() -> None:
    analysis = _analysis(30, 10)  # 3 jours de couverture pour 7 jours de delai
    assert analysis.status is StockStatus.RISQUE_RUPTURE
    assert analysis.level.value == "CRITIQUE"


def test_status_below_reorder_point_but_covered() -> None:
    analysis = _analysis(60, 10, lead_time=5)  # couverture 6 j > delai 5 j
    assert analysis.status is StockStatus.SOUS_SEUIL
    assert analysis.level.value == "INFORMATION"


def test_status_overstock_on_excess_coverage() -> None:
    analysis = _analysis(200, 1)
    assert analysis.status is StockStatus.SURSTOCK
    assert analysis.excess_quantity > 0


def test_status_ok_for_healthy_product() -> None:
    analysis = _analysis(100, 10, lead_time=5)
    assert analysis.status is StockStatus.OK
    assert analysis.priority_score == 0.0
    assert analysis.coverage_days == pytest.approx(10.0)


def test_status_risk_before_overstock() -> None:
    # Stock enorme mais demande tout aussi enorme : pas de surstock, risque.
    analysis = _analysis(300, 100, lead_time=7)
    assert analysis.status is StockStatus.RISQUE_RUPTURE


def test_status_dormant_product_is_overstock() -> None:
    product = make_product(current_stock=40)
    analysis = analyze_product(product, [], [], CFG, AS_OF)
    assert analysis.status is StockStatus.SURSTOCK
    assert analysis.coverage_days is None
    assert analysis.rotation_rate == 0.0
    assert analysis.excess_quantity == 40


def test_demand_stats_stale_history_is_not_shifted_to_old_sales() -> None:
    movements = [
        Movement(
            product_id="P-001",
            type="SORTIE",
            quantity=500,
            date=AS_OF - timedelta(days=200),
        )
    ]
    stats = compute_demand_stats("P-001", movements, [], CFG, AS_OF)
    assert stats.source == "HISTORY"
    assert stats.window_end == AS_OF
    assert stats.mean_daily == 0.0
    assert stats.observed_days == 0

    product = make_product(current_stock=40)
    analysis = analyze_product(product, movements, [], CFG, AS_OF)
    assert analysis.status is StockStatus.SURSTOCK


def test_short_existence_single_big_sale_is_not_extrapolated() -> None:
    # Cas reel M2 (produit 23843) : reception + sortie + retour le meme jour.
    product = make_product(current_stock=80995, lead_time_days=5, unit_price=2.08)
    movements = [
        Movement(product_id="P-001", type="ENTREE", quantity=80992, date=AS_OF),
        Movement(product_id="P-001", type="SORTIE", quantity=80995, date=AS_OF),
        Movement(product_id="P-001", type="RETOUR", quantity=80995, date=AS_OF),
    ]
    analysis = analyze_product(product, movements, [], CFG, AS_OF)
    assert analysis.demand.total_quantity == pytest.approx(80995)
    assert analysis.demand.mean_daily == pytest.approx(80995 / 90, abs=0.01)
    assert analysis.status is StockStatus.SURSTOCK
    assert analysis.coverage_days == pytest.approx(90.0, abs=0.1)
    assert any("peu de jours" in note for note in analysis.notes)


def test_zero_stock_without_demand_signal_is_not_a_rupture() -> None:
    product = make_product(current_stock=0)
    analysis = analyze_product(product, [], [], CFG, AS_OF)
    assert analysis.demand.source == "NONE"
    assert analysis.status is StockStatus.OK
    assert analysis.priority_score == 0.0


# ---------------------------------------------------------------------------
# Projection et priorisation
# ---------------------------------------------------------------------------
def test_projection_dates_and_stockout() -> None:
    product = make_product(current_stock=100, lead_time_days=7)
    analysis = analyze_product(product, make_movements(10.0), make_forecasts(10.0), CFG, AS_OF)

    assert analysis.projection[0].date == AS_OF + timedelta(days=1)
    assert analysis.projection[0].projected_stock == pytest.approx(90.0)
    # 100 - 10 * 10 = 0 le jour 10, negatif le jour 11
    assert analysis.stockout_date == AS_OF + timedelta(days=11)
    assert analysis.min_projected_stock == pytest.approx(-200.0)


def test_projection_includes_on_order_quantity() -> None:
    product = make_product(current_stock=100, on_order_qty=50)
    analysis = analyze_product(product, [], make_forecasts(10.0), CFG, AS_OF)
    assert analysis.projection[0].projected_stock == pytest.approx(140.0)
    assert analysis.stockout_date == AS_OF + timedelta(days=16)


def test_priority_rupture_above_overstock() -> None:
    rupture = _analysis(0, 10)
    overstock = _analysis(900, 2)
    assert overstock.status is StockStatus.SURSTOCK
    assert rupture.priority_score > overstock.priority_score


def test_priority_bands_respect_status_order() -> None:
    rupture = _analysis(0, 10)
    risk = _analysis(30, 10)
    under_threshold = _analysis(60, 10, lead_time=5)
    overstock = _analysis(900, 2)
    assert rupture.status is StockStatus.RUPTURE
    assert risk.status is StockStatus.RISQUE_RUPTURE
    assert under_threshold.status is StockStatus.SOUS_SEUIL
    assert overstock.status is StockStatus.SURSTOCK
    assert (
        rupture.priority_score
        > risk.priority_score
        > under_threshold.priority_score
        > overstock.priority_score
    )
    assert overstock.priority_score <= 50.0
    assert rupture.priority_score <= 100.0


def test_lead_time_and_safety_stock_are_configurable_per_product() -> None:
    product = make_product(lead_time_days=10, service_level=0.99)
    analysis = analyze_product(product, make_movements(10.0, variation=1.0), [], CFG, AS_OF)
    assert analysis.lead_time_days == 10
    assert analysis.explanation["service_level"] == 0.99
    assert analysis.safety_stock > 0
