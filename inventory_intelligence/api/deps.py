"""Dependances FastAPI : acces au moteur partage (initialisation paresseuse)."""

from __future__ import annotations

import threading

from fastapi import HTTPException, Request, status

from inventory_intelligence.engine import StockIntelligenceEngine

_LOCK = threading.Lock()


def get_engine(request: Request) -> StockIntelligenceEngine:
    """Retourne le moteur, en l'initialisant a la premiere requete si besoin."""
    engine = getattr(request.app.state, "engine", None)
    if engine is not None:
        return engine
    with _LOCK:
        engine = getattr(request.app.state, "engine", None)
        if engine is not None:
            return engine
        factory = getattr(request.app.state, "engine_factory", None)
        if factory is None:  # pragma: no cover - configuration invalide
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Le moteur Stock Intelligence n'est pas configure.",
            )
        try:
            engine = factory()
        except Exception as exc:  # noqa: BLE001 - erreur de configuration / base indisponible
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Moteur Stock Intelligence indisponible : {exc}",
            ) from exc
        request.app.state.engine = engine
    return engine
