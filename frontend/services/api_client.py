"""Client HTTP pour communiquer avec le backend FastAPI."""

import os
from typing import Any
from urllib.parse import quote

import requests
from dotenv import load_dotenv


load_dotenv()
API_BASE_URL = os.getenv("STOCK_API_URL", "http://localhost:8000").rstrip("/")
M4_API_BASE_URL = os.getenv("M4_API_URL", "http://localhost:8001").rstrip("/")
TIMEOUT_SECONDS = 5


class ApiError(RuntimeError):
    """Erreur de communication avec l'API."""


def _get(path: str, params: dict[str, Any] | None = None) -> Any:
    url = f"{API_BASE_URL}{path}"
    try:
        response = requests.get(url, params=params, timeout=TIMEOUT_SECONDS)
        if not response.ok:
            try:
                detail = response.json().get("detail", response.text)
            except ValueError:
                detail = response.text
            raise ApiError(f"API ({response.status_code}) : {detail}")
        return response.json()
    except ApiError:
        raise
    except requests.RequestException as exc:
        raise ApiError(f"Impossible de contacter l'API ({url}) : {exc}") from exc
    except ValueError as exc:
        raise ApiError(f"L'API a renvoyé une réponse JSON invalide pour {path}.") from exc


def _post(path: str, payload: dict[str, Any]) -> Any:
    url = f"{API_BASE_URL}{path}"
    try:
        response = requests.post(url, json=payload, timeout=TIMEOUT_SECONDS)
        if not response.ok:
            try:
                detail = response.json().get("detail", response.text)
            except ValueError:
                detail = response.text
            raise ApiError(f"API ({response.status_code}) : {detail}")
        return response.json()
    except requests.RequestException as exc:
        raise ApiError(f"Impossible de contacter l'API ({url}) : {exc}") from exc
    except ValueError as exc:
        raise ApiError(f"L'API a renvoyé une réponse JSON invalide pour {path}.") from exc


def _m4_request(
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    payload: dict[str, Any] | None = None,
) -> Any:
    url = f"{M4_API_BASE_URL}{path}"
    try:
        response = requests.request(
            method, url, params=params, json=payload, timeout=TIMEOUT_SECONDS
        )
        if not response.ok:
            try:
                detail = response.json().get("detail", response.text)
            except ValueError:
                detail = response.text
            raise ApiError(f"API M4 ({response.status_code}) : {detail}")
        if "text/csv" in response.headers.get("content-type", ""):
            return response.content
        return response.json()
    except ApiError:
        raise
    except requests.RequestException as exc:
        raise ApiError(f"Impossible de contacter l'API M4 ({url}) : {exc}") from exc
    except ValueError as exc:
        raise ApiError(f"L'API M4 a renvoyé une réponse invalide pour {path}.") from exc


def get_health() -> dict[str, Any]:
    return _get("/health")


def get_products(*, recherche: str | None = None) -> list[dict[str, Any]]:
    params = {"recherche": recherche} if recherche else None
    result = _get("/produits", params=params)
    if not isinstance(result, list):
        raise ApiError("Format inattendu reçu pour la liste des produits.")
    return result


def get_stock_summary() -> dict[str, Any]:
    return _get("/stock/resume")


def get_stock_state(
    *, categorie: str | None = None, fournisseur: str | None = None
) -> list[dict[str, Any]]:
    params = {
        key: value
        for key, value in {"categorie": categorie, "fournisseur": fournisseur}.items()
        if value
    }
    result = _get("/stock/etat", params=params)
    if not isinstance(result, list):
        raise ApiError("Format inattendu reçu pour l'état du stock.")
    return result


def get_recent_movements(limit: int = 6) -> list[dict[str, Any]]:
    result = _get("/mouvements", params={"limit": limit})
    if not isinstance(result, list):
        raise ApiError("Format inattendu reçu pour l'historique des mouvements.")
    return result


def generate_forecasts(
    *, product_ids: list[str] | None = None, horizon: int = 30, freq: str = "D"
) -> dict[str, Any]:
    return _post(
        "/api/forecasts/generate",
        {"product_ids": product_ids, "horizon": horizon, "freq": freq},
    )


def get_product_forecast(product_id: str, horizon: int = 30) -> dict[str, Any]:
    encoded_id = quote(product_id, safe="")
    return _get(f"/api/forecasts/{encoded_id}", params={"horizon": horizon})


def get_forecast_metrics(product_id: str | None = None) -> list[dict[str, Any]]:
    params = {"product_id": product_id} if product_id else None
    result = _get("/api/forecasts/metrics", params=params)
    if not isinstance(result, list):
        raise ApiError("Format inattendu reçu pour les métriques de prévision.")
    return result


def get_m4_kpis() -> dict[str, Any]:
    return _m4_request("GET", "/api/v1/stock-intelligence/kpis")


def get_m4_alerts(
    *, level: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    params = {key: value for key, value in {"level": level, "status": status}.items() if value}
    result = _m4_request("GET", "/api/v1/alerts", params=params or None)
    if not isinstance(result, list):
        raise ApiError("Format inattendu reçu pour les alertes M4.")
    return result


def update_m4_alert_status(
    alert_id: str, status: str, comment: str | None = None
) -> dict[str, Any]:
    return _m4_request(
        "PATCH",
        f"/api/v1/alerts/{quote(alert_id, safe='')}/status",
        payload={"status": status, "comment": comment},
    )


def get_m4_recommendations(status: str | None = None) -> list[dict[str, Any]]:
    params = {"status": status} if status else None
    result = _m4_request("GET", "/api/v1/recommendations", params=params)
    if not isinstance(result, list):
        raise ApiError("Format inattendu reçu pour les recommandations M4.")
    return result


def get_m4_recommendations_csv() -> bytes:
    result = _m4_request("GET", "/api/v1/recommendations/export.csv")
    if not isinstance(result, bytes):
        raise ApiError("Format CSV inattendu reçu pour les recommandations M4.")
    return result


def validate_m4_recommendation(
    recommendation_id: str,
    *,
    quantity: float | None = None,
    order_date: str | None = None,
    comment: str | None = None,
) -> dict[str, Any]:
    payload = {
        key: value
        for key, value in {
            "quantity": quantity,
            "order_date": order_date,
            "comment": comment,
        }.items()
        if value is not None
    }
    return _m4_request(
        "POST",
        f"/api/v1/recommendations/{quote(recommendation_id, safe='')}/validate",
        payload=payload,
    )


def reject_m4_recommendation(recommendation_id: str, motif: str | None = None) -> dict[str, Any]:
    return _m4_request(
        "POST",
        f"/api/v1/recommendations/{quote(recommendation_id, safe='')}/reject",
        payload={"motif": motif} if motif else {},
    )
