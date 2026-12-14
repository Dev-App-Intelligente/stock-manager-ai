"""Moteur d'alertes (taches M4.6, M4.8, M4.9).

Transforme un ``ProductAnalysis`` en alerte exploitable :

* classification par niveau de criticite (INFORMATION / AVERTISSEMENT /
  CRITIQUE, F15) ;
* message redige en francais avec les chiffres reels ;
* justification detaillee (M4.9 / explicabilite) : chaque alerte expose les
  entrees, les formules et les resultats intermediaires dans ``metrics``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid5, NAMESPACE_URL

from inventory_intelligence.config import Thresholds
from inventory_intelligence.formatting import fmt_date, fmt_days, fmt_money, fmt_number
from inventory_intelligence.schemas import (
    Alert,
    AlertStatus,
    AlertType,
    ProductAnalysis,
    StockStatus,
)

_ALERT_TYPE_BY_STATUS: dict[StockStatus, AlertType] = {
    StockStatus.RUPTURE: AlertType.RUPTURE,
    StockStatus.RISQUE_RUPTURE: AlertType.RISQUE_RUPTURE,
    StockStatus.SOUS_SEUIL: AlertType.SOUS_SEUIL,
    StockStatus.SURSTOCK: AlertType.SURSTOCK,
}


def alert_id_for(product_id: str, alert_type: AlertType) -> str:
    """Identifiant stable : une alerte par couple (produit, type).

    La stabilite permet de conserver le statut (VUE, TRAITEE...) d'un jour a
    l'autre et de faire le lien avec la table ``alertes``.
    """
    return str(uuid5(NAMESPACE_URL, f"stock-intelligence/alert/{product_id}/{alert_type.value}"))


def build_alert(
    analysis: ProductAnalysis,
    thresholds: Thresholds | None = None,
    now: datetime | None = None,
) -> Alert | None:
    """Construit l'alerte associee a une analyse (``None`` si statut OK)."""
    if analysis.status is StockStatus.OK:
        return None

    alert_type = _ALERT_TYPE_BY_STATUS[analysis.status]
    now = now or datetime.now(timezone.utc)
    message = compose_message(analysis, thresholds or Thresholds())

    return Alert(
        id=alert_id_for(analysis.product_id, alert_type),
        product_id=analysis.product_id,
        product_reference=analysis.reference,
        product_name=analysis.designation,
        supplier_id=analysis.supplier_id,
        type=alert_type,
        level=analysis.level,
        message=message,
        justification=compose_justification(analysis, thresholds or Thresholds()),
        priority_score=analysis.priority_score,
        metrics=alert_metrics(analysis),
        status=AlertStatus.NOUVELLE,
        created_at=now,
        updated_at=now,
        history=[{"at": now.isoformat(), "event": "CREATION", "level": analysis.level.value}],
    )


# ---------------------------------------------------------------------------
# Redaction
# ---------------------------------------------------------------------------
def compose_message(analysis: ProductAnalysis, cfg: Thresholds) -> str:
    """Message court, affichable tel quel dans le tableau de bord."""
    product = f"{analysis.reference} - {analysis.designation}"
    currency = cfg.currency

    if analysis.status is StockStatus.RUPTURE:
        deficit = (
            f"{fmt_number(analysis.deficit_quantity)} unite(s) manquante(s) sur l'horizon analyse"
            if analysis.deficit_quantity > 0
            else "aucune unite disponible"
        )
        return (
            f"Rupture de stock sur {product} : stock disponible "
            f"{fmt_number(analysis.current_stock)} pour un point de commande de "
            f"{fmt_number(analysis.reorder_point)} ; {deficit}."
        )

    if analysis.status is StockStatus.RISQUE_RUPTURE:
        moment = (
            f"des le {fmt_date(analysis.stockout_date)}"
            if analysis.stockout_date
            else "avant la fin du delai de livraison"
        )
        projected = (
            f"stock projete a l'arrivee de commande : "
            f"{fmt_number(analysis.projected_stock_at_lead_time)} unite(s)"
            if analysis.projected_stock_at_lead_time is not None
            else "stock projete non calculable (previsions indisponibles)"
        )
        return (
            f"Risque de rupture sur {product} : rupture prevue {moment} "
            f"(delai de livraison {analysis.lead_time_days} jours) ; {projected}."
        )

    if analysis.status is StockStatus.SOUS_SEUIL:
        return (
            f"Stock sous le point de commande pour {product} : "
            f"{fmt_number(analysis.current_stock)} unite(s) en stock pour un seuil de "
            f"{fmt_number(analysis.reorder_point)} (couverture "
            f"{fmt_days(analysis.coverage_days)}, delai de livraison "
            f"{analysis.lead_time_days} jours)."
        )

    coverage = (
        f"couverture {fmt_days(analysis.coverage_days)}"
        if analysis.coverage_days is not None
        else "couverture illimitee (aucune demande sur la periode)"
    )
    return (
        f"Surstock sur {product} : {fmt_number(analysis.current_stock)} unite(s), "
        f"{coverage} (seuil {fmt_number(cfg.max_coverage_days)} jours) et une rotation de "
        f"{fmt_number(analysis.rotation_rate, 2)}/an "
        f"(seuil {fmt_number(cfg.low_rotation_threshold)}). Capital immobilise "
        f"estime : {fmt_money(analysis.excess_value, currency)}."
    )


def compose_justification(analysis: ProductAnalysis, cfg: Thresholds) -> str:
    """Explication auditable : formules, entrees et resultat (M4.9)."""
    demand = analysis.demand
    z = analysis.explanation["z_score"]
    formula = (
        f"Stock de securite = z({fmt_number(analysis.explanation['service_level'] * 100)}%) "
        f"x sqrt(LT x sigma^2 + moyenne^2 x sigma_LT^2) = {fmt_number(z, 3)} x "
        f"sqrt({analysis.lead_time_days} x {fmt_number(demand.std_daily, 2)}^2 + "
        f"{fmt_number(demand.mean_daily, 2)}^2 x "
        f"{fmt_number(analysis.explanation['lead_time_std_days'], 2)}^2) = "
        f"{fmt_number(analysis.safety_stock, 2)}."
    )
    rop = (
        f"Point de commande = demande moyenne x delai + stock de securite = "
        f"{fmt_number(demand.mean_daily, 2)} x {analysis.lead_time_days} + "
        f"{fmt_number(analysis.safety_stock, 2)} = {fmt_number(analysis.reorder_point, 2)}."
    )
    projection = (
        f"Projection : stock actuel {fmt_number(analysis.current_stock)} + en cours "
        f"{fmt_number(analysis.on_order_qty)} ; stock minimal projete "
        f"{fmt_number(analysis.min_projected_stock)}"
        + (f" ; rupture le {fmt_date(analysis.stockout_date)}" if analysis.stockout_date else "")
        + "."
    )
    source = {
        "HISTORY": f"Historique : {demand.observed_days} jours avec sorties sur la fenetre "
        f"{fmt_date(demand.window_start)} - {fmt_date(demand.window_end)}.",
        "FORECAST": "Demande deduite des previsions (historique insuffisant).",
        "NONE": "Aucune donnee de demande disponible.",
    }[demand.source]
    return " ".join(
        [
            f"Demande moyenne {fmt_number(demand.mean_daily, 2)} unite(s)/jour, "
            f"ecart-type {fmt_number(demand.std_daily, 2)}.",
            formula,
            rop,
            projection,
            source,
        ]
    )


def alert_metrics(analysis: ProductAnalysis) -> dict[str, Any]:
    """Instantané des chiffres ayant conduit a l'alerte (traçabilite)."""
    return {
        "current_stock": analysis.current_stock,
        "on_order_qty": analysis.on_order_qty,
        "safety_stock": analysis.safety_stock,
        "reorder_point": analysis.reorder_point,
        "max_stock": analysis.max_stock,
        "lead_time_days": analysis.lead_time_days,
        "coverage_days": analysis.coverage_days,
        "rotation_rate": analysis.rotation_rate,
        "mean_daily_demand": analysis.demand.mean_daily,
        "std_daily_demand": analysis.demand.std_daily,
        "stockout_date": analysis.stockout_date.isoformat() if analysis.stockout_date else None,
        "days_until_stockout": analysis.days_until_stockout,
        "projected_stock_at_lead_time": analysis.projected_stock_at_lead_time,
        "deficit_quantity": analysis.deficit_quantity,
        "deficit_value": analysis.deficit_value,
        "excess_quantity": analysis.excess_quantity,
        "excess_value": analysis.excess_value,
        "priority_score": analysis.priority_score,
        "status": analysis.status.value,
    }


def sort_alerts(alerts: list[Alert]) -> list[Alert]:
    """Tri par priorite decroissante puis criticite (M4.8)."""
    order = {"CRITIQUE": 0, "AVERTISSEMENT": 1, "INFORMATION": 2}
    return sorted(alerts, key=lambda a: (-a.priority_score, order[a.level.value], a.product_reference))
