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
    produits = [{"reference": "ALI-001"}]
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
        assert api_client.generate_forecasts(product_ids=["ALI-001"], horizon=14, freq="W") == payload

    post.assert_called_once_with(
        "http://m1.test/api/forecasts/generate",
        json={"product_ids": ["ALI-001"], "horizon": 14, "freq": "W"},
        timeout=api_client.TIMEOUT_SECONDS,
    )


def test_get_product_forecast_encodes_product_id():
    with patch.object(api_client.requests, "get", return_value=FakeResponse(payload={})) as get:
        api_client.get_product_forecast("P/001", horizon=7)

    get.assert_called_once_with(
        "http://m1.test/api/forecasts/P%2F001",
        params={"horizon": 7},
        timeout=api_client.TIMEOUT_SECONDS,
    )


def test_get_forecast_metrics_without_product_filter():
    with patch.object(api_client.requests, "get", return_value=FakeResponse(payload=[])) as get:
        api_client.get_forecast_metrics()

    get.assert_called_once_with(
        "http://m1.test/api/forecasts/metrics", params=None, timeout=api_client.TIMEOUT_SECONDS
    )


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
