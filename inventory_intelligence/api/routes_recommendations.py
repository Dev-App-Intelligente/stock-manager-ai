"""Endpoints des recommandations de reapprovisionnement (M4.7, F17-F21).

Routes montees sous ``/api/v1/recommendations``.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response

from inventory_intelligence.api.auth import AuthUser, get_current_user, require_permission
from inventory_intelligence.api.deps import get_engine
from inventory_intelligence.api.requests import (
    RecommendationRejection,
    RecommendationValidation,
)
from inventory_intelligence.engine import StockIntelligenceEngine
from inventory_intelligence.schemas import (
    Recommendation,
    RecommendationStatus,
    SupplierOrderGroup,
)

router = APIRouter(prefix="/api/v1/recommendations", tags=["Recommandations"])

CSV_MEDIA_TYPE = "text/csv; charset=utf-8"


@router.get(
    "",
    response_model=list[Recommendation],
    summary="Liste des propositions de reapprovisionnement",
)
def list_recommendations(
    status: RecommendationStatus | None = Query(default=None),
    supplier_id: str | None = Query(default=None),
    _user: AuthUser | None = Depends(get_current_user),
    engine: StockIntelligenceEngine = Depends(get_engine),
) -> list[Recommendation]:
    return engine.list_recommendations(status=status, supplier_id=supplier_id)


@router.get(
    "/grouped-by-supplier",
    response_model=list[SupplierOrderGroup],
    summary="Propositions regroupees par fournisseur (F19)",
)
def grouped_by_supplier(
    _user: AuthUser | None = Depends(get_current_user),
    engine: StockIntelligenceEngine = Depends(get_engine),
) -> list[SupplierOrderGroup]:
    return engine.grouped_recommendations()


@router.get(
    "/export.csv",
    summary="Export CSV des propositions (F21)",
    response_class=Response,
)
def export_csv(
    supplier_id: str | None = Query(default=None),
    include_decided: bool = Query(default=True),
    _user: AuthUser | None = Depends(get_current_user),
    engine: StockIntelligenceEngine = Depends(get_engine),
) -> Response:
    content = engine.export_recommendations_csv(
        supplier_id=supplier_id, include_decided=include_decided
    )
    return Response(
        content=content,
        media_type=CSV_MEDIA_TYPE,
        headers={
            "Content-Disposition": 'attachment; filename="recommandations_reapprovisionnement.csv"'
        },
    )


@router.get("/{recommendation_id}", response_model=Recommendation, summary="Detail d'une proposition")
def get_recommendation(
    recommendation_id: str,
    _user: AuthUser | None = Depends(get_current_user),
    engine: StockIntelligenceEngine = Depends(get_engine),
) -> Recommendation:
    return engine.get_recommendation(recommendation_id)


@router.post(
    "/{recommendation_id}/validate",
    response_model=Recommendation,
    summary="Valider (ou modifier) une proposition (F20)",
)
def validate_recommendation(
    recommendation_id: str,
    payload: RecommendationValidation | None = None,
    user: AuthUser | None = Depends(require_permission("manage_recommendations")),
    engine: StockIntelligenceEngine = Depends(get_engine),
) -> Recommendation:
    payload = payload or RecommendationValidation()
    return engine.validate_recommendation(
        recommendation_id,
        quantity=payload.quantity,
        order_date=payload.order_date,
        comment=payload.comment,
        user_id=user.id if user else None,
    )


@router.post(
    "/{recommendation_id}/reject",
    response_model=Recommendation,
    summary="Rejeter une proposition (F20)",
)
def reject_recommendation(
    recommendation_id: str,
    payload: RecommendationRejection | None = None,
    user: AuthUser | None = Depends(require_permission("manage_recommendations")),
    engine: StockIntelligenceEngine = Depends(get_engine),
) -> Recommendation:
    payload = payload or RecommendationRejection()
    return engine.reject_recommendation(
        recommendation_id, payload.motif, user_id=user.id if user else None
    )
