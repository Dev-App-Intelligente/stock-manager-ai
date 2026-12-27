"""Application FastAPI autonome du module M4 (Stock Intelligence).

Le moteur lit et ecrit exclusivement dans PostgreSQL (``DATABASE_URL``) :
catalogue, mouvements, demande nettoyee, previsions M3 et etat M4 (alertes,
recommandations, parametres). Aucun jeu de demonstration n'est utilise.

Utilisation ::

    uvicorn inventory_intelligence.api.app:app --port 8001
"""

from __future__ import annotations

import os
from collections.abc import Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from inventory_intelligence.api.deps import get_engine
from inventory_intelligence.api.routes_alerts import router as alerts_router
from inventory_intelligence.api.routes_analysis import router as analysis_router
from inventory_intelligence.api.routes_recommendations import router as recommendations_router
from inventory_intelligence.engine import StockIntelligenceEngine
from inventory_intelligence.errors import InvalidTransitionError, NotFoundError


def build_engine() -> StockIntelligenceEngine:
    """Construit le moteur M4 branche sur PostgreSQL et execute une analyse."""
    from inventory_intelligence.storage import PostgresRepository, PostgresStateStore

    repository = PostgresRepository(
        demand_source=os.getenv("M4_DEMAND_SOURCE", "auto").strip() or "auto"
    )
    store = PostgresStateStore()
    engine = StockIntelligenceEngine(repository, store=store)
    engine.data_source = "postgresql"
    engine.run()
    return engine


def _health_payload(engine: StockIntelligenceEngine) -> dict:
    source = getattr(engine, "data_source", "custom")
    payload: dict = {
        "status": "ok",
        "module": "stock-intelligence",
        "source": source,
    }
    stats_provider = getattr(engine.repository, "stats", None)
    stats = stats_provider() if callable(stats_provider) else None
    if stats:
        payload.update(
            {
                "as_of": stats.get("as_of"),
                "products": stats.get("products_active", stats.get("products_total")),
                "products_total": stats.get("products_total"),
                "forecasts": stats.get("forecasts_total"),
                "demand_source": stats.get("demand_source"),
            }
        )
    else:
        info = getattr(engine, "dataset_info", None)
        if info is not None:
            payload.update(
                {
                    "as_of": info.as_of.isoformat(),
                    "products": info.products_total,
                    "forecasts": info.forecasts_total,
                    "demand_source": info.demand_source,
                }
            )
        else:
            try:
                kpis = engine.kpis()
                payload.update(
                    {"as_of": kpis.as_of.isoformat(), "products": kpis.products_analyzed}
                )
            except Exception:  # pragma: no cover - moteur non initialise
                pass
    return payload


def create_app(
    engine: StockIntelligenceEngine | None = None,
    *,
    engine_factory: Callable[[], StockIntelligenceEngine] | None = None,
) -> FastAPI:
    application = FastAPI(
        title="Stock Intelligence API (M4)",
        description=(
            "API du module Stock Intelligence : analyse des stocks, alertes de rupture "
            "et de surstock, recommandations de reapprovisionnement."
        ),
        version="1.0.0",
    )
    application.state.engine = engine
    application.state.engine_factory = engine_factory or build_engine

    application.include_router(analysis_router)
    application.include_router(alerts_router)
    application.include_router(recommendations_router)

    @application.exception_handler(NotFoundError)
    async def _not_found(_: Request, exc: NotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @application.exception_handler(InvalidTransitionError)
    async def _invalid_transition(_: Request, exc: InvalidTransitionError) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @application.get("/health", tags=["Technique"])
    def health(request: Request) -> dict:
        """Sante publique du service (sans authentification)."""
        return _health_payload(get_engine(request))

    return application


# Initialisation paresseuse : aucune connexion PostgreSQL a l'import du module.
app = create_app()
