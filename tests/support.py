"""Fabriques de donnees pour les tests du module M4 (dates fixes, deterministes)."""

from __future__ import annotations

from datetime import date, timedelta

from inventory_intelligence.schemas import ForecastPoint, Movement, Product

#: Date de reference des tests : un lundi, pour stabiliser les scenarios.
AS_OF = date(2026, 6, 1)


def make_product(**overrides: object) -> Product:
    base: dict[str, object] = {
        "id": "P-001",
        "reference": "REF-001",
        "designation": "Produit de test",
        "category": "Test",
        "supplier_id": "S1",
        "supplier_name": "Fournisseur Test",
        "unit_price": 100.0,
        "lead_time_days": 7,
        "current_stock": 100.0,
        "on_order_qty": 0.0,
    }
    base.update(overrides)
    return Product(**base)  # type: ignore[arg-type]


def make_movements(
    daily_quantity: float,
    *,
    product_id: str = "P-001",
    days: int = 90,
    as_of: date = AS_OF,
    variation: float = 0.0,
) -> list[Movement]:
    """Genere ``days`` jours de sorties, du plus ancien au plus recent.

    ``variation`` ajoute un motif cyclique (+v, 0, -v) pour obtenir un
    ecart-type non nul de facon parfaitement deterministe.
    """
    movements: list[Movement] = []
    for index in range(days):
        day = as_of - timedelta(days=days - 1 - index)
        quantity = daily_quantity + (variation * ((index % 3) - 1))
        if quantity <= 0:
            continue
        movements.append(
            Movement(
                id=f"M-{index}",
                product_id=product_id,
                type="SORTIE",
                quantity=quantity,
                date=day,
            )
        )
    return movements


def make_forecasts(
    daily_quantity: float,
    *,
    product_id: str = "P-001",
    days: int = 30,
    as_of: date = AS_OF,
    start_offset: int = 1,
    sigma: float = 0.0,
) -> list[ForecastPoint]:
    points: list[ForecastPoint] = []
    for index in range(days):
        day = as_of + timedelta(days=start_offset + index)
        points.append(
            ForecastPoint(
                product_id=product_id,
                date=day,
                quantity=daily_quantity,
                lower=max(0.0, daily_quantity - 1.96 * sigma),
                upper=daily_quantity + 1.96 * sigma,
                model="TEST",
            )
        )
    return points
