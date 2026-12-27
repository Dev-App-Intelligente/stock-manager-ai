"""Endpoints de consultation et de traitement des alertes (M4.6, F15, F16).

Routes montees sous ``/api/v1/alerts``.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from inventory_intelligence.api.auth import AuthUser, get_current_user, require_permission
from inventory_intelligence.api.deps import get_engine
from inventory_intelligence.api.requests import AlertStatusUpdate
from inventory_intelligence.engine import StockIntelligenceEngine
from inventory_intelligence.schemas import Alert, AlertLevel, AlertStatus

router = APIRouter(prefix="/api/v1/alerts", tags=["Alertes"])


@router.get("", response_model=list[Alert], summary="Liste des alertes actives")
def list_alerts(
    level: AlertLevel | None = Query(default=None),
    status: AlertStatus | None = Query(default=None),
    type: str | None = Query(default=None, description="RUPTURE, RISQUE_RUPTURE, SOUS_SEUIL, SURSTOCK"),
    product_id: str | None = Query(default=None),
    supplier_id: str | None = Query(default=None),
    include_resolved: bool = Query(default=False),
    _user: AuthUser | None = Depends(get_current_user),
    engine: StockIntelligenceEngine = Depends(get_engine),
) -> list[Alert]:
    return engine.list_alerts(
        level=level,
        status=status,
        alert_type=type,
        product_id=product_id,
        supplier_id=supplier_id,
        include_resolved=include_resolved,
    )


@router.get("/{alert_id}", response_model=Alert, summary="Detail d'une alerte")
def get_alert(
    alert_id: str,
    _user: AuthUser | None = Depends(get_current_user),
    engine: StockIntelligenceEngine = Depends(get_engine),
) -> Alert:
    return engine.get_alert(alert_id)


@router.patch(
    "/{alert_id}/status",
    response_model=Alert,
    summary="Mettre a jour le statut d'une alerte (VUE, TRAITEE, IGNOREE)",
)
def update_alert_status(
    alert_id: str,
    payload: AlertStatusUpdate,
    user: AuthUser | None = Depends(require_permission("manage_alerts")),
    engine: StockIntelligenceEngine = Depends(get_engine),
) -> Alert:
    return engine.set_alert_status(
        alert_id,
        payload.status,
        payload.comment,
        user_id=user.id if user else None,
    )
