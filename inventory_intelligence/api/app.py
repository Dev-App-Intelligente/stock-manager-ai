"""Application FastAPI autonome du module M4.

Utilisation en developpement ::

    uvicorn inventory_intelligence.api.app:app --reload --port 8001

Pour servir le dataset reel M2 (present dans ``dataset/``) ::

    M4_DATASET_DIR=dataset uvicorn inventory_intelligence.api.app:app --port 8001

Integration dans le backend commun (M5) : le plus simple est d'importer les
routers et de les monter sur l'application principale ::

    from inventory_intelligence.api import alerts_router, recommendations_router

    app.include_router(alerts_router)
    app.include_router(recommendations_router)

Le moteur doit alors etre place dans ``app.state.engine`` avant le premier
appel (voir ``create_app`` / ``build_engine``).
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from inventory_intelligence.api.routes_alerts import router as alerts_router
from inventory_intelligence.api.routes_analysis import router as analysis_router
from inventory_intelligence.api.routes_recommendations import router as recommendations_router
from inventory_intelligence.config import Thresholds
from inventory_intelligence.dataset_loader import load_m2_dataset
from inventory_intelligence.engine import StockIntelligenceEngine
from inventory_intelligence.errors import InvalidTransitionError, NotFoundError
from inventory_intelligence.repository import InMemoryRepository

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "sample_data"


def _env_flag(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "oui", "yes", "on"}


def build_engine(
    data_dir: str | Path | None = None,
    *,
    dataset_dir: str | Path | None = None,
    forecasts_file: str | Path | None = None,
) -> StockIntelligenceEngine:
    """Construit et exécute le moteur M4.

    Sans ``data_dir`` explicite, si ``M4_DATASET_DIR`` (ou ``dataset_dir``)
    pointe vers un dataset M2 valide, le moteur charge les données réelles et
    les prévisions M3 ``results/previsions_m4.csv`` quand elles existent.
    Sinon, il retombe sur le jeu de démonstration ``sample_data``.
    """
    if data_dir is None:
        dataset_path = dataset_dir or os.getenv("M4_DATASET_DIR")
        if dataset_path:
            root = Path(dataset_path).expanduser()
            stock_dir = root / "M2_donnees_stock"
            if stock_dir.is_dir():
                forecast_path = forecasts_file or os.getenv("M4_FORECASTS_FILE")
                if forecast_path is None:
                    candidate = ROOT / "results" / "previsions_m4.csv"
                    forecast_path = candidate if candidate.exists() else None
                elif str(forecast_path) == "":
                    forecast_path = None
                repository, info = load_m2_dataset(
                    root,
                    forecasts_file=forecast_path,
                    demand_source=os.getenv("M4_DEMAND_SOURCE", "auto"),
                    only_with_history=_env_flag("M4_ONLY_WITH_HISTORY"),
                )
                engine = StockIntelligenceEngine(repository, Thresholds())
                engine.run(info.as_of)
                engine.data_source = "dataset_m2"
                engine.dataset_info = info
                engine.forecasts_file = str(forecast_path) if forecast_path else None
                return engine

    repository = InMemoryRepository.from_directory(data_dir or DEFAULT_DATA_DIR)
    engine = StockIntelligenceEngine(repository, Thresholds())
    engine.run()
    engine.data_source = "sample"
    engine.dataset_info = None
    return engine


def _health_payload(engine: StockIntelligenceEngine) -> dict:
    payload: dict = {
        "status": "ok",
        "module": "stock-intelligence",
        "source": getattr(engine, "data_source", "custom"),
    }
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
            payload.update({"as_of": kpis.as_of.isoformat(), "products": kpis.products_analyzed})
        except Exception:  # pragma: no cover - moteur non initialisé
            pass
    return payload


def create_app(
    engine: StockIntelligenceEngine | None = None,
    data_dir: str | Path | None = None,
    *,
    dataset_dir: str | Path | None = None,
) -> FastAPI:
    application = FastAPI(
        title="Stock Intelligence API (M4)",
        description=(
            "API du module Stock Intelligence : analyse des stocks, alertes de rupture "
            "et de surstock, recommandations de reapprovisionnement."
        ),
        version="1.0.0",
    )
    application.state.engine = engine or build_engine(data_dir, dataset_dir=dataset_dir)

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
    def health() -> dict:
        return _health_payload(application.state.engine)

    return application


app = create_app()
