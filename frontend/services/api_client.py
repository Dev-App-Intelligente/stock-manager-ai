"""Client HTTP pour communiquer avec les backends FastAPI M1/M3 et M4."""

import os
from typing import Any
from urllib.parse import quote

import requests
from dotenv import load_dotenv

load_dotenv()
API_BASE_URL = os.getenv("STOCK_API_URL", "http://localhost:8000").rstrip("/")
M4_API_BASE_URL = os.getenv("M4_API_URL", "http://localhost:8001").rstrip("/")
TIMEOUT_SECONDS = int(os.getenv("API_TIMEOUT_SECONDS", "10"))

_AUTH_TOKEN: str | None = None


class ApiError(RuntimeError):
    """Erreur de communication avec l'API."""


def set_auth_token(token: str | None) -> None:
    """Définit le jeton Bearer envoyé aux API M1/M3 et M4 (None = anonyme)."""
    global _AUTH_TOKEN
    _AUTH_TOKEN = token


def _auth_headers() -> dict[str, str] | None:
    return {"Authorization": f"Bearer {_AUTH_TOKEN}"} if _AUTH_TOKEN else None


def _handle_error(response: requests.Response, label: str = "API") -> None:
    if response.ok:
        return
    try:
        detail = response.json().get("detail", response.text)
    except ValueError:
        detail = response.text
    raise ApiError(f"{label} ({response.status_code}) : {detail}")


def _request(
    method: str,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    payload: dict[str, Any] | None = None,
    label: str = "API",
    expect_csv: bool = False,
) -> Any:
    headers = _auth_headers()
    try:
        kwargs: dict[str, Any] = {"params": params, "timeout": TIMEOUT_SECONDS}
        if payload is not None:
            kwargs["json"] = payload
        if headers:
            kwargs["headers"] = headers
        response = requests.request(method, url, **kwargs)
        if not response.ok:
            _handle_error(response, label)
        if expect_csv or "text/csv" in response.headers.get("content-type", ""):
            return response.content
        if not response.content:
            return {}
        try:
            return response.json()
        except ValueError as exc:
            raise ApiError(f"L'API a renvoyé une réponse JSON invalide pour {url}.") from exc
    except ApiError:
        raise
    except requests.RequestException as exc:
        raise ApiError(f"Impossible de contacter {label} ({url}) : {exc}") from exc


def _get(path: str, params: dict[str, Any] | None = None) -> Any:
    url = f"{API_BASE_URL}{path}"
    try:
        kwargs: dict[str, Any] = {"params": params, "timeout": TIMEOUT_SECONDS}
        headers = _auth_headers()
        if headers:
            kwargs["headers"] = headers
        response = requests.get(url, **kwargs)
        _handle_error(response)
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
        kwargs: dict[str, Any] = {"json": payload, "timeout": TIMEOUT_SECONDS}
        headers = _auth_headers()
        if headers:
            kwargs["headers"] = headers
        response = requests.post(url, **kwargs)
        _handle_error(response)
        if response.content:
            try:
                return response.json()
            except ValueError as exc:
                raise ApiError(f"L'API a renvoyé une réponse JSON invalide pour {path}.") from exc
        try:
            return response.json()
        except ValueError:
            return {}
    except ApiError:
        raise
    except requests.RequestException as exc:
        raise ApiError(f"Impossible de contacter l'API ({url}) : {exc}") from exc


def _put(path: str, payload: dict[str, Any]) -> Any:
    url = f"{API_BASE_URL}{path}"
    try:
        kwargs: dict[str, Any] = {"json": payload, "timeout": TIMEOUT_SECONDS}
        headers = _auth_headers()
        if headers:
            kwargs["headers"] = headers
        response = requests.put(url, **kwargs)
        _handle_error(response)
        if response.content:
            try:
                return response.json()
            except ValueError as exc:
                raise ApiError(f"L'API a renvoyé une réponse JSON invalide pour {path}.") from exc
        try:
            return response.json()
        except ValueError:
            return {}
    except ApiError:
        raise
    except requests.RequestException as exc:
        raise ApiError(f"Impossible de contacter l'API ({url}) : {exc}") from exc


def _delete(path: str) -> Any:
    url = f"{API_BASE_URL}{path}"
    try:
        kwargs: dict[str, Any] = {"timeout": TIMEOUT_SECONDS}
        headers = _auth_headers()
        if headers:
            kwargs["headers"] = headers
        response = requests.delete(url, **kwargs)
        _handle_error(response)
        if not response.content:
            return {}
        try:
            return response.json()
        except ValueError:
            return {}
    except ApiError:
        raise
    except requests.RequestException as exc:
        raise ApiError(f"Impossible de contacter l'API ({url}) : {exc}") from exc


def _m4_request(
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    payload: dict[str, Any] | None = None,
) -> Any:
    url = f"{M4_API_BASE_URL}{path}"
    try:
        kwargs: dict[str, Any] = {
            "params": params,
            "json": payload,
            "timeout": TIMEOUT_SECONDS,
        }
        headers = _auth_headers()
        if headers:
            kwargs["headers"] = headers
        response = requests.request(method, url, **kwargs)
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


# ---------------------------------------------------------------------------
# M1 : santé, produits, référentiels, mouvements, auth, journal
# ---------------------------------------------------------------------------
def get_health() -> dict[str, Any]:
    return _get("/health")


def get_products(
    *,
    recherche: str | None = None,
    id_categorie: int | None = None,
    id_fournisseur: int | None = None,
    inclure_archives: bool = False,
    limit: int = 500,
    all_pages: bool = False,
) -> list[dict[str, Any]]:
    """Liste les produits.

    Par défaut, un seul appel (limite 500) est effectué. Avec ``all_pages=True``,
    le client parcourt toutes les pages pour obtenir le catalogue complet.
    """
    base_params: dict[str, Any] = {}
    if recherche:
        base_params["recherche"] = recherche
    if id_categorie is not None:
        base_params["id_categorie"] = id_categorie
    if id_fournisseur is not None:
        base_params["id_fournisseur"] = id_fournisseur
    if inclure_archives:
        base_params["inclure_archives"] = True

    if not all_pages:
        params = dict(base_params)
        if limit != 500:
            params["limit"] = limit
        if not params or set(params) == {"recherche"}:
            request_params = params or None
        else:
            request_params = params
        result = _get("/produits", params=request_params)
        if not isinstance(result, list):
            raise ApiError("Format inattendu reçu pour la liste des produits.")
        return result

    page_size = max(1, min(limit, 500))
    collected: list[dict[str, Any]] = []
    offset = 0
    while True:
        page_params = dict(base_params)
        page_params["limit"] = page_size
        page_params["offset"] = offset
        batch = _get("/produits", params=page_params)
        if not isinstance(batch, list):
            raise ApiError("Format inattendu reçu pour la liste des produits.")
        collected.extend(batch)
        if len(batch) < page_size:
            break
        offset += page_size
    return collected


def get_product(product_id: int) -> dict[str, Any]:
    return _get(f"/produits/{product_id}")


def create_product(payload: dict[str, Any]) -> dict[str, Any]:
    return _post("/produits", payload)


def update_product(product_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    return _put(f"/produits/{product_id}", payload)


def archive_product(product_id: int) -> dict[str, Any]:
    return _post(f"/produits/{product_id}/archiver", {})


def restore_product(product_id: int) -> dict[str, Any]:
    return _post(f"/produits/{product_id}/restaurer", {})


def get_categories() -> list[dict[str, Any]]:
    result = _get("/categories")
    if not isinstance(result, list):
        raise ApiError("Format inattendu reçu pour les catégories.")
    return result


def create_category(payload: dict[str, Any]) -> dict[str, Any]:
    return _post("/categories", payload)


def update_category(category_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    return _put(f"/categories/{category_id}", payload)


def delete_category(category_id: int) -> Any:
    return _delete(f"/categories/{category_id}")


def get_suppliers(*, inclure_inactifs: bool = False) -> list[dict[str, Any]]:
    result = _get(
        "/fournisseurs",
        params={"inclure_inactifs": True} if inclure_inactifs else None,
    )
    if not isinstance(result, list):
        raise ApiError("Format inattendu reçu pour les fournisseurs.")
    return result


def create_supplier(payload: dict[str, Any]) -> dict[str, Any]:
    return _post("/fournisseurs", payload)


def update_supplier(supplier_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    return _put(f"/fournisseurs/{supplier_id}", payload)


def deactivate_supplier(supplier_id: int) -> dict[str, Any]:
    return _delete(f"/fournisseurs/{supplier_id}")


def get_stock_summary() -> dict[str, Any]:
    return _get("/stock/resume")


def get_stock_state(
    *,
    etat: str | None = None,
    categorie: str | None = None,
    fournisseur: str | None = None,
) -> list[dict[str, Any]]:
    params = {
        key: value
        for key, value in {
            "etat": etat,
            "categorie": categorie,
            "fournisseur": fournisseur,
        }.items()
        if value
    }
    result = _get("/stock/etat", params=params or None)
    if not isinstance(result, list):
        raise ApiError("Format inattendu reçu pour l'état du stock.")
    return result


def get_recent_movements(limit: int = 6) -> list[dict[str, Any]]:
    result = _get("/mouvements", params={"limit": limit})
    if not isinstance(result, list):
        raise ApiError("Format inattendu reçu pour l'historique des mouvements.")
    return result


def get_movements(
    *,
    id_produit: int | None = None,
    type_mouvement: str | None = None,
    date_debut: str | None = None,
    date_fin: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[dict[str, Any]]:
    params: dict[str, Any] = {"limit": limit}
    if offset:
        params["offset"] = offset
    if id_produit is not None:
        params["id_produit"] = id_produit
    if type_mouvement:
        params["type"] = type_mouvement
    if date_debut:
        params["date_debut"] = date_debut
    if date_fin:
        params["date_fin"] = date_fin
    result = _get("/mouvements", params=params)
    if not isinstance(result, list):
        raise ApiError("Format inattendu reçu pour l'historique des mouvements.")
    return result


def create_movement(payload: dict[str, Any]) -> dict[str, Any]:
    return _post("/mouvements", payload)


def login(email: str, password: str) -> dict[str, Any]:
    return _post("/auth/login", {"email": email, "password": password})


def get_me(token: str | None = None) -> dict[str, Any]:
    url = f"{API_BASE_URL}/auth/me"
    headers = {"Authorization": f"Bearer {token or _AUTH_TOKEN or ''}"}
    try:
        response = requests.get(url, headers=headers, timeout=TIMEOUT_SECONDS)
        _handle_error(response)
        return response.json()
    except ApiError:
        raise
    except requests.RequestException as exc:
        raise ApiError(f"Impossible de contacter l'API ({url}) : {exc}") from exc


def get_users() -> list[dict[str, Any]]:
    result = _get("/utilisateurs")
    if not isinstance(result, list):
        raise ApiError("Format inattendu reçu pour les utilisateurs.")
    return result


def create_user(payload: dict[str, Any]) -> dict[str, Any]:
    return _post("/utilisateurs", payload)


def update_user(user_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    return _put(f"/utilisateurs/{user_id}", payload)


def get_journal(
    *, action: str | None = None, entite: str | None = None, limit: int = 100
) -> list[dict[str, Any]]:
    params: dict[str, Any] = {"limit": limit}
    if action:
        params["action"] = action
    if entite:
        params["entite"] = entite
    result = _get("/journal", params=params)
    if not isinstance(result, list):
        raise ApiError("Format inattendu reçu pour le journal.")
    return result


def log_action(
    action: str,
    entite: str,
    *,
    id_entite: int | None = None,
    details: dict[str, Any] | None = None,
    id_utilisateur: int | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"action": action, "entite": entite}
    if id_entite is not None:
        payload["id_entite"] = id_entite
    if details:
        payload["details"] = details
    if id_utilisateur is not None:
        payload["id_utilisateur"] = id_utilisateur
    return _post("/journal", payload)


# ---------------------------------------------------------------------------
# M3 : prévisions
# ---------------------------------------------------------------------------
def generate_forecasts(
    *,
    product_ids: list[str] | None = None,
    horizon: int = 30,
    freq: str = "D",
    alpha: float | None = None,
    force_retrain: bool | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "product_ids": product_ids,
        "horizon": horizon,
        "freq": freq,
    }
    if alpha is not None:
        payload["alpha"] = alpha
    if force_retrain is not None:
        payload["force_retrain"] = force_retrain
    return _post("/api/forecasts/generate", payload)


def get_product_forecast(product_id: str, horizon: int = 30) -> dict[str, Any]:
    encoded_id = quote(product_id, safe="")
    return _get(f"/api/forecasts/{encoded_id}", params={"horizon": horizon})


def get_forecast_metrics(product_id: str | None = None) -> list[dict[str, Any]]:
    params = {"product_id": product_id} if product_id else None
    result = _get("/api/forecasts/metrics", params=params)
    if not isinstance(result, list):
        raise ApiError("Format inattendu reçu pour les métriques de prévision.")
    return result


def start_ml_retrain() -> dict[str, Any]:
    """Déclenche un réentraînement M3 côté serveur (admin uniquement)."""
    return _post("/api/forecasts/retrain", {})


def get_ml_retrain_status() -> dict[str, Any]:
    """Retourne l'état du dernier réentraînement M3."""
    result = _get("/api/forecasts/retrain/status")
    if not isinstance(result, dict):
        raise ApiError("Format inattendu reçu pour l'état du réentraînement.")
    return result


# ---------------------------------------------------------------------------
# M4 : Stock Intelligence
# ---------------------------------------------------------------------------
def get_m4_health() -> dict[str, Any]:
    return _m4_request("GET", "/health")


def get_m4_kpis() -> dict[str, Any]:
    return _m4_request("GET", "/api/v1/stock-intelligence/kpis")


def get_m4_analysis(
    *,
    status: str | None = None,
    category: str | None = None,
    supplier_id: str | None = None,
) -> list[dict[str, Any]]:
    params = {
        key: value
        for key, value in {
            "status": status,
            "category": category,
            "supplier_id": supplier_id,
        }.items()
        if value
    }
    result = _m4_request("GET", "/api/v1/stock-intelligence/analysis", params=params or None)
    if not isinstance(result, list):
        raise ApiError("Format inattendu reçu pour les analyses M4.")
    return result


def get_m4_product_analysis(product_id: str) -> dict[str, Any]:
    return _m4_request(
        "GET",
        f"/api/v1/stock-intelligence/analysis/{quote(product_id, safe='')}",
    )


def run_m4(as_of: str | None = None) -> dict[str, Any]:
    payload = {"as_of": as_of} if as_of else {}
    return _m4_request("POST", "/api/v1/stock-intelligence/run", payload=payload)


def get_m4_settings() -> dict[str, Any]:
    return _m4_request("GET", "/api/v1/stock-intelligence/settings")


def update_m4_settings(payload: dict[str, Any]) -> dict[str, Any]:
    return _m4_request("PUT", "/api/v1/stock-intelligence/settings", payload=payload)


def get_m4_alerts(
    *,
    level: str | None = None,
    status: str | None = None,
    alert_type: str | None = None,
    product_id: str | None = None,
    include_resolved: bool = False,
) -> list[dict[str, Any]]:
    params = {
        key: value
        for key, value in {
            "level": level,
            "status": status,
            "type": alert_type,
            "product_id": product_id,
        }.items()
        if value
    }
    if include_resolved:
        params["include_resolved"] = True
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


def get_m4_recommendations(
    status: str | None = None, *, supplier_id: str | None = None
) -> list[dict[str, Any]]:
    params = {
        key: value
        for key, value in {"status": status, "supplier_id": supplier_id}.items()
        if value
    }
    result = _m4_request("GET", "/api/v1/recommendations", params=params or None)
    if not isinstance(result, list):
        raise ApiError("Format inattendu reçu pour les recommandations M4.")
    return result


def get_m4_supplier_groups() -> list[dict[str, Any]]:
    result = _m4_request("GET", "/api/v1/recommendations/grouped-by-supplier")
    if not isinstance(result, list):
        raise ApiError("Format inattendu reçu pour les regroupements fournisseurs M4.")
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
