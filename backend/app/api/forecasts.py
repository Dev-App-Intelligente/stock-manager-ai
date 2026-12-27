"""Routes FastAPI du module M3 (Forecasting) branchées sur les résultats M3."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.auth import require_permission, utilisateur_optionnel
from app.database.session import get_db
from app.models.inventory import Utilisateur
from app.schemas.forecast import (
    ForecastGenerateRequest,
    ForecastGenerateResponse,
    ForecastMetrics,
    ProductForecast,
)
from app.services import forecast_service, ml_retrain_service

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


@router.post("/retrain", status_code=status.HTTP_202_ACCEPTED)
def retrain_models(
    utilisateur: Utilisateur | None = Depends(require_permission("manage_models")),
    db: Session = Depends(get_db),
) -> dict:
    """Lance un réentraînement M3 en arrière-plan (admin uniquement)."""
    try:
        return ml_retrain_service.start_retrain(
            db=db,
            user_id=utilisateur.id if utilisateur is not None else None,
        )
    except ml_retrain_service.RetrainBusyError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ml_retrain_service.RetrainUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except ml_retrain_service.RetrainError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.get("/retrain/status")
def retrain_status(
    _utilisateur: Utilisateur | None = Depends(require_permission("manage_models")),
    db: Session = Depends(get_db),
) -> dict:
    """Retourne l'état du dernier réentraînement et applique ses résultats."""
    return ml_retrain_service.get_status(db=db)


# IMPORTANT : cette route doit être déclarée APRÈS /metrics
@router.get("/{product_id}", response_model=ProductForecast)
def get_product_forecast(
    product_id: str,
    horizon: int = Query(default=30, ge=1, le=365),
    _utilisateur: Utilisateur | None = Depends(utilisateur_optionnel),
) -> ProductForecast:
    data = _service_call(forecast_service.get_product_forecast, product_id, horizon)
    return ProductForecast.model_validate(data)
