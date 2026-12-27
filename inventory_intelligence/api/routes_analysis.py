"""Endpoints d'analyse des stocks et des KPI (M4.1 - M4.5, F22).

Routes montees sous ``/api/v1/stock-intelligence``.
"""

from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, Depends, Query

from inventory_intelligence.api.auth import AuthUser, get_current_user, require_permission
from inventory_intelligence.api.deps import get_engine
from inventory_intelligence.api.requests import RunRequest, ThresholdsUpdate
from inventory_intelligence.engine import StockIntelligenceEngine
from inventory_intelligence.schemas import Kpis, ProductAnalysis, RunResult, StockStatus

router = APIRouter(prefix="/api/v1/stock-intelligence", tags=["Stock Intelligence"])


@router.get("/kpis", response_model=Kpis, summary="Indicateurs du tableau de bord")
def get_kpis(
    _user: AuthUser | None = Depends(get_current_user),
    engine: StockIntelligenceEngine = Depends(get_engine),
) -> Kpis:
    return engine.kpis()


@router.get("/settings", summary="Seuils d'alerte et paramètres du moteur")
def get_settings(
    _user: AuthUser | None = Depends(get_current_user),
    engine: StockIntelligenceEngine = Depends(get_engine),
) -> dict:
    return asdict(engine.thresholds)


@router.put("/settings", summary="Modifier les seuils d'alerte (F26) et recalculer")
def update_settings(
    payload: ThresholdsUpdate,
    user: AuthUser | None = Depends(require_permission("manage_settings")),
    engine: StockIntelligenceEngine = Depends(get_engine),
) -> dict:
    changes = payload.model_dump(exclude_none=True)
    return engine.update_thresholds(changes, user_id=user.id if user else None)


@router.get(
    "/analysis",
    response_model=list[ProductAnalysis],
    summary="Analyse de tous les produits (triee par priorite)",
)
def list_analyses(
    status: StockStatus | None = Query(default=None),
    category: str | None = Query(default=None),
    supplier_id: str | None = Query(default=None),
    _user: AuthUser | None = Depends(get_current_user),
    engine: StockIntelligenceEngine = Depends(get_engine),
) -> list[ProductAnalysis]:
    analyses = engine.analyses(status=status)
    if category is not None:
        analyses = [a for a in analyses if a.category == category]
    if supplier_id is not None:
        analyses = [a for a in analyses if a.supplier_id == supplier_id]
    return analyses


@router.get(
    "/analysis/{product_id}",
    response_model=ProductAnalysis,
    summary="Analyse detaillee d'un produit",
)
def get_analysis(
    product_id: str,
    _user: AuthUser | None = Depends(get_current_user),
    engine: StockIntelligenceEngine = Depends(get_engine),
) -> ProductAnalysis:
    return engine.get_analysis(product_id)


@router.post(
    "/run",
    response_model=RunResult,
    summary="Recalcule analyses, alertes, recommandations et KPI",
)
def run_engine(
    payload: RunRequest | None = None,
    user: AuthUser | None = Depends(require_permission("manage_settings")),
    engine: StockIntelligenceEngine = Depends(get_engine),
) -> RunResult:
    result = engine.run(as_of=payload.as_of if payload else None)
    engine.log_action(
        user.id if user else None,
        "RECALCUL_MOTEUR_M4",
        "moteur",
        {
            "analyses": len(result.analyses),
            "alertes": len(result.alerts),
            "recommandations": len(result.recommendations),
        },
    )
    return result
