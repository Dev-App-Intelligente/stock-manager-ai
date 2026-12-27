"""Routes FastAPI du module M3 (Forecasting) branchées sur les résultats M3."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.auth import utilisateur_optionnel
from app.models.inventory import Utilisateur
from app.schemas.forecast import (
    ForecastGenerateRequest,
    ForecastGenerateResponse,
    ForecastMetrics,
    ProductForecast,
)
from app.services import forecast_service

router = APIRouter(prefix="/api/forecasts", tags=["forecasts"])


def _service_call(func, *args, **kwargs):
    try:
        return func(*args, **kwargs)
    except forecast_service.ForecastNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except forecast_service.ForecastDataError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/generate", response_model=ForecastGenerateResponse)
def generate_forecasts(
    payload: ForecastGenerateRequest,
    _utilisateur: Utilisateur | None = Depends(utilisateur_optionnel),
) -> ForecastGenerateResponse:
    """Retourne les prévisions M3 persistées (aucun réentraînement à la volée).

    ``product_ids`` vide/None renvoie tout le catalogue disponible. Les
    artefacts M3 ne sont pas réentraînés par l'API (utiliser la CLI M3 / le
    pipeline DVC pour un réentraînement).
    """
    data = _service_call(
        forecast_service.generate_forecasts,
        product_ids=payload.product_ids,
        horizon=payload.horizon,
    )
    return ForecastGenerateResponse.model_validate(data)


@router.get("/metrics", response_model=list[ForecastMetrics])
def get_forecast_metrics(
    product_id: str | None = Query(default=None),
    _utilisateur: Utilisateur | None = Depends(utilisateur_optionnel),
) -> list[ForecastMetrics]:
    metrics = _service_call(forecast_service.list_metrics, product_id)
    return [ForecastMetrics.model_validate(item) for item in metrics]


# IMPORTANT : cette route doit être déclarée APRÈS /metrics
@router.get("/{product_id}", response_model=ProductForecast)
def get_product_forecast(
    product_id: str,
    horizon: int = Query(default=30, ge=1, le=365),
    _utilisateur: Utilisateur | None = Depends(utilisateur_optionnel),
) -> ProductForecast:
    data = _service_call(forecast_service.get_product_forecast, product_id, horizon)
    return ProductForecast.model_validate(data)
