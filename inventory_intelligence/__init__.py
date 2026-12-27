"""Package du module M4 - Stock Intelligence & Decision Support.

Point d'entree public : :class:`StockIntelligenceEngine`. Le package ne depend
que de ``pydantic`` ; l'API FastAPI est dans ``inventory_intelligence.api``.
"""

from inventory_intelligence.alert_engine import build_alert, sort_alerts
from inventory_intelligence.config import Thresholds, z_score
from inventory_intelligence.dataset_loader import DatasetInfo, load_m2_dataset
from inventory_intelligence.engine import StockIntelligenceEngine
from inventory_intelligence.errors import (
    InvalidTransitionError,
    NotFoundError,
    StockIntelligenceError,
)
from inventory_intelligence.replenishment import build_recommendation, group_by_supplier
from inventory_intelligence.repository import DataRepository, InMemoryRepository
from inventory_intelligence.schemas import (
    Alert,
    AlertLevel,
    AlertStatus,
    AlertType,
    ForecastPoint,
    Kpis,
    Movement,
    MovementType,
    Product,
    ProductAnalysis,
    Recommendation,
    RecommendationStatus,
    RunResult,
    StockStatus,
    SupplierOrderGroup,
)
from inventory_intelligence.stock_analysis import (
    analyze_product,
    compute_demand_stats,
    compute_reorder_point,
    compute_safety_stock,
)

__all__ = [
    "Alert",
    "AlertLevel",
    "AlertStatus",
    "AlertType",
    "DataRepository",
    "DatasetInfo",
    "ForecastPoint",
    "InMemoryRepository",
    "InvalidTransitionError",
    "Kpis",
    "Movement",
    "MovementType",
    "NotFoundError",
    "Product",
    "ProductAnalysis",
    "Recommendation",
    "RecommendationStatus",
    "RunResult",
    "StockIntelligenceEngine",
    "StockIntelligenceError",
    "StockStatus",
    "SupplierOrderGroup",
    "Thresholds",
    "analyze_product",
    "build_alert",
    "build_recommendation",
    "compute_demand_stats",
    "compute_reorder_point",
    "compute_safety_stock",
    "group_by_supplier",
    "load_m2_dataset",
    "sort_alerts",
    "z_score",
]
