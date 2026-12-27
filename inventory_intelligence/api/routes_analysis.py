"""Endpoints d'analyse des stocks et des KPI (M4.1 - M4.5, F22).

Routes montees sous ``/api/v1/stock-intelligence``.
"""

from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, Depends, Query

from inventory_intelligence.api.deps import get_engine
from inventory_intelligence.api.requests import RunRequest, ThresholdsUpdate
from inventory_intelligence.config import Thresholds
from inventory_intelligence.engine import StockIntelligenceEngine
from inventory_intelligence.schemas import Kpis, ProductAnalysis, RunResult, StockStatus

router = APIRouter(prefix="/api/v1/stock-intelligence", tags=["Stock Intelligence"])


@router.get("/kpis", response_model=Kpis, summary="Indicateurs du tableau de bord")
def get_kpis(engine: StockIntelligenceEngine = Depends(get_engine)) -> Kpis:
    return engine.kpis()


@router.get("/settings", summary="Seuils d'alerte et paramètres du moteur")
def get_settings(engine: StockIntelligenceEngine = Depends(get_engine)) -> dict:
    return asdict(engine.thresholds)


@router.put("/settings", summary="Modifier les seuils d'alerte (F26) et recalculer")
def update_settings(
    payload: ThresholdsUpdate,
    engine: StockIntelligenceEngine = Depends(get_engine),
) -> dict:
    current = asdict(engine.thresholds)
    changes = payload.model_dump(exclude_none=True)
    current.update(changes)
    engine.thresholds = Thresholds.from_overrides(**current)
    as_of = engine.kpis().as_of
    engine.run(as_of=as_of)
    return asdict(engine.thresholds)


@router.get(
    "/analysis",
    response_model=list[ProductAnalysis],
    summary="Analyse de tous les produits (triee par priorite)",
)
def list_analyses(
    status: StockStatus | None = Query(default=None),
    category: str | None = Query(default=None),
    supplier_id: str | None = Query(default=None),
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
    engine: StockIntelligenceEngine = Depends(get_engine),
) -> RunResult:
    return engine.run(as_of=payload.as_of if payload else None)
