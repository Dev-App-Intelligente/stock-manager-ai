"""Schemas des requetes de l'API M4 (corps des endpoints)."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

from inventory_intelligence.schemas import AlertStatus


class AlertStatusUpdate(BaseModel):
    status: AlertStatus
    comment: str | None = None


class RecommendationValidation(BaseModel):
    quantity: float | None = Field(default=None, gt=0)
    order_date: date | None = None
    comment: str | None = None


class RecommendationRejection(BaseModel):
    motif: str | None = None


class RunRequest(BaseModel):
    as_of: date | None = None


class ThresholdsUpdate(BaseModel):
    """Seuils d'alerte modifiables depuis l'interface (F26)."""

    service_level: float | None = Field(default=None, ge=0.5, lt=1.0)
    history_window_days: int | None = Field(default=None, ge=7, le=365)
    min_history_days: int | None = Field(default=None, ge=1, le=180)
    review_period_days: int | None = Field(default=None, ge=0, le=90)
    default_horizon_days: int | None = Field(default=None, ge=1, le=365)
    max_coverage_days: float | None = Field(default=None, gt=0, le=730)
    low_rotation_threshold: float | None = Field(default=None, ge=0)
    near_reorder_factor: float | None = Field(default=None, ge=1, le=5)
    default_ordering_cost: float | None = Field(default=None, ge=0)
    default_holding_rate: float | None = Field(default=None, ge=0, le=5)
    default_lead_time_std_ratio: float | None = Field(default=None, ge=0, le=2)
    default_min_order_qty: float | None = Field(default=None, gt=0)
    default_pack_size: int | None = Field(default=None, ge=1)
    priority_value_scale: float | None = Field(default=None, gt=0)
