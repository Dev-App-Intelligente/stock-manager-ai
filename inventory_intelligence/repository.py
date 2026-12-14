"""Acces aux donnees pour le module M4.

Le moteur ne connait que le protocole ``DataRepository``. En developpement, on
utilise ``InMemoryRepository`` alimente par des CSV (jeu de demonstration ou
export de M1/M3). En production, M1 branchera une implementation SQLAlchemy
sur PostgreSQL sans modifier le moteur.

Contrats attendus (colonnes des CSV) :

``products.csv``
    id, reference, designation, category, supplier_id, supplier_name,
    unit_price, lead_time_days, lead_time_std_days, current_stock,
    on_order_qty, max_stock, ordering_cost, holding_rate, service_level,
    min_order_qty, pack_size, active

``movements.csv``
    id, product_id, type (ENTREE|SORTIE|RETOUR|AJUSTEMENT), quantity, date,
    comment

``forecasts.csv`` (produit par M3)
    product_id, date, quantity, lower, upper, model
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Protocol

from inventory_intelligence.schemas import ForecastPoint, Movement, Product


class DataRepository(Protocol):
    """Interface minimale consommee par le moteur (implementee par M1 en prod)."""

    def products(self) -> list[Product]: ...

    def product(self, product_id: str) -> Product | None: ...

    def movements(self, product_id: str | None = None) -> list[Movement]: ...

    def forecasts(self, product_id: str | None = None) -> list[ForecastPoint]: ...


@dataclass
class InMemoryRepository:
    """Implementation en memoire (demo, tests, notebooks)."""

    _products: list[Product] = field(default_factory=list)
    _movements: list[Movement] = field(default_factory=list)
    _forecasts: list[ForecastPoint] = field(default_factory=list)

    # -- lecture ---------------------------------------------------------
    def products(self) -> list[Product]:
        return list(self._products)

    def product(self, product_id: str) -> Product | None:
        return next((p for p in self._products if p.id == product_id), None)

    def products_by_id(self) -> dict[str, Product]:
        return {p.id: p for p in self._products}

    def movements(self, product_id: str | None = None) -> list[Movement]:
        if product_id is None:
            return list(self._movements)
        return [m for m in self._movements if m.product_id == product_id]

    def forecasts(self, product_id: str | None = None) -> list[ForecastPoint]:
        if product_id is None:
            return list(self._forecasts)
        return [f for f in self._forecasts if f.product_id == product_id]

    # -- ecriture (utilise par les tests et le generateur) ---------------
    def add_product(self, product: Product) -> None:
        """Ajoute ou remplace un produit (upsert par identifiant)."""
        self._products = [p for p in self._products if p.id != product.id] + [product]

    def add_movement(self, movement: Movement) -> None:
        self._movements.append(movement)

    def add_forecast(self, forecast: ForecastPoint) -> None:
        self._forecasts.append(forecast)

    # -- chargement CSV ---------------------------------------------------
    @classmethod
    def from_directory(cls, directory: str | Path) -> "InMemoryRepository":
        path = Path(directory)
        products = [
            Product.model_validate(_coerce_product(row))
            for row in _read_rows(path / "products.csv")
        ]
        movements = [
            Movement.model_validate(_coerce_movement(row))
            for row in _read_rows(path / "movements.csv")
        ]
        forecasts = [
            ForecastPoint.model_validate(_coerce_forecast(row))
            for row in _read_rows(path / "forecasts.csv")
        ]
        return cls(_products=products, _movements=movements, _forecasts=forecasts)

    @classmethod
    def from_records(
        cls,
        products: list[dict],
        movements: list[dict] | None = None,
        forecasts: list[dict] | None = None,
    ) -> "InMemoryRepository":
        return cls(
            _products=[Product.model_validate(p) for p in products],
            _movements=[Movement.model_validate(m) for m in (movements or [])],
            _forecasts=[ForecastPoint.model_validate(f) for f in (forecasts or [])],
        )


# ---------------------------------------------------------------------------
# Helpers CSV
# ---------------------------------------------------------------------------
def _read_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"Fichier de donnees introuvable : {path}")
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return [
            {key: (value or "").strip() for key, value in row.items() if key is not None}
            for row in csv.DictReader(handle)
            if any((value or "").strip() for value in row.values())
        ]


def _optional(value: str | None) -> str | None:
    return value if value not in (None, "") else None


def _number(value: str | None, default: float = 0.0) -> float:
    return float(value) if value not in (None, "") else default


def _coerce_product(row: dict[str, str]) -> dict:
    optional_numeric = (
        "lead_time_std_days",
        "max_stock",
        "ordering_cost",
        "holding_rate",
        "service_level",
        "min_order_qty",
        "pack_size",
    )
    result: dict = dict(row)
    for key in optional_numeric:
        result[key] = _optional(row.get(key))
    result["unit_price"] = _number(row.get("unit_price"))
    result["current_stock"] = _number(row.get("current_stock"))
    result["on_order_qty"] = _number(row.get("on_order_qty"))
    result["lead_time_days"] = int(_number(row.get("lead_time_days")))
    result["supplier_id"] = _optional(row.get("supplier_id"))
    result["supplier_name"] = _optional(row.get("supplier_name"))
    result["active"] = (row.get("active") or "true").strip().lower() not in {
        "false",
        "0",
        "non",
        "no",
    }
    return result


def _coerce_movement(row: dict[str, str]) -> dict:
    return {
        **row,
        "quantity": _number(row.get("quantity")),
        "date": date.fromisoformat(row["date"]),
        "id": _optional(row.get("id")),
        "comment": _optional(row.get("comment")),
    }


def _coerce_forecast(row: dict[str, str]) -> dict:
    return {
        **row,
        "date": date.fromisoformat(row["date"]),
        "quantity": _number(row.get("quantity")),
        "lower": float(row["lower"]) if row.get("lower") else None,
        "upper": float(row["upper"]) if row.get("upper") else None,
        "model": _optional(row.get("model")),
    }
