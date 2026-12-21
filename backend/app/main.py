"""Point d'entrée de l'API commune (M1 + M3 + M4). Lancement (depuis backend/) :

    uvicorn app.main:app --reload

Documentation interactive : http://localhost:8000/docs
"""
from pathlib import Path
import sys

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.api import categories, forecasts, movements, products, stock, suppliers
from app.core.config import APP_TITLE, APP_VERSION
from app.core.exceptions import BusinessRuleError, NotFoundError
from app.database.session import SessionLocal, get_db
from app.services.m4_repository import SqlAlchemyM4Repository
from inventory_intelligence.api import (
    alerts_router as m4_alerts_router,
    analysis_router as m4_analysis_router,
    recommendations_router as m4_recommendations_router,
)
from inventory_intelligence.config import Thresholds
from inventory_intelligence.engine import StockIntelligenceEngine
from inventory_intelligence.errors import (
    InvalidTransitionError as M4InvalidTransitionError,
    NotFoundError as M4NotFoundError,
)

app = FastAPI(title=APP_TITLE, version=APP_VERSION)

# Moteur M4 branché sur PostgreSQL via l'adaptateur M5.
app.state.engine = StockIntelligenceEngine(
    SqlAlchemyM4Repository(SessionLocal),
    Thresholds(),
)


@app.exception_handler(NotFoundError)
def gerer_introuvable(_: Request, exc: NotFoundError):
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(BusinessRuleError)
def gerer_regle_metier(_: Request, exc: BusinessRuleError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.exception_handler(M4NotFoundError)
def gerer_introuvable_m4(_: Request, exc: M4NotFoundError):
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(M4InvalidTransitionError)
def gerer_transition_invalide_m4(_: Request, exc: M4InvalidTransitionError):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


# M1 - gestion des stocks
app.include_router(products.router)
app.include_router(categories.router)
app.include_router(suppliers.router)
app.include_router(movements.router)
app.include_router(stock.router)

# M3 - prévisions (routes contrat implémentées côté M5)
app.include_router(forecasts.router)

# M4 - intelligence des stocks (alertes et recommandations)
app.include_router(m4_analysis_router)
app.include_router(m4_alerts_router)
app.include_router(m4_recommendations_router)


@app.get("/health", tags=["Système"])
def health(db: Session = Depends(get_db)):
    """Vérifie que l'API répond et que la base est joignable."""
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "ok", "modules": ["M1", "M3", "M4"]}
