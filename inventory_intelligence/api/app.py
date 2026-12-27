"""Application FastAPI autonome du module M4.

Utilisation en developpement ::

    uvicorn inventory_intelligence.api.app:app --reload

Integration dans le backend commun (M5) : le plus simple est d'importer les
routers et de les monter sur l'application principale ::

    from inventory_intelligence.api import alerts_router, recommendations_router

    app.include_router(alerts_router)
    app.include_router(recommendations_router)

Le moteur doit alors etre place dans ``app.state.engine`` avant le premier
appel (voir ``create_app`` / ``build_engine``).
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from inventory_intelligence.api.routes_alerts import router as alerts_router
from inventory_intelligence.api.routes_analysis import router as analysis_router
from inventory_intelligence.api.routes_recommendations import router as recommendations_router
from inventory_intelligence.config import Thresholds
from inventory_intelligence.engine import StockIntelligenceEngine
from inventory_intelligence.errors import InvalidTransitionError, NotFoundError
from inventory_intelligence.repository import InMemoryRepository

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "sample_data"


def build_engine(data_dir: str | Path | None = None) -> StockIntelligenceEngine:
    repository = InMemoryRepository.from_directory(data_dir or DEFAULT_DATA_DIR)
    engine = StockIntelligenceEngine(repository, Thresholds())
    engine.run()
    return engine


def create_app(
    engine: StockIntelligenceEngine | None = None,
    data_dir: str | Path | None = None,
) -> FastAPI:
    application = FastAPI(
        title="Stock Intelligence API (M4)",
        description=(
            "API du module Stock Intelligence : analyse des stocks, alertes de rupture "
            "et de surstock, recommandations de reapprovisionnement."
        ),
        version="1.0.0",
    )
    application.state.engine = engine or build_engine(data_dir)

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
    def health() -> dict[str, str]:
        return {"status": "ok", "module": "stock-intelligence"}

    return application


app = create_app()
