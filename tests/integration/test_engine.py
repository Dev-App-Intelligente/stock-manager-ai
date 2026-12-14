"""Tests d'integration du moteur M4 sur le jeu de donnees de demonstration.

Le jeu de donnees est regenere a une date fixe : les resultats sont donc
parfaitement reproductibles, quel que soit le jour d'execution des tests.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from inventory_intelligence.config import Thresholds
from inventory_intelligence.engine import StockIntelligenceEngine
from inventory_intelligence.errors import InvalidTransitionError, NotFoundError
from inventory_intelligence.repository import InMemoryRepository
from inventory_intelligence.sample_data.generate import generate
from inventory_intelligence.schemas import (
    AlertStatus,
    RecommendationStatus,
    StockStatus,
)
from support import AS_OF, make_forecasts, make_movements, make_product

EXPECTED_STATUS = {
    "CIM-50": "OK",
    "PER-18V": "RUPTURE",
    "PEI-5L": "RISQUE_RUPTURE",
    "VIS-4X40": "SURSTOCK",
    "MAR-500": "SOUS_SEUIL",
    "SCI-JS": "RISQUE_RUPTURE",
    "TOU-PLAT": "SOUS_SEUIL",
    "RAB-OLD": "SURSTOCK",
}

CLOCK = lambda: datetime(2026, 6, 1, 9, 30, tzinfo=timezone.utc)  # noqa: E731


@pytest.fixture
def engine(tmp_path: Path) -> StockIntelligenceEngine:
    generate(tmp_path, as_of=AS_OF, seed=7)
    repository = InMemoryRepository.from_directory(tmp_path)
    stock_engine = StockIntelligenceEngine(repository, Thresholds(), clock=CLOCK)
    stock_engine.run(AS_OF)
    return stock_engine


def test_all_demo_scenarios_produce_expected_status(engine: StockIntelligenceEngine) -> None:
    actual = {analysis.reference: analysis.status.value for analysis in engine.analyses()}
    assert actual == EXPECTED_STATUS


def test_alerts_are_generated_for_every_non_ok_product(engine: StockIntelligenceEngine) -> None:
    alerts = engine.list_alerts()
    assert len(alerts) == 7  # 8 produits, 1 seul OK
    by_reference = {alert.product_reference: alert for alert in alerts}
    assert by_reference["PER-18V"].type.value == "RUPTURE"
    assert by_reference["PER-18V"].level.value == "CRITIQUE"
    assert by_reference["VIS-4X40"].type.value == "SURSTOCK"
    assert "CIM-50" not in by_reference
    assert all(alert.justification for alert in alerts)
    assert alerts[0].priority_score >= alerts[-1].priority_score


def test_recommendations_only_for_shortage_products(engine: StockIntelligenceEngine) -> None:
    references = {r.product_reference for r in engine.list_recommendations()}
    assert references == {"PER-18V", "PEI-5L", "SCI-JS", "MAR-500", "TOU-PLAT"}


def test_kpis_are_coherent(engine: StockIntelligenceEngine) -> None:
    kpis = engine.kpis()
    assert kpis.products_analyzed == 8
    assert kpis.active_alerts == 7
    assert kpis.products_rupture == 1
    assert kpis.products_risk == 2
    assert kpis.products_overstock == 2
    assert kpis.pending_recommendations == 5
    assert kpis.alerts_by_level["CRITIQUE"] == 3
    assert kpis.stock_value > 0
    assert kpis.stockout_rate == pytest.approx(1 / 8)
    assert kpis.top_priorities[0]["reference"] == "PER-18V"


def test_alert_is_resolved_automatically_after_restock(engine: StockIntelligenceEngine) -> None:
    alert = next(a for a in engine.list_alerts() if a.product_reference == "PER-18V")
    product = engine.repository.product(alert.product_id)
    assert product is not None
    engine.repository.add_product(product.model_copy(update={"current_stock": 5000}))
    engine.run(AS_OF)

    refreshed = engine.get_alert(alert.id)
    assert refreshed.status is AlertStatus.RESOLUE
    assert refreshed.resolved_at is not None


def test_alert_status_workflow(engine: StockIntelligenceEngine) -> None:
    alert = next(a for a in engine.list_alerts() if a.product_reference == "PEI-5L")
    seen = engine.set_alert_status(alert.id, AlertStatus.VUE)
    assert seen.status is AlertStatus.VUE
    treated = engine.set_alert_status(alert.id, AlertStatus.TRAITEE, "Commande passee")
    assert treated.status is AlertStatus.TRAITEE
    assert treated.history[-1]["comment"] == "Commande passee"

    with pytest.raises(InvalidTransitionError):
        engine.set_alert_status(alert.id, AlertStatus.RESOLUE)


def test_decision_is_preserved_across_recalculations(engine: StockIntelligenceEngine) -> None:
    recommendation = next(
        r for r in engine.list_recommendations() if r.product_reference == "PER-18V"
    )
    validated = engine.validate_recommendation(
        recommendation.id, quantity=120.0, comment="Quantite negociee"
    )
    assert validated.status is RecommendationStatus.MODIFIEE
    assert validated.validated_quantity == 120.0

    engine.run(AS_OF)
    after = engine.get_recommendation(recommendation.id)
    assert after.status is RecommendationStatus.MODIFIEE
    assert after.validated_quantity == 120.0
    assert after.recommended_quantity != 120.0  # le recalcul continue d'informer


def test_reject_then_validate_is_forbidden(engine: StockIntelligenceEngine) -> None:
    recommendation = next(r for r in engine.list_recommendations() if r.product_reference == "MAR-500")
    rejected = engine.reject_recommendation(recommendation.id, "Fournisseur en rupture")
    assert rejected.status is RecommendationStatus.REJETEE
    with pytest.raises(InvalidTransitionError):
        engine.validate_recommendation(recommendation.id)


def test_grouping_and_csv_export(engine: StockIntelligenceEngine) -> None:
    groups = engine.grouped_recommendations()
    assert groups
    assert all(group.items for group in groups)
    supplier_ids = {group.supplier_id for group in groups}
    assert "S1" in supplier_ids and "S2" in supplier_ids

    csv_text = engine.export_recommendations_csv()
    assert "PER-18V" in csv_text
    assert "quantite_recommandee" in csv_text
    assert len([line for line in csv_text.splitlines() if line.strip()]) == 6


def test_unknown_resources_raise_not_found(engine: StockIntelligenceEngine) -> None:
    with pytest.raises(NotFoundError):
        engine.get_analysis("UNKNOWN")
    with pytest.raises(NotFoundError):
        engine.get_alert("UNKNOWN")
    with pytest.raises(NotFoundError):
        engine.get_recommendation("UNKNOWN")


def test_new_product_falls_back_on_forecasts() -> None:
    repository = InMemoryRepository.from_records(
        products=[
            {
                "id": "NEW",
                "reference": "NEW-1",
                "designation": "Nouveau produit",
                "lead_time_days": 10,
                "current_stock": 5,
                "unit_price": 50,
            }
        ],
        forecasts=[
            point.model_dump(mode="json") for point in make_forecasts(2.0, product_id="NEW")
        ],
    )
    stock_engine = StockIntelligenceEngine(repository, Thresholds(), clock=CLOCK)
    result = stock_engine.run(AS_OF)
    analysis = result.analyses[0]
    assert analysis.demand.source == "FORECAST"
    assert analysis.status is StockStatus.RISQUE_RUPTURE
    assert analysis.notes


def test_empty_catalogue_is_supported() -> None:
    stock_engine = StockIntelligenceEngine(InMemoryRepository(), Thresholds(), clock=CLOCK)
    result = stock_engine.run(AS_OF)
    assert result.analyses == []
    assert result.kpis.products_analyzed == 0
    assert result.kpis.rotation_rate is None
