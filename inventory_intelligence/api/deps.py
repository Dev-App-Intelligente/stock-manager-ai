"""Dependances FastAPI : acces au moteur partage (stocke dans app.state)."""

from __future__ import annotations

from fastapi import Request

from inventory_intelligence.engine import StockIntelligenceEngine


def get_engine(request: Request) -> StockIntelligenceEngine:
    engine = getattr(request.app.state, "engine", None)
    if engine is None:  # pragma: no cover - configuration invalide
        raise RuntimeError("Le moteur Stock Intelligence n'est pas initialise sur l'application.")
    return engine
