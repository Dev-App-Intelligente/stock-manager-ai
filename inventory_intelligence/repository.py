"""Acces aux donnees pour le module M4.

Le moteur ne connait que le protocole ``DataRepository``. En production,
``PostgresRepository`` (``storage.py``) lit PostgreSQL. ``InMemoryRepository``
alimente par des CSV (adaptateur ``dataset_loader.py`` ou fixtures de test)
sert aux tests et au diagnostic hors base.

Contrats attendus (colonnes des CSV au format M4) :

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
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Protocol

from inventory_intelligence.schemas import (
    Alert,
    ForecastPoint,
    Movement,
    Product,
    Recommendation,
)


class DataRepository(Protocol):
    """Interface minimale consommee par le moteur (implementee par M1 en prod)."""

    def products(self) -> list[Product]: ...

    def product(self, product_id: str) -> Product | None: ...

    def movements(self, product_id: str | None = None) -> list[Movement]: ...

    def forecasts(self, product_id: str | None = None) -> list[ForecastPoint]: ...


class StateStore(Protocol):
    """Persistance optionnelle des alertes, recommandations et parametres M4."""

    def load_alerts(self) -> list[Alert]: ...

    def save_alerts(self, alerts: list[Alert]) -> None: ...

    def load_recommendations(self) -> list[Recommendation]: ...

    def save_recommendations(self, recommendations: list[Recommendation]) -> None: ...

    def load_settings(self) -> dict[str, Any] | None: ...

    def save_settings(self, settings: dict[str, Any], user_id: int | None = None) -> None: ...


@dataclass
class InMemoryRepository:
    """Implementation en memoire indexee par produit.

    Les index (produit -> mouvements / previsions) rendent l'acces O(1) par
    produit : indispensable sur le dataset reel (1,1 M de mouvements pour
    ~4 900 produits) ou un filtrage lineaire a chaque produit serait O(N x M).
    """

    _products: list[Product] = field(default_factory=list)
    _movements: list[Movement] = field(default_factory=list)
    _forecasts: list[ForecastPoint] = field(default_factory=list)
    _products_by_id: dict[str, Product] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )
    _movements_by_product: dict[str, list[Movement]] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )
    _forecasts_by_product: dict[str, list[ForecastPoint]] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        self._products_by_id = {product.id: product for product in self._products}
        movements_index: dict[str, list[Movement]] = defaultdict(list)
        for movement in self._movements:
            movements_index[movement.product_id].append(movement)
        self._movements_by_product = dict(movements_index)
        forecasts_index: dict[str, list[ForecastPoint]] = defaultdict(list)
        for forecast in self._forecasts:
            forecasts_index[forecast.product_id].append(forecast)
        self._forecasts_by_product = dict(forecasts_index)

    # -- lecture ---------------------------------------------------------
    def products(self) -> list[Product]:
        return list(self._products)

    def product(self, product_id: str) -> Product | None:
        return self._products_by_id.get(product_id)

    def products_by_id(self) -> dict[str, Product]:
        return dict(self._products_by_id)

    def movements(self, product_id: str | None = None) -> list[Movement]:
        if product_id is None:
            return list(self._movements)
        return list(self._movements_by_product.get(product_id, ()))

    def forecasts(self, product_id: str | None = None) -> list[ForecastPoint]:
        if product_id is None:
            return list(self._forecasts)
        return list(self._forecasts_by_product.get(product_id, ()))

    # -- ecriture (utilise par les tests, le generateur et l'adaptateur) --
    def add_product(self, product: Product) -> None:
        """Ajoute ou remplace un produit (upsert par identifiant)."""
        existing = self._products_by_id.get(product.id)
        if existing is not None:
            self._products[self._products.index(existing)] = product
        else:
            self._products.append(product)
        self._products_by_id[product.id] = product

    def add_movement(self, movement: Movement) -> None:
        self._movements.append(movement)
        self._movements_by_product.setdefault(movement.product_id, []).append(movement)

    def add_forecast(self, forecast: ForecastPoint) -> None:
        self._forecasts.append(forecast)
        self._forecasts_by_product.setdefault(forecast.product_id, []).append(forecast)

    # -- chargement CSV ---------------------------------------------------
    @classmethod
    def from_directory(cls, directory: str | Path) -> InMemoryRepository:
        path = Path(directory)
        products = [
            Product.model_validate(_coerce_product(row))
            for row in iter_csv_rows(path / "products.csv")
        ]
        movements = [
            Movement.model_validate(_coerce_movement(row))
            for row in iter_csv_rows(path / "movements.csv")
        ]
        forecasts = [
            ForecastPoint.model_validate(_coerce_forecast(row))
            for row in iter_csv_rows(path / "forecasts.csv")
        ]
        return cls(_products=products, _movements=movements, _forecasts=forecasts)

    @classmethod
    def from_records(
        cls,
        products: list[dict],
        movements: list[dict] | None = None,
        forecasts: list[dict] | None = None,
    ) -> InMemoryRepository:
        return cls(
            _products=[Product.model_validate(p) for p in products],
            _movements=[Movement.model_validate(m) for m in (movements or [])],
            _forecasts=[ForecastPoint.model_validate(f) for f in (forecasts or [])],
        )


# ---------------------------------------------------------------------------
# Helpers CSV / dates
# ---------------------------------------------------------------------------
def parse_date_value(value: str) -> date:
    """Accepte ``AAAA-MM-JJ`` et ``AAAA-MM-JJ HH:MM:SS`` (format M2)."""
    text = value.strip()
    if "T" in text or " " in text:
        return datetime.fromisoformat(text).date()
    return date.fromisoformat(text)


def iter_csv_rows(path: Path) -> Iterator[dict[str, str]]:
    """Lit un CSV ligne par ligne (memoire constante sur les gros fichiers)."""
    if not path.exists():
        raise FileNotFoundError(f"Fichier de donnees introuvable : {path}")
    with path.open(newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            cleaned = {
                key: (value or "").strip() for key, value in row.items() if key is not None
            }
            if any(cleaned.values()):
                yield cleaned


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
        "date": parse_date_value(row["date"]),
        "id": _optional(row.get("id")),
        "comment": _optional(row.get("comment")),
    }


def _coerce_forecast(row: dict[str, str]) -> dict:
    return {
        **row,
        "date": parse_date_value(row["date"]),
        "quantity": _number(row.get("quantity")),
        "lower": float(row["lower"]) if row.get("lower") else None,
        "upper": float(row["upper"]) if row.get("upper") else None,
        "model": _optional(row.get("model")),
    }
