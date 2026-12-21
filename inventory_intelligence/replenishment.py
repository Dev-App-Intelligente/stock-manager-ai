"""Moteur de recommandations de reapprovisionnement (tache M4.7, besoins F17-F19).

Quantite proposee
-----------------
1. besoin net = demande prevue sur (delai de livraison + periode de revue)
   + stock de securite - stock disponible - commandes en cours ;
2. on commande au moins l'EOQ (quantite economique de commande) pour limiter
   le nombre de commandes ;
3. on respecte la quantite minimale de commande et le conditionnement du
   fournisseur (arrondi au lot superieur) ;
4. on plafonne au stock maximum sauf si le produit est en rupture imminente.

Date de commande
----------------
Aujourd'hui si le stock est deja sous le point de commande, sinon le premier
jour ou le stock projete passe sous ce point.
"""

from __future__ import annotations

import csv
import io
import math
from datetime import date, datetime, timedelta, timezone
from typing import Any

from inventory_intelligence.config import Thresholds
from inventory_intelligence.formatting import fmt_date, fmt_number
from inventory_intelligence.schemas import (
    AlertType,
    ForecastPoint,
    Product,
    ProductAnalysis,
    Recommendation,
    RecommendationStatus,
    StockStatus,
    SupplierOrderGroup,
    Urgency,
)
from inventory_intelligence.alert_engine import alert_id_for
from inventory_intelligence.stock_analysis import compute_eoq

_ORDERABLE_STATUSES = {
    StockStatus.RUPTURE,
    StockStatus.RISQUE_RUPTURE,
    StockStatus.SOUS_SEUIL,
}

_ACTIVE_RECOMMENDATION_STATUSES = {
    RecommendationStatus.PROPOSEE,
    RecommendationStatus.VALIDEE,
    RecommendationStatus.MODIFIEE,
}


def protection_window_days(product: Product, cfg: Thresholds) -> int:
    return max(0, product.lead_time_days) + max(0, cfg.review_period_days)


def forecasted_demand(
    analysis: ProductAnalysis,
    forecasts: list[ForecastPoint],
    window_days: int,
) -> tuple[float, bool]:
    """Somme des previsions sur la fenetre de protection.

    Retourne ``(quantite, fiabilite)``. Si les previsions ne couvrent pas au
    moins la moitie de la fenetre, on retombe sur ``demande moyenne x jours``
    et on signale l'approximation (``fiabilite=False``).
    """
    if window_days <= 0:
        return 0.0, True
    window_end = analysis.as_of + timedelta(days=window_days)
    points = [f for f in forecasts if analysis.as_of < f.date <= window_end]
    expected_days = window_days
    if len(points) < max(1, expected_days // 2):
        return round(analysis.demand.mean_daily * window_days, 2), False
    return round(sum(max(0.0, f.quantity) for f in points), 2), True


def build_recommendation(
    analysis: ProductAnalysis,
    product: Product,
    forecasts: list[ForecastPoint],
    thresholds: Thresholds | None = None,
    now: datetime | None = None,
) -> Recommendation | None:
    """Construit la proposition de commande, ou ``None`` si aucune n'est utile."""
    cfg = thresholds or Thresholds()
    now = now or datetime.now(timezone.utc)
    if analysis.status not in _ORDERABLE_STATUSES:
        return None

    window_days = protection_window_days(product, cfg)
    protection_demand, forecast_complete = forecasted_demand(analysis, forecasts, window_days)

    net_requirement = (
        protection_demand + analysis.safety_stock - analysis.current_stock - analysis.on_order_qty
    )
    ordering_cost = (
        product.ordering_cost if product.ordering_cost is not None else cfg.default_ordering_cost
    )
    holding_rate = (
        product.holding_rate if product.holding_rate is not None else cfg.default_holding_rate
    )
    eoq = compute_eoq(analysis.annual_demand, ordering_cost, product.unit_price, holding_rate)
    min_order_qty = (
        product.min_order_qty if product.min_order_qty is not None else cfg.default_min_order_qty
    )
    pack_size = product.pack_size if product.pack_size is not None else cfg.default_pack_size
    pack_size = max(1, int(pack_size))
    min_order_qty = max(0.0, float(min_order_qty))

    quantity = max(net_requirement, eoq or 0.0)
    if quantity <= 0:
        return None

    cap_applied = False
    cap_ignored = False
    if product.max_stock is not None and product.max_stock > 0:
        cap = max(0.0, product.max_stock - analysis.current_stock - analysis.on_order_qty)
        critical = analysis.status in {StockStatus.RUPTURE, StockStatus.RISQUE_RUPTURE}
        if cap <= 0 and critical:
            cap_ignored = True
        elif cap <= 0:
            return None
        else:
            quantity = min(quantity, cap)
            cap_applied = True

    quantity = max(quantity, min_order_qty)
    quantity = math.ceil(quantity / pack_size) * pack_size

    order_date = _recommended_order_date(analysis, cfg)
    urgency = _urgency(order_date, analysis.as_of)

    coverage_after_delivery: float | None = None
    if analysis.demand.mean_daily > 1e-9:
        stock_after_delivery = (
            analysis.current_stock + quantity - analysis.demand.mean_daily * product.lead_time_days
        )
        coverage_after_delivery = round(stock_after_delivery / analysis.demand.mean_daily, 1)

    estimated_cost = round(quantity * product.unit_price, 2)

    explanation: dict[str, Any] = {
        "protection_window_days": window_days,
        "protection_demand": protection_demand,
        "forecast_complete": forecast_complete,
        "safety_stock": analysis.safety_stock,
        "current_stock": analysis.current_stock,
        "on_order_qty": analysis.on_order_qty,
        "net_requirement": round(net_requirement, 2),
        "eoq": eoq,
        "ordering_cost": ordering_cost,
        "holding_rate": holding_rate,
        "min_order_qty": min_order_qty,
        "pack_size": pack_size,
        "max_stock_cap_applied": cap_applied,
        "max_stock_cap_ignored_for_critical": cap_ignored,
        "formulas": {
            "net_requirement": (
                "demand_over(lead_time + review) + safety_stock - current_stock - on_order"
            ),
            "eoq": "sqrt(2 * annual_demand * ordering_cost / (unit_price * holding_rate))",
            "quantity": "max(net_requirement, eoq), arrondi au lot superieur, plafonne au stock max",
        },
    }

    return Recommendation(
        id=_recommendation_id(analysis.product_id),
        product_id=analysis.product_id,
        product_reference=analysis.reference,
        product_name=analysis.designation,
        supplier_id=analysis.supplier_id,
        supplier_name=analysis.supplier_name,
        urgency=urgency,
        recommended_quantity=float(quantity),
        min_order_qty=min_order_qty,
        pack_size=pack_size,
        order_date=order_date,
        expected_stockout_date=analysis.stockout_date,
        coverage_after_delivery_days=coverage_after_delivery,
        estimated_cost=estimated_cost,
        eoq=eoq,
        justification=_justification(
            analysis,
            product,
            cfg,
            window_days=window_days,
            protection_demand=protection_demand,
            net_requirement=net_requirement,
            eoq=eoq,
            quantity=quantity,
            pack_size=pack_size,
            order_date=order_date,
            cap_applied=cap_applied,
            cap_ignored=cap_ignored,
        ),
        explanation=explanation,
        link_alert_id=(
            alert_id_for(analysis.product_id, AlertType(analysis.status.value))
            if analysis.status is not StockStatus.OK
            else None
        ),
        created_at=now,
        updated_at=now,
        history=[{"at": now.isoformat(), "event": "CREATION"}],
    )


def _recommendation_id(product_id: str) -> str:
    from uuid import NAMESPACE_URL, uuid5

    return str(uuid5(NAMESPACE_URL, f"stock-intelligence/recommendation/{product_id}"))


def _recommended_order_date(analysis: ProductAnalysis, cfg: Thresholds) -> date:
    if analysis.current_stock <= analysis.reorder_point:
        return analysis.as_of
    below_rop = next(
        (p for p in analysis.projection if p.projected_stock <= analysis.reorder_point), None
    )
    if below_rop is not None:
        return max(analysis.as_of, below_rop.date)
    if analysis.demand.mean_daily > 1e-9:
        days = int(
            max(0.0, analysis.current_stock - analysis.reorder_point)
            // analysis.demand.mean_daily
        )
        return analysis.as_of + timedelta(days=days)
    return analysis.as_of


def _urgency(order_date: date, as_of: date) -> Urgency:
    delta = (order_date - as_of).days
    if delta <= 0:
        return Urgency.IMMEDIATE
    if delta <= 7:
        return Urgency.CETTE_SEMAINE
    return Urgency.PLANIFIEE


def _justification(
    analysis: ProductAnalysis,
    product: Product,
    cfg: Thresholds,
    *,
    window_days: int,
    protection_demand: float,
    net_requirement: float,
    eoq: float | None,
    quantity: float,
    pack_size: int,
    order_date: date,
    cap_applied: bool,
    cap_ignored: bool,
) -> str:
    parts = [
        f"Demande prevue sur {window_days} jours (delai {product.lead_time_days} + revue "
        f"{cfg.review_period_days}) = {fmt_number(protection_demand)} unite(s).",
        f"Stock de securite {fmt_number(analysis.safety_stock, 2)}, stock actuel "
        f"{fmt_number(analysis.current_stock)}, en commande {fmt_number(analysis.on_order_qty)} "
        f"=> besoin net {fmt_number(max(0.0, net_requirement), 2)}.",
        f"EOQ = {fmt_number(eoq, 2) if eoq is not None else 'non calcule'}.",
        f"Quantite proposee : {fmt_number(quantity)} unite(s) (lot de {pack_size}).",
    ]
    if cap_applied:
        parts.append(
            f"Quantite plafonnee au stock maximum ({fmt_number(product.max_stock or 0)})."
        )
    if cap_ignored:
        parts.append(
            "Plafond de stock maximum ignore : le produit est en rupture ou en risque de rupture."
        )
    parts.append(
        f"Date de commande recommandee : {fmt_date(order_date)}"
        + (
            f" (rupture prevue le {fmt_date(analysis.stockout_date)})."
            if analysis.stockout_date
            else "."
        )
    )
    return " ".join(parts)


# ---------------------------------------------------------------------------
# Regroupement par fournisseur / export (F19, F21)
# ---------------------------------------------------------------------------
def group_by_supplier(
    recommendations: list[Recommendation],
    products_by_id: dict[str, Product],
) -> list[SupplierOrderGroup]:
    """Regroupe les propositions actives par fournisseur (F19)."""
    groups: dict[str, list[Recommendation]] = {}
    for recommendation in recommendations:
        if recommendation.status not in _ACTIVE_RECOMMENDATION_STATUSES:
            continue
        groups.setdefault(recommendation.supplier_id or "SANS_FOURNISSEUR", []).append(
            recommendation
        )

    result: list[SupplierOrderGroup] = []
    for supplier_id, items in groups.items():
        lead_times = [
            products_by_id[item.product_id].lead_time_days
            for item in items
            if item.product_id in products_by_id
        ]
        result.append(
            SupplierOrderGroup(
                supplier_id=None if supplier_id == "SANS_FOURNISSEUR" else supplier_id,
                supplier_name=items[0].supplier_name,
                lead_time_days=max(lead_times, default=0),
                earliest_order_date=min(item.order_date for item in items),
                total_estimated_cost=round(sum(item.estimated_cost for item in items), 2),
                items=items,
            )
        )
    result.sort(key=lambda g: (g.earliest_order_date or date.max, -(g.total_estimated_cost)))
    return result


CSV_COLUMNS = [
    "reference",
    "designation",
    "fournisseur",
    "quantite_recommandee",
    "date_commande",
    "urgence",
    "prix_unitaire",
    "cout_estime",
    "statut",
    "justification",
]


def recommendations_to_csv(
    recommendations: list[Recommendation],
    products_by_id: dict[str, Product],
) -> str:
    """Export CSV compatible Excel francais (separateur ';' et BOM UTF-8)."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for recommendation in recommendations:
        product = products_by_id.get(recommendation.product_id)
        writer.writerow(
            [
                recommendation.product_reference,
                recommendation.product_name,
                recommendation.supplier_name or "",
                _decimal(recommendation.recommended_quantity),
                recommendation.order_date.isoformat(),
                recommendation.urgency.value,
                _decimal(product.unit_price if product else 0.0),
                _decimal(recommendation.estimated_cost),
                recommendation.status.value,
                recommendation.justification,
            ]
        )
    return "\ufeff" + buffer.getvalue()


def _decimal(value: float) -> str:
    return f"{value:.2f}".replace(".", ",")
