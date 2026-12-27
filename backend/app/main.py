"""Point d'entrée de l'API. Lancement (depuis le dossier backend/) :

    uvicorn app.main:app --reload

Documentation interactive : http://localhost:8000/docs
"""
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api import (
    auth,
    categories,
    forecasts,
    journal,
    movements,
    products,
    stock,
    suppliers,
    users,
)
from app.core.config import APP_TITLE, APP_VERSION
from app.core.exceptions import BusinessRuleError, NotFoundError
from app.database.session import get_db

app = FastAPI(title=APP_TITLE, version=APP_VERSION)


@app.exception_handler(NotFoundError)
def gerer_introuvable(_: Request, exc: NotFoundError):
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(BusinessRuleError)
def gerer_regle_metier(_: Request, exc: BusinessRuleError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


app.include_router(products.router)
app.include_router(categories.router)
app.include_router(suppliers.router)
app.include_router(movements.router)
app.include_router(stock.router)
app.include_router(forecasts.router)
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(journal.router)


@app.get("/health", tags=["Système"])
def health(db: Session = Depends(get_db)):
    """Vérifie que l'API répond et que la base est joignable."""
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "ok"}
