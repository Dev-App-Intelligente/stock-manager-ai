"""Modeles de domaine du module Stock Intelligence (M4).

Le code utilise des noms anglais ; la correspondance avec les tables du
cahier des charges (section 5.3) est documentee dans ``README.md`` et
``docs/api/stock_intelligence.md``.

Toutes les dates sont des ``datetime.date`` (pas de timezone) : la granularite
metier du module est le jour.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


# ---------------------------------------------------------------------------
# Enumérations
# ---------------------------------------------------------------------------
class MovementType(str, Enum):
    ENTREE = "ENTREE"          # reception fournisseur
    SORTIE = "SORTIE"          # vente / consommation -> demande
    RETOUR = "RETOUR"          # retour client -> remise en stock
    AJUSTEMENT = "AJUSTEMENT"  # inventaire


#: Seuls les mouvements de sortie constituent de la demande.
DEMAND_MOVEMENT_TYPES: frozenset[MovementType] = frozenset({MovementType.SORTIE})


class StockStatus(str, Enum):
    OK = "OK"
    SOUS_SEUIL = "SOUS_SEUIL"
    RISQUE_RUPTURE = "RISQUE_RUPTURE"
    RUPTURE = "RUPTURE"
    SURSTOCK = "SURSTOCK"


class AlertType(str, Enum):
    RUPTURE = "RUPTURE"
    RISQUE_RUPTURE = "RISQUE_RUPTURE"
    SOUS_SEUIL = "SOUS_SEUIL"
    SURSTOCK = "SURSTOCK"


class AlertLevel(str, Enum):
    INFORMATION = "INFORMATION"
    AVERTISSEMENT = "AVERTISSEMENT"
    CRITIQUE = "CRITIQUE"


class AlertStatus(str, Enum):
    NOUVELLE = "NOUVELLE"
    VUE = "VUE"
    TRAITEE = "TRAITEE"
    IGNOREE = "IGNOREE"
    RESOLUE = "RESOLUE"  # resolution automatique par le moteur


class RecommendationStatus(str, Enum):
    PROPOSEE = "PROPOSEE"
    VALIDEE = "VALIDEE"
    MODIFIEE = "MODIFIEE"
    REJETEE = "REJETEE"
    EXPIREE = "EXPIREE"


class Urgency(str, Enum):
    IMMEDIATE = "IMMEDIATE"
    CETTE_SEMAINE = "CETTE_SEMAINE"
    PLANIFIEE = "PLANIFIEE"


# ---------------------------------------------------------------------------
# Donnees d'entree (contrats avec M1 et M3)
# ---------------------------------------------------------------------------
class Product(BaseModel):
    """Produit + parametres de gestion (table ``produits``)."""

    model_config = ConfigDict(extra="ignore")

    id: str
    reference: str
    designation: str
    category: str = "NON_CLASSE"
    supplier_id: str | None = None
    supplier_name: str | None = None
    unit_price: float = 0.0
    lead_time_days: int = 0
    lead_time_std_days: float | None = None
    current_stock: float = 0.0
    on_order_qty: float = 0.0
    max_stock: float | None = None
    ordering_cost: float | None = None
    holding_rate: float | None = None
    service_level: float | None = None
    min_order_qty: float | None = None
    pack_size: int | None = None
    active: bool = True
    stock_securite: float | None = None
    point_commande: float | None = None
    seuils_manuels: bool = False

    @field_validator("unit_price", "current_stock", "on_order_qty")
    @classmethod
    def _non_negative(cls, value: float) -> float:
        if value < 0:
            raise ValueError("La valeur doit etre positive ou nulle.")
        return value

    @field_validator("lead_time_days")
    @classmethod
    def _lead_time(cls, value: int) -> int:
        if value < 0:
            raise ValueError("Le delai de livraison ne peut pas etre negatif.")
        return value


class Movement(BaseModel):
    """Mouvement de stock (table ``mouvements``)."""

    model_config = ConfigDict(extra="ignore")

    id: str | None = None
    product_id: str
    type: MovementType
    quantity: float
    date: date
    comment: str | None = None


class ForecastPoint(BaseModel):
    """Point de prevision journaliere (table ``previsions``, produite par M3)."""

    model_config = ConfigDict(extra="ignore")

    product_id: str
    date: date
    quantity: float
    lower: float | None = None
    upper: float | None = None
    model: str | None = None


# ---------------------------------------------------------------------------
# Resultats d'analyse
# ---------------------------------------------------------------------------
class DemandProfile(BaseModel):
    mean_daily: float
    std_daily: float
    observed_days: int
    total_quantity: float
    source: str  # HISTORY | FORECAST | NONE
    window_start: date
    window_end: date


class ProjectionPoint(BaseModel):
    date: date
    demand: float
    projected_stock: float


class ProductAnalysis(BaseModel):
    """Resultat complet de l'analyse d'un produit (M4.1 a M4.5)."""

    product_id: str
    reference: str
    designation: str
    category: str
    supplier_id: str | None
    supplier_name: str | None

    as_of: date
    current_stock: float
    on_order_qty: float
    unit_price: float
    lead_time_days: int

    demand: DemandProfile
    annual_demand: float
    safety_stock: float
    reorder_point: float
    max_stock: float | None
    coverage_days: float | None
    rotation_rate: float | None
    days_until_reorder: int | None

    min_projected_stock: float | None
    projected_stock_at_lead_time: float | None
    stockout_date: date | None
    days_until_stockout: int | None
    deficit_quantity: float
    deficit_value: float
    excess_quantity: float
    excess_value: float

    status: StockStatus
    priority_score: float = Field(ge=0, le=100)
    level: AlertLevel
    notes: list[str] = Field(default_factory=list)
    explanation: dict[str, Any] = Field(default_factory=dict)
    projection: list[ProjectionPoint] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Alertes / recommandations
# ---------------------------------------------------------------------------
class Alert(BaseModel):
    """Alerte persistee (table ``alertes``)."""

    id: str
    product_id: str
    product_reference: str
    product_name: str
    supplier_id: str | None = None
    type: AlertType
    level: AlertLevel
    message: str
    justification: str
    priority_score: float
    metrics: dict[str, Any] = Field(default_factory=dict)
    status: AlertStatus = AlertStatus.NOUVELLE
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None = None
    history: list[dict[str, Any]] = Field(default_factory=list)


class Recommendation(BaseModel):
    """Proposition de reapprovisionnement (table ``recommandations``)."""

    id: str
    product_id: str
    product_reference: str
    product_name: str
    supplier_id: str | None
    supplier_name: str | None
    status: RecommendationStatus = RecommendationStatus.PROPOSEE
    urgency: Urgency

    recommended_quantity: float
    min_order_qty: float
    pack_size: int
    order_date: date
    expected_stockout_date: date | None
    coverage_after_delivery_days: float | None
    estimated_cost: float
    eoq: float | None
    justification: str
    explanation: dict[str, Any] = Field(default_factory=dict)
    link_alert_id: str | None = None

    validated_quantity: float | None = None
    validated_order_date: date | None = None
    validated_by: int | None = None
    comment: str | None = None
    created_at: datetime
    updated_at: datetime
    history: list[dict[str, Any]] = Field(default_factory=list)


class SupplierOrderGroup(BaseModel):
    supplier_id: str | None
    supplier_name: str | None
    lead_time_days: int
    earliest_order_date: date | None
    total_estimated_cost: float
    items: list[Recommendation]


class Kpis(BaseModel):
    """Indicateurs du tableau de bord (F22)."""

    as_of: date
    products_analyzed: int
    stock_value: float
    stockout_rate: float
    average_coverage_days: float | None
    rotation_rate: float | None
    active_alerts: int
    alerts_by_level: dict[str, int]
    alerts_by_type: dict[str, int]
    products_rupture: int
    products_risk: int
    products_overstock: int
    pending_recommendations: int
    pending_order_value: float
    top_priorities: list[dict[str, Any]] = Field(default_factory=list)


class RunResult(BaseModel):
    as_of: date
    analyses: list[ProductAnalysis]
    alerts: list[Alert]
    recommendations: list[Recommendation]
    kpis: Kpis
