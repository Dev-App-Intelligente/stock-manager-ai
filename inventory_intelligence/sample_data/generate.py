"""Generateur du jeu de donnees de demonstration du module M4.

Le jeu de donnees est **relatif** : il est genere autour de la date du jour
(ou de ``--as-of``), afin que la projection, les alertes et les dates de
commande restent coherentes. Regenerer avant une demonstration ::

    python -m inventory_intelligence.sample_data.generate

Les fichiers produits sont :
``products.csv``, ``movements.csv`` et ``forecasts.csv`` dans ce repertoire.
Chaque scenario produit est calibre pour illustrer un statut different
(rupture, risque, sous seuil, surstock, OK).
"""

from __future__ import annotations

import argparse
import csv
import random
from datetime import date, timedelta
from pathlib import Path

HEADERS = {
    "products": [
        "id",
        "reference",
        "designation",
        "category",
        "supplier_id",
        "supplier_name",
        "unit_price",
        "lead_time_days",
        "lead_time_std_days",
        "current_stock",
        "on_order_qty",
        "max_stock",
        "ordering_cost",
        "holding_rate",
        "service_level",
        "min_order_qty",
        "pack_size",
        "active",
    ],
    "movements": ["id", "product_id", "type", "quantity", "date", "comment"],
    "forecasts": ["product_id", "date", "quantity", "lower", "upper", "model"],
}

SUPPLIERS = {
    "S1": "Cimenterie Atlas",
    "S2": "Outillage Maroc",
    "S3": "Quincaillerie Duval",
}

SCENARIOS = [
    {
        "id": "P-001",
        "reference": "CIM-50",
        "designation": "Ciment 50 kg",
        "category": "Materiaux",
        "supplier_id": "S1",
        "unit_price": 75.0,
        "lead_time_days": 7,
        "current_stock": 400,
        "pattern": "stable",
        "mean": 20.0,
        "pack_size": 10,
        "min_order_qty": 50,
        "max_stock": 900,
        "expected": "OK (stock confortable)",
    },
    {
        "id": "P-002",
        "reference": "PER-18V",
        "designation": "Perceuse sans fil 18V",
        "category": "Outillage",
        "supplier_id": "S2",
        "unit_price": 450.0,
        "lead_time_days": 10,
        "current_stock": 0,
        "pattern": "stable",
        "mean": 6.0,
        "pack_size": 1,
        "min_order_qty": 5,
        "expected": "RUPTURE",
    },
    {
        "id": "P-003",
        "reference": "PEI-5L",
        "designation": "Peinture blanche 5 L",
        "category": "Peinture",
        "supplier_id": "S1",
        "unit_price": 85.0,
        "lead_time_days": 7,
        "current_stock": 45,
        "on_order_qty": 20,
        "pattern": "weekly",
        "mean": 10.0,
        "pack_size": 6,
        "min_order_qty": 12,
        "expected": "RISQUE_RUPTURE",
    },
    {
        "id": "P-004",
        "reference": "VIS-4X40",
        "designation": "Vis 4x40 (boite de 200)",
        "category": "Quincaillerie",
        "supplier_id": "S3",
        "unit_price": 35.0,
        "lead_time_days": 15,
        "current_stock": 900,
        "pattern": "stable",
        "mean": 2.0,
        "pack_size": 20,
        "min_order_qty": 20,
        "expected": "SURSTOCK (faible rotation)",
    },
    {
        "id": "P-005",
        "reference": "MAR-500",
        "designation": "Marteau 500 g",
        "category": "Outillage",
        "supplier_id": "S2",
        "unit_price": 120.0,
        "lead_time_days": 10,
        "current_stock": 12,
        "pattern": "intermittent",
        "mean": 0.8,
        "pack_size": 1,
        "min_order_qty": 4,
        "expected": "SOUS_SEUIL (demande intermittente)",
    },
    {
        "id": "P-006",
        "reference": "SCI-JS",
        "designation": "Scie sauteuse (nouveau produit)",
        "category": "Outillage",
        "supplier_id": "S2",
        "unit_price": 620.0,
        "lead_time_days": 14,
        "current_stock": 10,
        "pattern": "none",
        "mean": 0.0,
        "forecast_mean": 4.0,
        "pack_size": 1,
        "min_order_qty": 2,
        "expected": "RISQUE_RUPTURE (pas d'historique, fallback previsions)",
    },
    {
        "id": "P-007",
        "reference": "TOU-PLAT",
        "designation": "Tournevis plat 100 mm",
        "category": "Outillage",
        "supplier_id": "S1",
        "unit_price": 40.0,
        "lead_time_days": 5,
        "current_stock": 105,
        "pattern": "stable",
        "mean": 15.0,
        "pack_size": 5,
        "min_order_qty": 10,
        "expected": "SOUS_SEUIL (bande d'information)",
    },
    {
        "id": "P-008",
        "reference": "RAB-OLD",
        "designation": "Rabot ancien modele",
        "category": "Outillage",
        "supplier_id": "S3",
        "unit_price": 380.0,
        "lead_time_days": 20,
        "current_stock": 40,
        "pattern": "none",
        "mean": 0.0,
        "pack_size": 1,
        "min_order_qty": 1,
        "expected": "SURSTOCK (produit dormant)",
    },
]


def _daily_quantity(pattern: str, mean: float, day: date, rng: random.Random) -> int:
    if pattern == "none":
        return 0
    if pattern == "intermittent":
        return rng.randint(1, 5) if rng.random() < 0.28 else 0
    factor = 1.0
    if pattern == "weekly":
        factor = {0: 1.1, 1: 1.2, 2: 1.1, 3: 1.15, 4: 1.2, 5: 0.7, 6: 0.35}[day.weekday()]
    value = mean * factor + rng.gauss(0, mean * 0.22)
    return max(0, round(value))


def _forecast_quantity(scenario: dict, day: date, rng: random.Random) -> float:
    mean = scenario.get("forecast_mean", scenario["mean"])
    if mean <= 0:
        return 0.0
    pattern = scenario["pattern"]
    factor = 1.0
    if pattern == "weekly":
        factor = {0: 1.1, 1: 1.2, 2: 1.1, 3: 1.15, 4: 1.2, 5: 0.7, 6: 0.35}[day.weekday()]
    return max(0.0, mean * factor + rng.gauss(0, max(0.05, mean * 0.08)))


def _product_row(scenario: dict) -> dict[str, str]:
    return {
        "id": scenario["id"],
        "reference": scenario["reference"],
        "designation": scenario["designation"],
        "category": scenario["category"],
        "supplier_id": scenario["supplier_id"],
        "supplier_name": SUPPLIERS[scenario["supplier_id"]],
        "unit_price": f"{scenario['unit_price']:.2f}",
        "lead_time_days": str(scenario["lead_time_days"]),
        "lead_time_std_days": "0",
        "current_stock": str(scenario["current_stock"]),
        "on_order_qty": str(scenario.get("on_order_qty", 0)),
        "max_stock": str(scenario.get("max_stock", "")),
        "ordering_cost": "60",
        "holding_rate": "0.20",
        "service_level": "0.95",
        "min_order_qty": str(scenario.get("min_order_qty", 1)),
        "pack_size": str(scenario.get("pack_size", 1)),
        "active": "true",
    }


def generate(
    out_dir: Path,
    as_of: date,
    history_days: int = 120,
    horizon_days: int = 30,
    seed: int = 7,
) -> None:
    rng = random.Random(seed)
    out_dir.mkdir(parents=True, exist_ok=True)

    movement_rows: list[dict[str, str]] = []
    forecast_rows: list[dict[str, str]] = []
    counter = 0

    for scenario in SCENARIOS:
        has_history = scenario["pattern"] != "none"
        if has_history:
            for offset in range(history_days, 0, -1):
                day = as_of - timedelta(days=offset)
                quantity = _daily_quantity(scenario["pattern"], scenario["mean"], day, rng)
                if quantity > 0:
                    counter += 1
                    movement_rows.append(
                        {
                            "id": f"M{counter:05d}",
                            "product_id": scenario["id"],
                            "type": "SORTIE",
                            "quantity": str(quantity),
                            "date": day.isoformat(),
                            "comment": "Vente comptoir",
                        }
                    )
            # Receptions periodiques et mouvements divers (non comptes en demande).
            for offset in range(history_days, 0, -30):
                day = as_of - timedelta(days=offset)
                counter += 1
                movement_rows.append(
                    {
                        "id": f"M{counter:05d}",
                        "product_id": scenario["id"],
                        "type": "ENTREE",
                        "quantity": str(max(10, round(scenario["mean"] * 25))),
                        "date": day.isoformat(),
                        "comment": "Reception fournisseur",
                    }
                )
            if scenario["id"] == "P-003":
                counter += 1
                movement_rows.append(
                    {
                        "id": f"M{counter:05d}",
                        "product_id": scenario["id"],
                        "type": "RETOUR",
                        "quantity": "3",
                        "date": (as_of - timedelta(days=12)).isoformat(),
                        "comment": "Retour client",
                    }
                )
        elif scenario["id"] == "P-008":
            counter += 1
            movement_rows.append(
                {
                    "id": f"M{counter:05d}",
                    "product_id": scenario["id"],
                    "type": "ENTREE",
                    "quantity": "40",
                    "date": (as_of - timedelta(days=200)).isoformat(),
                    "comment": "Stock initial ancien modele",
                }
            )

        for offset in range(1, horizon_days + 1):
            day = as_of + timedelta(days=offset)
            quantity = _forecast_quantity(scenario, day, rng)
            sigma = max(0.5, quantity * 0.20)
            forecast_rows.append(
                {
                    "product_id": scenario["id"],
                    "date": day.isoformat(),
                    "quantity": f"{quantity:.2f}",
                    "lower": f"{max(0.0, quantity - 1.96 * sigma):.2f}",
                    "upper": f"{quantity + 1.96 * sigma:.2f}",
                    "model": "SARIMA",
                }
            )

    with (out_dir / "products.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=HEADERS["products"])
        writer.writeheader()
        writer.writerows(_product_row(s) for s in SCENARIOS)

    with (out_dir / "movements.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=HEADERS["movements"])
        writer.writeheader()
        writer.writerows(movement_rows)

    with (out_dir / "forecasts.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=HEADERS["forecasts"])
        writer.writeheader()
        writer.writerows(forecast_rows)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Genere le jeu de donnees M4.")
    parser.add_argument("--out-dir", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    parser.add_argument("--history-days", type=int, default=120)
    parser.add_argument("--horizon-days", type=int, default=30)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args(argv)

    generate(
        out_dir=args.out_dir,
        as_of=args.as_of,
        history_days=args.history_days,
        horizon_days=args.horizon_days,
        seed=args.seed,
    )
    print(f"Jeu de donnees genere dans {args.out_dir} (as_of={args.as_of}).")
    print("Scenarios attendus :")
    for scenario in SCENARIOS:
        print(f"  - {scenario['reference']:<10} {scenario['expected']}")


if __name__ == "__main__":
    main()
