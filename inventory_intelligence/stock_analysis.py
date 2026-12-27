"""Moteur d'analyse des stocks (taches M4.1 a M4.5).

Le module est volontairement **pur** : aucune dependance a la base de donnees,
aucun etat. On lui fournit un produit, ses mouvements et ses previsions, il
renvoie un ``ProductAnalysis`` complet. Cela permet de le tester unitairement
et de l'appeler depuis FastAPI, Streamlit ou un notebook.

Formules implementees
---------------------
Stock de securite (F12 / M4.2) ::

    SS = z(SL) * sqrt(LT * sigma_d^2 + d_barre^2 * sigma_LT^2)

avec ``z(SL)`` le quantile normal du niveau de service, ``LT`` le delai de
livraison moyen, ``sigma_d`` l'ecart-type de la demande journaliere,
``d_barre`` la demande journaliere moyenne et ``sigma_LT`` l'ecart-type du
delai fournisseur.

Point de commande (M4.3) ::

    ROP = d_barre * LT + SS

Stock projete (M4.4) ::

    stock(t) = stock_actuel + en_cours_de_commande - somme(demande prevue jusqu'a t)

Ces formules correspondent aux besoins F12 a F15 du cahier des charges.
"""

from __future__ import annotations

import math
from datetime import date, timedelta

from inventory_intelligence.config import Thresholds, z_score
from inventory_intelligence.schemas import (
    DEMAND_MOVEMENT_TYPES,
    AlertLevel,
    DemandProfile,
    ForecastPoint,
    Movement,
    Product,
    ProductAnalysis,
    ProjectionPoint,
    StockStatus,
)

_EPS = 1e-9


# ---------------------------------------------------------------------------
# Demande historique
# ---------------------------------------------------------------------------
def build_daily_demand(
    movements: list[Movement],
    product_id: str,
    end_date: date,
    window_days: int,
) -> dict[date, float]:
    """Serie journaliere de demande (sorties) sur ``window_days`` jours.

    Les jours sans mouvement valent 0 : c'est indispensable pour les produits a
    demande intermittente (sinon l'ecart-type est sous-estime).
    """
    start_date = end_date - timedelta(days=window_days - 1)
    series: dict[date, float] = {}
    current = start_date
    while current <= end_date:
        series[current] = 0.0
        current += timedelta(days=1)

    for movement in movements:
        if movement.product_id != product_id:
            continue
        if movement.type not in DEMAND_MOVEMENT_TYPES:
            continue
        if start_date <= movement.date <= end_date:
            series[movement.date] += movement.quantity
    return series


def compute_demand_stats(
    product_id: str,
    movements: list[Movement],
    forecasts: list[ForecastPoint],
    thresholds: Thresholds,
    as_of: date,
) -> DemandProfile:
    """Estime la demande moyenne et son ecart-type (M4.1).

    Strategie de repli (documentee dans l'explication du produit) :

    1. historique suffisant dans la fenetre -> ``HISTORY`` ;
    2. historique court mais exploitable -> ``HISTORY`` + note ;
    3. sinon, dispersion deduite de l'intervalle de confiance des previsions
       -> ``FORECAST`` ;
    4. sinon -> ``NONE`` (moyenne nulle).
    """
    # La fenetre d'analyse est toujours celle des ``history_window_days``
    # derniers jours jusqu'a ``as_of`` : un produit dont les dernieres ventes
    # sont anciennes est bien detecte comme dormant (pas de demande recente).
    known_dates = sorted(
        m.date for m in movements if m.product_id == product_id and m.date <= as_of
    )
    window_end = as_of
    window_start = window_end - timedelta(days=thresholds.history_window_days - 1)

    # Un produit ne peut pas avoir de la demande avant sa premiere trace : on
    # tronque la fenetre a la premiere date connue pour ne pas diluer la moyenne
    # avec des zeros qui ne correspondent a aucune existence du produit.
    # Exception : si l'existence observee est plus courte que ``min_history_days``
    # (ex. un seul jour de vente a 80 995 unites), on conserve la fenetre
    # standard pour ne pas extrapoler un pic journalier isole sur quelques jours.
    effective_start = window_start
    if known_dates and known_dates[0] > window_start:
        first_known = known_dates[0]
        existence_days = (window_end - first_known).days + 1
        if existence_days >= thresholds.min_history_days:
            effective_start = first_known
    effective_days = (window_end - effective_start).days + 1
    series = build_daily_demand(movements, product_id, window_end, effective_days)

    values = list(series.values())
    total = float(sum(values))

    if known_dates and (effective_days >= thresholds.min_history_days or total > 0):
        return DemandProfile(
            mean_daily=round(total / len(values), 4),
            std_daily=round(_std(values), 4),
            observed_days=sum(1 for v in values if v > 0),
            total_quantity=round(total, 2),
            source="HISTORY",
            window_start=effective_start,
            window_end=window_end,
        )

    future = [f for f in forecasts if f.date >= as_of]
    if future:
        quantities = [max(0.0, f.quantity) for f in future]
        mean_daily = sum(quantities) / len(quantities)
        intervals = [
            (f.upper - f.lower) / 3.92
            for f in future
            if f.lower is not None and f.upper is not None
        ]
        if intervals:
            std_daily = sum(intervals) / len(intervals)
        else:
            std_daily = 0.30 * mean_daily  # heuristique explicite
        return DemandProfile(
            mean_daily=round(mean_daily, 4),
            std_daily=round(std_daily, 4),
            observed_days=len(future),
            total_quantity=round(sum(quantities), 2),
            source="FORECAST",
            window_start=as_of,
            window_end=future[-1].date,
        )

    return DemandProfile(
        mean_daily=0.0,
        std_daily=0.0,
        observed_days=0,
        total_quantity=0.0,
        source="NONE",
        window_start=window_start,
        window_end=window_end,
    )


def _std(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    variance = sum((v - mean) ** 2 for v in values) / (len(values) - 1)
    return math.sqrt(variance)


# ---------------------------------------------------------------------------
# Parametres de gestion
# ---------------------------------------------------------------------------
def compute_safety_stock(
    mean_daily: float,
    std_daily: float,
    lead_time_days: float,
    lead_time_std_days: float,
    service_level: float,
) -> float:
    """Stock de securite (M4.2).

    Prend en compte l'incertitude de la demande *et* celle du delai
    fournisseur. Si ``sigma_LT`` vaut 0, on retombe sur la formule classique
    ``z * sigma_d * sqrt(LT)``.
    """
    if lead_time_days <= 0:
        return 0.0
    variance = (lead_time_days * std_daily**2) + ((mean_daily * lead_time_std_days) ** 2)
    return round(z_score(service_level) * math.sqrt(max(0.0, variance)), 2)


def compute_reorder_point(mean_daily: float, lead_time_days: float, safety_stock: float) -> float:
    """Point de commande = demande pendant le delai + stock de securite (M4.3)."""
    return round(mean_daily * lead_time_days + safety_stock, 2)


def compute_eoq(
    annual_demand: float,
    ordering_cost: float,
    unit_price: float,
    holding_rate: float,
) -> float | None:
    """Quantite economique de commande : sqrt(2 * D * S / (prix * taux))."""
    if annual_demand <= 0 or unit_price <= 0 or holding_rate <= 0:
        return None
    holding_cost = unit_price * holding_rate
    return round(math.sqrt((2 * annual_demand * ordering_cost) / holding_cost), 2)


# ---------------------------------------------------------------------------
# Projection du stock
# ---------------------------------------------------------------------------
def project_stock(
    current_stock: float,
    on_order_qty: float,
    forecasts: list[ForecastPoint],
    as_of: date,
    horizon_days: int,
) -> list[ProjectionPoint]:
    """Projette le stock jour par jour a partir des previsions (M4.4)."""
    horizon_end = as_of + timedelta(days=horizon_days)
    points = sorted(
        (f for f in forecasts if as_of < f.date <= horizon_end),
        key=lambda f: f.date,
    )
    stock = current_stock + on_order_qty
    projection: list[ProjectionPoint] = []
    for point in points:
        stock -= self_or_zero(point.quantity)
        projection.append(
            ProjectionPoint(
                date=point.date,
                demand=round(point.quantity, 2),
                projected_stock=round(stock, 2),
            )
        )
    return projection


def self_or_zero(value: float | None) -> float:
    return value if value is not None else 0.0


# ---------------------------------------------------------------------------
# Analyse complete
# ---------------------------------------------------------------------------
def analyze_product(
    product: Product,
    movements: list[Movement],
    forecasts: list[ForecastPoint],
    thresholds: Thresholds | None = None,
    as_of: date | None = None,
) -> ProductAnalysis:
    """Analyse complete d'un produit : statut, priorite et justification."""
    cfg = thresholds or Thresholds()
    as_of = as_of or date.today()
    notes: list[str] = []

    demand = compute_demand_stats(product.id, movements, forecasts, cfg, as_of)
    if demand.source == "HISTORY" and 0 < demand.observed_days < cfg.min_history_days:
        notes.append(
            f"Demande observee sur peu de jours ({demand.observed_days} jour(s) avec des "
            "sorties) : estimations a consolider."
        )
    elif demand.source == "FORECAST":
        notes.append("Aucun historique exploitable : demande estimee a partir des previsions.")
    elif demand.source == "NONE":
        notes.append("Aucune donnee de demande : stock de securite nul, analyse de couverture limitee.")

    lead_time = product.lead_time_days
    lead_time_std = (
        product.lead_time_std_days
        if product.lead_time_std_days is not None
        else cfg.default_lead_time_std_ratio * lead_time
    )
    service_level = product.service_level if product.service_level is not None else cfg.service_level

    manual_thresholds = (
        product.seuils_manuels
        and product.stock_securite is not None
        and product.point_commande is not None
    )
    if manual_thresholds:
        safety_stock = round(float(product.stock_securite or 0.0), 2)
        reorder_point = round(float(product.point_commande or 0.0), 2)
    else:
        safety_stock = compute_safety_stock(
            demand.mean_daily, demand.std_daily, lead_time, lead_time_std, service_level
        )
        reorder_point = compute_reorder_point(demand.mean_daily, lead_time, safety_stock)
    annual_demand = round(demand.mean_daily * 365, 2)

    horizon = max(cfg.default_horizon_days, lead_time + cfg.review_period_days)
    projection = project_stock(
        product.current_stock, product.on_order_qty, forecasts, as_of, horizon
    )

    stockout_point = next((p for p in projection if p.projected_stock < 0), None)
    min_projected = min((p.projected_stock for p in projection), default=None)

    projected_at_lt = None
    for point in projection:
        if point.date <= as_of + timedelta(days=lead_time):
            projected_at_lt = point.projected_stock
        else:
            break

    deficit_quantity = max(0.0, -(min_projected or 0.0))
    deficit_value = round(deficit_quantity * product.unit_price, 2)

    if demand.mean_daily > _EPS:
        coverage_days: float | None = round(product.current_stock / demand.mean_daily, 1)
        rotation_rate: float | None = (
            round(annual_demand / product.current_stock, 2)
            if product.current_stock > _EPS
            else None
        )
        if manual_thresholds:
            target_stock = reorder_point + demand.mean_daily * cfg.review_period_days
        else:
            target_stock = demand.mean_daily * (lead_time + cfg.review_period_days) + safety_stock
    else:
        coverage_days = None
        rotation_rate = 0.0 if product.current_stock > 0 else None
        target_stock = 0.0

    excess_quantity = round(max(0.0, product.current_stock - target_stock), 2)
    excess_value = round(excess_quantity * product.unit_price, 2)

    max_stock_exceeded = product.max_stock is not None and product.current_stock > product.max_stock
    overstock = (
        (coverage_days is not None and coverage_days > cfg.max_coverage_days)
        or max_stock_exceeded
        or (
            rotation_rate is not None
            and demand.mean_daily > _EPS
            and rotation_rate < cfg.low_rotation_threshold
        )
        or (demand.mean_daily <= _EPS and product.current_stock > 0)
    )

    stockout_in_lead_time = (
        stockout_point is not None
        and (stockout_point.date - as_of).days <= lead_time
    )
    coverage_below_lead_time = coverage_days is not None and coverage_days <= lead_time
    projected_negative_at_lt = projected_at_lt is not None and projected_at_lt < 0

    has_demand_signal = demand.mean_daily > _EPS
    if product.current_stock <= 0:
        # Sans aucun signe de demande (ni historique ni prevision), un stock nul
        # est un produit dormant / sorti du catalogue, pas une rupture averee.
        status = StockStatus.RUPTURE if has_demand_signal else StockStatus.OK
    elif stockout_in_lead_time or coverage_below_lead_time or projected_negative_at_lt:
        # Rupture avant que le fournisseur puisse livrer -> criticite maximale.
        status = StockStatus.RISQUE_RUPTURE
    elif product.current_stock <= reorder_point:
        # Il faut commander maintenant, mais le delai de livraison reste couvert.
        status = StockStatus.SOUS_SEUIL
    elif overstock:
        status = StockStatus.SURSTOCK
    elif product.current_stock <= reorder_point * cfg.near_reorder_factor:
        status = StockStatus.SOUS_SEUIL
    else:
        status = StockStatus.OK

    days_until_stockout = (
        (stockout_point.date - as_of).days if stockout_point is not None else None
    )
    days_until_reorder: int | None = None
    if demand.mean_daily > _EPS:
        if product.current_stock <= reorder_point:
            days_until_reorder = 0
        else:
            first_below_rop = next(
                (p for p in projection if p.projected_stock <= reorder_point), None
            )
            if first_below_rop is not None:
                days_until_reorder = (first_below_rop.date - as_of).days
            else:
                days_until_reorder = int(
                    (product.current_stock - reorder_point) // demand.mean_daily
                )

    level = _level_for(status, product, reorder_point, excess_value, cfg)
    priority_score = _priority_score(
        status=status,
        days_until_stockout=days_until_stockout,
        lead_time_days=lead_time,
        horizon_days=horizon,
        deficit_value=deficit_value,
        excess_value=excess_value,
        rotation_rate=rotation_rate,
        near_reorder=near_reorder_point(product.current_stock, reorder_point, cfg),
        thresholds=cfg,
    )

    if demand.mean_daily <= _EPS and product.current_stock > 0:
        notes.append("Produit sans demande sur la periode : stock dormant a ecouler.")
    if product.on_order_qty > 0:
        notes.append(
            f"{product.on_order_qty:g} unite(s) en cours de commande pris(es) en compte dans la projection."
        )

    explanation = {
        "service_level": service_level,
        "z_score": z_score(service_level),
        "threshold_source": "MANUAL" if manual_thresholds else "COMPUTED",
        "lead_time_days": lead_time,
        "lead_time_std_days": round(lead_time_std, 3),
        "formulas": {
            "safety_stock": "z * sqrt(LT * sigma_d^2 + mean_daily^2 * sigma_LT^2)",
            "reorder_point": "mean_daily * LT + safety_stock",
            "projected_stock": "current_stock + on_order - cumsum(forecast)",
            "eoq": "sqrt(2 * annual_demand * ordering_cost / (unit_price * holding_rate))",
        },
        "demand": demand.model_dump(mode="json"),
        "target_stock": round(target_stock, 2),
        "stockout_within_lead_time": stockout_in_lead_time,
        "coverage_below_lead_time": coverage_below_lead_time,
        "max_stock_exceeded": max_stock_exceeded,
    }

    return ProductAnalysis(
        product_id=product.id,
        reference=product.reference,
        designation=product.designation,
        category=product.category,
        supplier_id=product.supplier_id,
        supplier_name=product.supplier_name,
        as_of=as_of,
        current_stock=product.current_stock,
        on_order_qty=product.on_order_qty,
        unit_price=product.unit_price,
        lead_time_days=lead_time,
        demand=demand,
        annual_demand=annual_demand,
        safety_stock=safety_stock,
        reorder_point=reorder_point,
        max_stock=product.max_stock,
        coverage_days=coverage_days,
        rotation_rate=rotation_rate,
        days_until_reorder=days_until_reorder,
        min_projected_stock=min_projected,
        projected_stock_at_lead_time=projected_at_lt,
        stockout_date=stockout_point.date if stockout_point else None,
        days_until_stockout=days_until_stockout,
        deficit_quantity=round(deficit_quantity, 2),
        deficit_value=deficit_value,
        excess_quantity=excess_quantity,
        excess_value=excess_value,
        status=status,
        priority_score=priority_score,
        level=level,
        notes=notes,
        explanation=explanation,
        projection=projection,
    )


def near_reorder_point(current_stock: float, reorder_point: float, cfg: Thresholds) -> bool:
    return current_stock <= reorder_point * cfg.near_reorder_factor


def _level_for(
    status: StockStatus,
    product: Product,
    reorder_point: float,
    excess_value: float,
    cfg: Thresholds,
) -> AlertLevel:
    if status is StockStatus.RUPTURE:
        return AlertLevel.CRITIQUE
    if status is StockStatus.RISQUE_RUPTURE:
        return AlertLevel.CRITIQUE if product.current_stock <= reorder_point else AlertLevel.AVERTISSEMENT
    if status is StockStatus.SOUS_SEUIL:
        return AlertLevel.AVERTISSEMENT if product.current_stock <= reorder_point else AlertLevel.INFORMATION
    if status is StockStatus.SURSTOCK:
        return (
            AlertLevel.AVERTISSEMENT
            if excess_value >= cfg.priority_value_scale / 2
            else AlertLevel.INFORMATION
        )
    return AlertLevel.INFORMATION


def _priority_score(
    *,
    status: StockStatus,
    days_until_stockout: int | None,
    lead_time_days: int,
    horizon_days: int,
    deficit_value: float,
    excess_value: float,
    rotation_rate: float | None,
    near_reorder: bool,
    thresholds: Thresholds,
) -> float:
    """Score de priorite 0-100 (M4.8), par bandes de statut disjointes.

    L'ordre metier est garanti : rupture > risque de rupture > sous seuil >
    surstock. A l'interieur de chaque bande, le score agrege l'urgence, la
    valeur financiere en jeu et le delai fournisseur :

    * RUPTURE          : 86 + 14 * (0,65 x valeur + 0,35 x delai)
    * RISQUE_RUPTURE   : 66 + 19 * (0,55 x urgence + 0,30 x valeur + 0,15 x delai)
    * SOUS_SEUIL       : 51 + 14 * (0,50 x besoin immediat + 0,30 x valeur + 0,20 x delai)
    * SURSTOCK         :  0 a 50 * (0,65 x capital immobilise + 0,35 x faible rotation)

    avec ``valeur = min(1, log1p(deficit) / log1p(echelle))`` et
    ``capital = min(1, excedent / echelle)``.
    """
    if status is StockStatus.OK:
        return 0.0

    lead_ratio = min(1.0, lead_time_days / 30.0)
    value_ratio = (
        min(1.0, math.log1p(deficit_value) / math.log1p(thresholds.priority_value_scale))
        if deficit_value > 0
        else 0.0
    )

    if status is StockStatus.SURSTOCK:
        capital = min(1.0, excess_value / thresholds.priority_value_scale)
        if rotation_rate is None:
            rotation_component = 1.0
        else:
            rotation_component = 1.0 - min(
                1.0, rotation_rate / thresholds.low_rotation_threshold
            )
        # Le surstock immobilise du capital mais ne perd pas de ventes : il
        # reste toujours sous les statuts necessitant une commande.
        score = 50.0 * (0.65 * capital + 0.35 * rotation_component)
        return round(score, 1)

    if status is StockStatus.SOUS_SEUIL:
        needs_order_now = 1.0 if near_reorder else 0.0
        score = 51.0 + 14.0 * (
            0.50 * needs_order_now + 0.30 * value_ratio + 0.20 * lead_ratio
        )
        return round(score, 1)

    if status is StockStatus.RUPTURE:
        score = 86.0 + 14.0 * (0.65 * value_ratio + 0.35 * lead_ratio)
        return round(min(score, 100.0), 1)

    # RISQUE_RUPTURE
    if days_until_stockout is not None:
        lead = max(lead_time_days, 1)
        urgency = 0.5 * max(0.0, 1.0 - days_until_stockout / lead) + 0.5 * max(
            0.0, 1.0 - days_until_stockout / max(horizon_days, 1)
        )
        urgency = min(1.0, max(0.0, urgency))
    else:
        # Pas de prevision disponible : le statut vient de la couverture
        # (stock / demande <= delai), l'urgence est donc elevee par defaut.
        urgency = 0.6
    score = 66.0 + 19.0 * (0.55 * urgency + 0.30 * value_ratio + 0.15 * lead_ratio)
    return round(min(score, 85.0), 1)
