"""Tests unitaires du moteur d'alertes (M4.6, M4.8, M4.9)."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from inventory_intelligence.alert_engine import (
    alert_id_for,
    build_alert,
    compose_message,
    sort_alerts,
)
from inventory_intelligence.config import Thresholds
from inventory_intelligence.schemas import AlertLevel, AlertStatus, AlertType, StockStatus
from inventory_intelligence.stock_analysis import analyze_product
from support import AS_OF, make_forecasts, make_movements, make_product

CFG = Thresholds()
NOW = datetime(2026, 6, 1, 8, 0, tzinfo=timezone.utc)


def _analyze(stock: float, daily: float, *, lead_time: int = 7, **kwargs):
    product = make_product(
        current_stock=stock, lead_time_days=lead_time, **kwargs
    )
    return analyze_product(
        product, make_movements(daily), make_forecasts(daily), CFG, AS_OF
    )


def test_no_alert_for_healthy_product() -> None:
    analysis = _analyze(200, 10, lead_time=5)
    assert analysis.status is StockStatus.OK
    assert build_alert(analysis, CFG, NOW) is None


def test_rupture_alert_is_critical_and_explained() -> None:
    alert = build_alert(_analyze(0, 10), CFG, NOW)
    assert alert is not None
    assert alert.type is AlertType.RUPTURE
    assert alert.level is AlertLevel.CRITIQUE
    assert alert.status is AlertStatus.NOUVELLE
    assert "REF-001" in alert.message
    assert "Rupture de stock" in alert.message
    assert "Stock de securite" in alert.justification
    assert alert.metrics["reorder_point"] > 0
    assert alert.metrics["status"] == "RUPTURE"


def test_risk_alert_level_depends_on_reorder_point() -> None:
    alert = build_alert(_analyze(30, 10), CFG, NOW)
    assert alert is not None
    assert alert.type is AlertType.RISQUE_RUPTURE
    assert alert.level is AlertLevel.CRITIQUE
    assert "Risque de rupture" in alert.message


def test_overstock_alert_is_warning_when_capital_is_high() -> None:
    alert = build_alert(_analyze(900, 2), CFG, NOW)
    assert alert is not None
    assert alert.type is AlertType.SURSTOCK
    assert alert.level in {AlertLevel.AVERTISSEMENT, AlertLevel.INFORMATION}
    assert "Surstock" in alert.message
    assert alert.priority_score <= 75  # ne doit jamais depasser une rupture


def test_dormant_overstock_message_handles_missing_coverage() -> None:
    product = make_product(current_stock=40)
    analysis = analyze_product(product, [], [], CFG, AS_OF)
    message = compose_message(analysis, CFG)
    assert "illimitee" in message
    assert "Surstock" in message


def test_alert_id_is_stable_per_product_and_type() -> None:
    first = build_alert(_analyze(0, 10), CFG, NOW)
    second = build_alert(_analyze(0, 10), CFG, NOW)
    assert first is not None and second is not None
    assert first.id == second.id == alert_id_for("P-001", AlertType.RUPTURE)


def test_sort_alerts_by_priority_and_level() -> None:
    alerts = [
        build_alert(_analyze(900, 2), CFG, NOW),
        build_alert(_analyze(0, 10), CFG, NOW),
        build_alert(_analyze(60, 10, lead_time=5), CFG, NOW),
    ]
    sorted_alerts = sort_alerts([a for a in alerts if a is not None])
    assert sorted_alerts[0].type is AlertType.RUPTURE
    assert sorted_alerts[-1].priority_score <= sorted_alerts[0].priority_score


def test_alert_metrics_are_json_friendly() -> None:
    alert = build_alert(_analyze(0, 10), CFG, NOW)
    assert alert is not None
    payload = alert.model_dump(mode="json")
    assert payload["metrics"]["stockout_date"] is not None
    assert payload["metrics"]["priority_score"] == pytest.approx(alert.priority_score)
