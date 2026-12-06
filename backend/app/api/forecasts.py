from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from backend.app.schemas.forecast import (
    ForecastGenerateRequest,
    ForecastGenerateResponse,
    ForecastMetrics,
    ProductForecast,
)

router = APIRouter(prefix="/api/forecasts", tags=["forecasts"])


@router.post("/generate", response_model=ForecastGenerateResponse)
def generate_forecasts(payload: ForecastGenerateRequest) -> ForecastGenerateResponse:
    # TODO M5 : injecter ForecastService + persister dans la table `prévisions`.
    raise HTTPException(status_code=501, detail="Implémentation M5")


@router.get("/metrics", response_model=list[ForecastMetrics])
def get_forecast_metrics(
    product_id: str | None = Query(default=None),
) -> list[ForecastMetrics]:
    # TODO M5 : lire les métriques depuis les artefacts / PostgreSQL.
    raise HTTPException(status_code=501, detail="Implémentation M5")


# IMPORTANT : cette route doit être déclarée APRÈS /metrics
@router.get("/{product_id}", response_model=ProductForecast)
def get_product_forecast(
    product_id: str,
    horizon: int = Query(default=30, ge=1, le=365),
) -> ProductForecast:
    # TODO M5 : lire les prévisions stockées ou appeler ForecastService.
    raise HTTPException(status_code=501, detail="Implémentation M5")
