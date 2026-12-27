"""Routers FastAPI du module M4, directement montables dans le backend commun.

Exemple d'integration dans ``backend/app/main.py`` (M5) ::

    from inventory_intelligence.api import (
        alerts_router,
        analysis_router,
        recommendations_router,
    )

    app.include_router(analysis_router)
    app.include_router(alerts_router)
    app.include_router(recommendations_router)
"""

from inventory_intelligence.api.routes_alerts import router as alerts_router
from inventory_intelligence.api.routes_analysis import router as analysis_router
from inventory_intelligence.api.routes_recommendations import router as recommendations_router

__all__ = ["alerts_router", "analysis_router", "recommendations_router"]
