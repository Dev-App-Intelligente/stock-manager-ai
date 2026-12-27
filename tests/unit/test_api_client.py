"""Tests du client HTTP M5 sans dépendre des services réellement démarrés."""

from unittest.mock import patch

import pytest
import requests
from services import api_client


class FakeResponse:
    def __init__(self, *, payload=None, status_code=200, text="", content=b"", headers=None):
        self._payload = payload
        self.status_code = status_code
        self.text = text
        self.content = content
        self.headers = headers or {"content-type": "application/json"}

    @property
    def ok(self):
        return self.status_code < 400

    def json(self):
        if self._payload is None:
            raise ValueError("pas de JSON")
        return self._payload


@pytest.fixture(autouse=True)
def fixed_urls(monkeypatch):
    """Fige les adresses pour rendre les assertions indépendantes du .env local."""
    monkeypatch.setattr(api_client, "API_BASE_URL", "http://m1.test")
    monkeypatch.setattr(api_client, "M4_API_BASE_URL", "http://m4.test")


def test_get_health_calls_m1_health():
    with patch.object(api_client.requests, "get", return_value=FakeResponse(payload={"status": "ok"})) as get:
        assert api_client.get_health() == {"status": "ok"}

    get.assert_called_once_with("http://m1.test/health", params=None, timeout=api_client.TIMEOUT_SECONDS)


def test_get_products_forwards_search_and_returns_list():
    produits = [{"reference": "10002"}]
    with patch.object(api_client.requests, "get", return_value=FakeResponse(payload=produits)) as get:
        assert api_client.get_products(recherche="ali") == produits

    get.assert_called_once_with(
        "http://m1.test/produits", params={"recherche": "ali"}, timeout=api_client.TIMEOUT_SECONDS
    )


def test_get_products_omits_empty_search():
    with patch.object(api_client.requests, "get", return_value=FakeResponse(payload=[])) as get:
        api_client.get_products(recherche="")

    get.assert_called_once_with("http://m1.test/produits", params=None, timeout=api_client.TIMEOUT_SECONDS)


def test_get_products_rejects_unexpected_format():
    with patch.object(api_client.requests, "get", return_value=FakeResponse(payload={"detail": "objet"})):
        with pytest.raises(api_client.ApiError, match="Format inattendu"):
            api_client.get_products()


def test_get_stock_state_filters_only_provided_values():
    with patch.object(api_client.requests, "get", return_value=FakeResponse(payload=[])) as get:
        api_client.get_stock_state(categorie="Informatique", fournisseur="")

    get.assert_called_once_with(
        "http://m1.test/stock/etat",
        params={"categorie": "Informatique"},
        timeout=api_client.TIMEOUT_SECONDS,
    )


def test_get_stock_state_rejects_unexpected_format():
    with patch.object(api_client.requests, "get", return_value=FakeResponse(payload="texte")):
        with pytest.raises(api_client.ApiError, match="état du stock"):
            api_client.get_stock_state()


def test_get_recent_movements_sends_limit():
    with patch.object(api_client.requests, "get", return_value=FakeResponse(payload=[])) as get:
        api_client.get_recent_movements(limit=3)

    get.assert_called_once_with(
        "http://m1.test/mouvements", params={"limit": 3}, timeout=api_client.TIMEOUT_SECONDS
    )


def test_generate_forecasts_posts_contract_payload():
    payload = {"previsions": []}
    with patch.object(api_client.requests, "post", return_value=FakeResponse(payload=payload)) as post:
        assert api_client.generate_forecasts(product_ids=["10002"], horizon=14, freq="W") == payload

    post.assert_called_once_with(
        "http://m1.test/api/forecasts/generate",
        json={"product_ids": ["10002"], "horizon": 14, "freq": "W"},
        timeout=api_client.TIMEOUT_SECONDS,
    )


def test_get_product_forecast_encodes_product_id():
    with patch.object(api_client.requests, "get", return_value=FakeResponse(payload={})) as get:
        api_client.get_product_forecast("10002/R", horizon=7)

    get.assert_called_once_with(
        "http://m1.test/api/forecasts/10002%2FR",
        params={"horizon": 7},
        timeout=api_client.TIMEOUT_SECONDS,
    )


def test_get_forecast_metrics_without_product_filter():
    with patch.object(api_client.requests, "get", return_value=FakeResponse(payload=[])) as get:
        api_client.get_forecast_metrics()

    get.assert_called_once_with(
        "http://m1.test/api/forecasts/metrics", params=None, timeout=api_client.TIMEOUT_SECONDS
    )


def test_start_ml_retrain_posts_to_admin_route():
    with patch.object(api_client.requests, "post", return_value=FakeResponse(payload={"status": "running"})) as post:
        assert api_client.start_ml_retrain() == {"status": "running"}

    post.assert_called_once_with(
        "http://m1.test/api/forecasts/retrain",
        json={},
        timeout=api_client.TIMEOUT_SECONDS,
    )


def test_get_ml_retrain_status_rejects_non_object():
    with (
        patch.object(api_client.requests, "get", return_value=FakeResponse(payload=[])),
        pytest.raises(api_client.ApiError, match="état du réentraînement"),
    ):
        api_client.get_ml_retrain_status()


def test_forecast_501_is_reported_as_api_error():
    """M3 n'est pas encore implémenté : le client doit remonter l'erreur, pas inventer de données."""
    response = FakeResponse(status_code=501, payload={"detail": "Not implemented"})
    with patch.object(api_client.requests, "post", return_value=response):
        with pytest.raises(api_client.ApiError, match=r"API \(501\) : Not implemented"):
            api_client.generate_forecasts()


def test_http_error_uses_json_detail():
    response = FakeResponse(status_code=404, payload={"detail": "Produit inconnu"})
    with patch.object(api_client.requests, "get", return_value=response):
        with pytest.raises(api_client.ApiError, match=r"API \(404\) : Produit inconnu"):
            api_client.get_health()


def test_http_error_falls_back_to_text_body():
    response = FakeResponse(status_code=500, payload=None, text="Erreur interne")
    with patch.object(api_client.requests, "get", return_value=response):
        with pytest.raises(api_client.ApiError, match="Erreur interne"):
            api_client.get_health()


def test_connection_error_is_wrapped():
    with patch.object(
        api_client.requests, "get", side_effect=requests.ConnectionError("connexion refusée")
    ):
        with pytest.raises(api_client.ApiError, match="Impossible de contacter l'API"):
            api_client.get_health()


def test_invalid_json_is_wrapped():
    with patch.object(api_client.requests, "get", return_value=FakeResponse(payload=None, text="<html>")):
        with pytest.raises(api_client.ApiError, match="réponse JSON invalide"):
            api_client.get_health()


def test_m4_kpis_uses_m4_base_url():
    with patch.object(api_client.requests, "request", return_value=FakeResponse(payload={"alertes": 0})) as request:
        assert api_client.get_m4_kpis() == {"alertes": 0}

    request.assert_called_once_with(
        "GET",
        "http://m4.test/api/v1/stock-intelligence/kpis",
        params=None,
        json=None,
        timeout=api_client.TIMEOUT_SECONDS,
    )


def test_m4_alerts_forwards_filters():
    with patch.object(api_client.requests, "request", return_value=FakeResponse(payload=[])) as request:
        api_client.get_m4_alerts(level="critique", status="")

    request.assert_called_once_with(
        "GET",
        "http://m4.test/api/v1/alerts",
        params={"level": "critique"},
        json=None,
        timeout=api_client.TIMEOUT_SECONDS,
    )


def test_m4_alerts_rejects_unexpected_format():
    with patch.object(api_client.requests, "request", return_value=FakeResponse(payload={"alertes": []})):
        with pytest.raises(api_client.ApiError, match="alertes M4"):
            api_client.get_m4_alerts()


def test_update_alert_status_encodes_id_and_sends_patch():
    with patch.object(api_client.requests, "request", return_value=FakeResponse(payload={})) as request:
        api_client.update_m4_alert_status("AL/1", "traitee", comment="Commande passée")

    request.assert_called_once_with(
        "PATCH",
        "http://m4.test/api/v1/alerts/AL%2F1/status",
        params=None,
        json={"status": "traitee", "comment": "Commande passée"},
        timeout=api_client.TIMEOUT_SECONDS,
    )


def test_m4_recommendations_csv_returns_bytes():
    response = FakeResponse(content=b"a,b\n1,2\n", headers={"content-type": "text/csv; charset=utf-8"})
    with patch.object(api_client.requests, "request", return_value=response):
        assert api_client.get_m4_recommendations_csv() == b"a,b\n1,2\n"


def test_m4_recommendations_csv_rejects_json():
    with patch.object(api_client.requests, "request", return_value=FakeResponse(payload=[])):
        with pytest.raises(api_client.ApiError, match="Format CSV inattendu"):
            api_client.get_m4_recommendations_csv()


def test_validate_recommendation_keeps_provided_fields_and_omits_none():
    with patch.object(api_client.requests, "request", return_value=FakeResponse(payload={})) as request:
        api_client.validate_m4_recommendation("R-1", quantity=12, order_date=None, comment="")

    request.assert_called_once_with(
        "POST",
        "http://m4.test/api/v1/recommendations/R-1/validate",
        params=None,
        json={"quantity": 12, "comment": ""},
        timeout=api_client.TIMEOUT_SECONDS,
    )


def test_reject_recommendation_without_reason_sends_empty_payload():
    with patch.object(api_client.requests, "request", return_value=FakeResponse(payload={})) as request:
        api_client.reject_m4_recommendation("R-1")

    request.assert_called_once_with(
        "POST",
        "http://m4.test/api/v1/recommendations/R-1/reject",
        params=None,
        json={},
        timeout=api_client.TIMEOUT_SECONDS,
    )


def test_m4_error_is_labelled_and_keeps_detail():
    response = FakeResponse(status_code=422, payload={"detail": "statut invalide"})
    with patch.object(api_client.requests, "request", return_value=response):
        with pytest.raises(api_client.ApiError, match=r"API M4 \(422\) : statut invalide"):
            api_client.get_m4_kpis()


def test_m4_connection_error_is_wrapped():
    with patch.object(
        api_client.requests, "request", side_effect=requests.Timeout("délai dépassé")
    ):
        with pytest.raises(api_client.ApiError, match="Impossible de contacter l'API M4"):
            api_client.get_m4_kpis()


def test_m4_settings_get_and_update():
    settings = {"service_level": 0.95, "max_coverage_days": 60.0}
    with patch.object(api_client.requests, "request", return_value=FakeResponse(payload=settings)) as request:
        assert api_client.get_m4_settings() == settings
    request.assert_called_once_with(
        "GET",
        "http://m4.test/api/v1/stock-intelligence/settings",
        params=None,
        json=None,
        timeout=api_client.TIMEOUT_SECONDS,
    )

    with patch.object(api_client.requests, "request", return_value=FakeResponse(payload=settings)) as request:
        assert api_client.update_m4_settings({"service_level": 0.9}) == settings
    request.assert_called_once_with(
        "PUT",
        "http://m4.test/api/v1/stock-intelligence/settings",
        params=None,
        json={"service_level": 0.9},
        timeout=api_client.TIMEOUT_SECONDS,
    )


def test_update_m4_alert_status_accepts_traitee():
    with patch.object(api_client.requests, "request", return_value=FakeResponse(payload={})) as request:
        api_client.update_m4_alert_status("AL-1", "TRAITEE", comment="Fait")
    request.assert_called_once_with(
        "PATCH",
        "http://m4.test/api/v1/alerts/AL-1/status",
        params=None,
        json={"status": "TRAITEE", "comment": "Fait"},
        timeout=api_client.TIMEOUT_SECONDS,
    )


def test_movements_filters_and_creation():
    with patch.object(api_client.requests, "get", return_value=FakeResponse(payload=[])) as get:
        api_client.get_movements(
            id_produit=2,
            type_mouvement="sortie",
            date_debut="2026-01-01",
            date_fin="2026-01-31",
            limit=50,
            offset=10,
        )
    get.assert_called_once_with(
        "http://m1.test/mouvements",
        params={
            "limit": 50,
            "offset": 10,
            "id_produit": 2,
            "type": "sortie",
            "date_debut": "2026-01-01",
            "date_fin": "2026-01-31",
        },
        timeout=api_client.TIMEOUT_SECONDS,
    )

    payload = {"id_produit": 2, "type": "entree", "quantite": 5, "date_mouvement": "2026-01-01T00:00:00"}
    created = {"id": 12, "stock_produit_apres": 15}
    with patch.object(api_client.requests, "post", return_value=FakeResponse(payload=created)) as post:
        assert api_client.create_movement(payload) == created
    post.assert_called_once_with("http://m1.test/mouvements", json=payload, timeout=api_client.TIMEOUT_SECONDS)


def test_login_and_bearer_headers():
    response_payload = {"access_token": "tok", "user": {"id": 1, "role": "admin"}}
    with patch.object(api_client.requests, "post", return_value=FakeResponse(payload=response_payload)) as post:
        assert api_client.login("admin@stock.local", "admin123") == response_payload
    post.assert_called_once_with(
        "http://m1.test/auth/login",
        json={"email": "admin@stock.local", "password": "admin123"},
        timeout=api_client.TIMEOUT_SECONDS,
    )

    api_client.set_auth_token("tok")
    try:
        with patch.object(api_client.requests, "get", return_value=FakeResponse(payload=[])) as get:
            api_client.get_products()
        get.assert_called_once_with(
            "http://m1.test/produits",
            params=None,
            timeout=api_client.TIMEOUT_SECONDS,
            headers={"Authorization": "Bearer tok"},
        )
        with patch.object(api_client.requests, "get", return_value=FakeResponse(payload={"id": 1})) as get:
            api_client.get_me()
        get.assert_called_once_with(
            "http://m1.test/auth/me",
            headers={"Authorization": "Bearer tok"},
            timeout=api_client.TIMEOUT_SECONDS,
        )
        with patch.object(api_client.requests, "get", return_value=FakeResponse(payload={"id": 1})) as get:
            api_client.get_me("other")
        get.assert_called_once_with(
            "http://m1.test/auth/me",
            headers={"Authorization": "Bearer other"},
            timeout=api_client.TIMEOUT_SECONDS,
        )
    finally:
        api_client.set_auth_token(None)


def test_users_and_journal_calls():
    users = [{"id": 1, "email": "admin@stock.local"}]
    with patch.object(api_client.requests, "get", return_value=FakeResponse(payload=users)) as get:
        assert api_client.get_users() == users
    get.assert_called_once_with("http://m1.test/utilisateurs", params=None, timeout=api_client.TIMEOUT_SECONDS)

    created = {"id": 2, "email": "new@stock.local"}
    payload = {"nom": "Nouveau", "email": "new@stock.local", "password": "secret1", "role": "gestionnaire_stock"}
    with patch.object(api_client.requests, "post", return_value=FakeResponse(payload=created)) as post:
        assert api_client.create_user(payload) == created
    post.assert_called_once_with("http://m1.test/utilisateurs", json=payload, timeout=api_client.TIMEOUT_SECONDS)

    updated = {"id": 2, "actif": False}
    with patch.object(api_client.requests, "put", return_value=FakeResponse(payload=updated)) as put:
        assert api_client.update_user(2, {"actif": False}) == updated
    put.assert_called_once_with(
        "http://m1.test/utilisateurs/2", json={"actif": False}, timeout=api_client.TIMEOUT_SECONDS
    )

    entries = [{"id": 1, "action": "CREATION_PRODUIT"}]
    with patch.object(api_client.requests, "get", return_value=FakeResponse(payload=entries)) as get:
        assert api_client.get_journal(action="CREATION_PRODUIT", limit=20) == entries
    get.assert_called_once_with(
        "http://m1.test/journal",
        params={"limit": 20, "action": "CREATION_PRODUIT"},
        timeout=api_client.TIMEOUT_SECONDS,
    )

    entry = {"id": 5, "action": "TEST"}
    with patch.object(api_client.requests, "post", return_value=FakeResponse(payload=entry)) as post:
        assert api_client.log_action("TEST", "produit", id_entite=3, details={"x": 1}, id_utilisateur=2) == entry
    post.assert_called_once_with(
        "http://m1.test/journal",
        json={"action": "TEST", "entite": "produit", "id_entite": 3, "details": {"x": 1}, "id_utilisateur": 2},
        timeout=api_client.TIMEOUT_SECONDS,
    )


def test_empty_success_body_returns_empty_dict():
    class EmptyResponse(FakeResponse):
        def json(self):
            raise ValueError("vide")

    with patch.object(api_client.requests, "get", return_value=FakeResponse(payload={"ok": 1})):
        assert api_client.get_health() == {"ok": 1}
    with patch.object(api_client.requests, "post", return_value=EmptyResponse(payload=None, content=b"")):
        assert api_client.create_product({"reference": "X"}) == {}


def test_m4_requests_include_bearer_token_when_authenticated():
    api_client.set_auth_token("jeton-m4")
    try:
        with patch.object(api_client.requests, "request", return_value=FakeResponse(payload={})) as request:
            api_client.get_m4_kpis()
    finally:
        api_client.set_auth_token(None)

    request.assert_called_once_with(
        "GET",
        "http://m4.test/api/v1/stock-intelligence/kpis",
        params=None,
        json=None,
        timeout=api_client.TIMEOUT_SECONDS,
        headers={"Authorization": "Bearer jeton-m4"},
    )


def test_get_products_all_pages_iterates_until_short_page():
    pages = [
        [{"id": 1}, {"id": 2}],
        [{"id": 3}],
    ]
    with patch.object(api_client.requests, "get", side_effect=[FakeResponse(payload=page) for page in pages]) as get:
        result = api_client.get_products(all_pages=True, limit=2, inclure_archives=True)

    assert result == [{"id": 1}, {"id": 2}, {"id": 3}]
    assert get.call_count == 2
    first_params = get.call_args_list[0].kwargs["params"]
    second_params = get.call_args_list[1].kwargs["params"]
    assert first_params == {"inclure_archives": True, "limit": 2, "offset": 0}
    assert second_params == {"inclure_archives": True, "limit": 2, "offset": 2}
