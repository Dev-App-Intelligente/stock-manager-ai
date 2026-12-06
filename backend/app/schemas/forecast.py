from __future__ import annotations

from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field


class ForecastGenerateRequest(BaseModel):
    product_ids: Optional[list[str]] = Field(
        default=None, description="None = tout le catalogue"
    )
    horizon: int = Field(default=30, ge=1, le=365)
    freq: Literal["D", "W", "MS"] = "D"
    alpha: float = Field(default=0.05, gt=0.0, lt=1.0)
    force_retrain: bool = False


class ForecastPoint(BaseModel):
    date_prevue: date
    quantite_prevue: float = Field(ge=0.0)
    borne_inf: Optional[float] = None
    borne_sup: Optional[float] = None


class ProductForecast(BaseModel):
    id_produit: str
    modele: str
    date_calcul: datetime
    points: list[ForecastPoint]


class ForecastGenerateResponse(BaseModel):
    generated_at: datetime
    horizon: int
    forecasts: list[ProductForecast]
    errors: list[dict] = Field(default_factory=list)


class ForecastMetrics(BaseModel):
    id_produit: str
    modele: str
    mae: float
    rmse: float
    mape: Optional[float] = None
    wape: float
    n_train: int
    n_test: int
    trained_at: datetime
