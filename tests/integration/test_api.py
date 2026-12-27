"""Tests d'integration de l'API FastAPI du module M4."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from support import AS_OF, make_forecasts, make_movements, make_product

from inventory_intelligence.api.app import create_app
from inventory_intelligence.config import Thresholds
from inventory_intelligence.engine import StockIntelligenceEngine
from inventory_intelligence.repository import InMemoryRepository

CLOCK = lambda: datetime(2026, 6, 1, 9, 30, tzinfo=UTC)  # noqa: E731


@pytest.fixture()
def seed_m4_users() -> Iterator[None]:
    """Crée dans ``utilisateurs`` (table partagée M1/M4) les comptes utilisés
    par les jetons du test RBAC M4 : le module M4 vérifie désormais en base
    que l'utilisateur du jeton existe et est actif."""
    import bcrypt
    import psycopg2

    from inventory_intelligence.storage import database_url_from_env

    url = database_url_from_env()
    comptes = [
        (10, "direction-m4@test.local", "direction"),
        (11, "gestion-m4@test.local", "gestionnaire_stock"),
        (12, "achats-m4@test.local", "responsable_achats"),
    ]
    hache = bcrypt.hashpw(b"AuditPass123!", bcrypt.gensalt()).decode()
    inseres: list[int] = []
    with psycopg2.connect(url) as conn, conn.cursor() as cur:
        for user_id, email, role in comptes:
            cur.execute("SELECT 1 FROM utilisateurs WHERE id = %s", (user_id,))
            if cur.fetchone() is None:
                cur.execute(
                    """
                    INSERT INTO utilisateurs (id, nom, email, mot_de_passe_hache, role, actif)
                    VALUES (%s, %s, %s, %s, %s, TRUE)
                    """,
                    (user_id, f"Test M4 {role}", email, hache, role),
                )
                inseres.append(user_id)
    yield
    if inseres:
        with psycopg2.connect(url) as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM utilisateurs WHERE id = ANY(%s)", (inseres,))


def _engine() -> StockIntelligenceEngine:
    products = [
        make_product(
            id="P-RUP",
            reference="RUP-1",
            designation="Produit en rupture",
            supplier_id="S1",
            supplier_name="Fournisseur A",
            unit_price=100.0,
            lead_time_days=7,
            current_stock=0.0,
            pack_size=1,
            min_order_qty=1,
        ),
        make_product(
            id="P-OK",
            reference="OK-1",
            designation="Produit sain",
            supplier_id="S2",
            supplier_name="Fournisseur B",
            unit_price=50.0,
            lead_time_days=7,
            current_stock=500.0,
        ),
        make_product(
            id="P-OVER",
            reference="OVER-1",
            designation="Produit en surstock",
            supplier_id="S1",
            supplier_name="Fournisseur A",
            unit_price=35.0,
            lead_time_days=15,
            current_stock=900.0,
        ),
    ]
    movements = [
        *make_movements(10.0, product_id="P-RUP"),
        *make_movements(10.0, product_id="P-OK"),
        *make_movements(2.0, product_id="P-OVER"),
    ]
    forecasts = [
        *make_forecasts(10.0, product_id="P-RUP"),
        *make_forecasts(10.0, product_id="P-OK"),
        *make_forecasts(2.0, product_id="P-OVER"),
    ]
    repository = InMemoryRepository.from_records(
        products=[p.model_dump(mode="json") for p in products],
        movements=[m.model_dump(mode="json") for m in movements],
        forecasts=[f.model_dump(mode="json") for f in forecasts],
    )
    engine = StockIntelligenceEngine(repository, Thresholds(), clock=CLOCK)
    engine.run(AS_OF)
    return engine


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(engine=_engine()))


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["module"] == "stock-intelligence"


def test_kpis(client: TestClient) -> None:
    response = client.get("/api/v1/stock-intelligence/kpis")
    assert response.status_code == 200
    payload = response.json()
    assert payload["products_analyzed"] == 3
    assert payload["products_rupture"] == 1
    assert payload["products_overstock"] == 1
    assert payload["active_alerts"] == 2


def test_analysis_list_and_filters(client: TestClient) -> None:
    all_analyses = client.get("/api/v1/stock-intelligence/analysis")
    assert all_analyses.status_code == 200
    assert len(all_analyses.json()) == 3

    ruptures = client.get("/api/v1/stock-intelligence/analysis", params={"status": "RUPTURE"})
    assert [item["reference"] for item in ruptures.json()] == ["RUP-1"]

    empty = client.get("/api/v1/stock-intelligence/analysis", params={"category": "Inconnue"})
    assert empty.json() == []


def test_analysis_detail_and_unknown_product(client: TestClient) -> None:
    response = client.get("/api/v1/stock-intelligence/analysis/P-OVER")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "SURSTOCK"
    assert payload["explanation"]["formulas"]["safety_stock"]
    assert payload["projection"]

    missing = client.get("/api/v1/stock-intelligence/analysis/INCONNU")
    assert missing.status_code == 404


def test_alerts_listing_and_filters(client: TestClient) -> None:
    response = client.get("/api/v1/alerts")
    assert response.status_code == 200
    assert len(response.json()) == 2

    critical = client.get("/api/v1/alerts", params={"level": "CRITIQUE"}).json()
    assert len(critical) == 1
    assert critical[0]["type"] == "RUPTURE"
    assert "justification" in critical[0]
    assert "metrics" in critical[0]

    by_supplier = client.get("/api/v1/alerts", params={"supplier_id": "S1"}).json()
    assert len(by_supplier) == 2


def test_alert_status_update_and_forbidden_resolution(client: TestClient) -> None:
    alert = client.get("/api/v1/alerts").json()[0]
    updated = client.patch(f"/api/v1/alerts/{alert['id']}/status", json={"status": "VUE"})
    assert updated.status_code == 200
    assert updated.json()["status"] == "VUE"
    assert updated.json()["history"][-1]["event"] == "CHANGEMENT_STATUT"

    forbidden = client.patch(
        f"/api/v1/alerts/{alert['id']}/status", json={"status": "RESOLUE"}
    )
    assert forbidden.status_code == 409


def test_unknown_alert_returns_404(client: TestClient) -> None:
    assert client.get("/api/v1/alerts/inconnu").status_code == 404


def test_recommendations_listing(client: TestClient) -> None:
    response = client.get("/api/v1/recommendations")
    assert response.status_code == 200
    payload = response.json()
    assert len(payload) == 1
    assert payload[0]["product_reference"] == "RUP-1"
    assert payload[0]["urgency"] == "IMMEDIATE"
    assert payload[0]["recommended_quantity"] > 0
    assert payload[0]["explanation"]["protection_window_days"] == 14


def test_grouped_recommendations(client: TestClient) -> None:
    response = client.get("/api/v1/recommendations/grouped-by-supplier")
    assert response.status_code == 200
    groups = response.json()
    assert len(groups) == 1
    assert groups[0]["supplier_id"] == "S1"
    assert groups[0]["total_estimated_cost"] > 0


def test_csv_export(client: TestClient) -> None:
    response = client.get("/api/v1/recommendations/export.csv")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    assert "RUP-1" in response.text
    assert "quantite_recommandee" in response.text


def test_validate_recommendation(client: TestClient) -> None:
    recommendation = client.get("/api/v1/recommendations").json()[0]
    response = client.post(
        f"/api/v1/recommendations/{recommendation['id']}/validate",
        json={"quantity": 80, "comment": "Quantite ajustee"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "MODIFIEE"
    assert payload["validated_quantity"] == 80
    assert payload["comment"] == "Quantite ajustee"

    # Rejeter une proposition validee est interdit.
    rejected = client.post(f"/api/v1/recommendations/{recommendation['id']}/reject", json={})
    assert rejected.status_code == 409


def test_reject_recommendation(client: TestClient) -> None:
    recommendation = client.get("/api/v1/recommendations").json()[0]
    response = client.post(
        f"/api/v1/recommendations/{recommendation['id']}/reject",
        json={"motif": "Stock fournisseur indisponible"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "REJETEE"


def test_unknown_recommendation_returns_404(client: TestClient) -> None:
    assert client.get("/api/v1/recommendations/inconnue").status_code == 404


def test_run_endpoint_recalculates(client: TestClient) -> None:
    response = client.post("/api/v1/stock-intelligence/run", json={"as_of": "2026-06-02"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["as_of"] == "2026-06-02"
    assert len(payload["analyses"]) == 3


def test_auth_required_and_rbac_on_m4_routes(monkeypatch, seed_m4_users) -> None:
    from app.core.security import create_token

    monkeypatch.setenv("STOCK_REQUIRE_AUTH", "true")
    authed_client = TestClient(create_app(engine=_engine()))

    assert authed_client.get("/health").status_code == 200
    assert authed_client.get("/api/v1/stock-intelligence/kpis").status_code == 401
    assert authed_client.get(
        "/api/v1/stock-intelligence/kpis", headers={"Authorization": "Bearer invalide"}
    ).status_code == 401

    direction = {"Authorization": f"Bearer {create_token(10, 'direction@test.local', 'direction')}"}
    gestionnaire = {
        "Authorization": f"Bearer {create_token(11, 'gestion@test.local', 'gestionnaire_stock')}"
    }
    achats = {
        "Authorization": f"Bearer {create_token(12, 'achats@test.local', 'responsable_achats')}"
    }

    # Lecture autorisee pour tout role authentifie.
    assert authed_client.get("/api/v1/stock-intelligence/kpis", headers=direction).status_code == 200
    alerts = authed_client.get("/api/v1/alerts", headers=direction).json()
    recs = authed_client.get("/api/v1/recommendations", headers=direction).json()
    assert alerts and recs

    alert_id = alerts[0]["id"]
    rec_id = recs[0]["id"]
    assert authed_client.patch(
        f"/api/v1/alerts/{alert_id}/status", headers=direction, json={"status": "VUE"}
    ).status_code == 403
    assert authed_client.post(
        f"/api/v1/recommendations/{rec_id}/validate", headers=direction, json={}
    ).status_code == 403
    assert authed_client.put(
        "/api/v1/stock-intelligence/settings", headers=direction, json={"service_level": 0.94}
    ).status_code == 403
    assert authed_client.post(
        "/api/v1/stock-intelligence/run", headers=direction, json={}
    ).status_code == 403

    # Les roles autorises peuvent agir.
    updated = authed_client.patch(
        f"/api/v1/alerts/{alert_id}/status",
        headers=gestionnaire,
        json={"status": "VUE"},
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "VUE"

    validated = authed_client.post(
        f"/api/v1/recommendations/{rec_id}/validate",
        headers=achats,
        json={"comment": "Commande validee"},
    )
    assert validated.status_code == 200
    assert validated.json()["status"] == "VALIDEE"

    settings = authed_client.put(
        "/api/v1/stock-intelligence/settings",
        headers=achats,
        json={"service_level": 0.94},
    )
    assert settings.status_code == 200
    assert abs(settings.json()["service_level"] - 0.94) < 1e-9
