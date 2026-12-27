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
