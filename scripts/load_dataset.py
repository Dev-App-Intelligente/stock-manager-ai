"""Prépare un dataset au contrat M3.

Deux modes :

    # 1. Générer un jeu de démonstration multi-produits (promos, fériés, ruptures)
    python scripts/load_dataset.py --demo

    # 2. Normaliser un CSV existant vers le contrat M3
    python scripts/load_dataset.py --input mon_fichier.csv

Le fichier normalisé est écrit dans ``data/processed/demand.csv``.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

SAMPLE_PATH = Path("data/sample/demand_demo.csv")
PROCESSED_PATH = Path("data/processed/demand.csv")

COLUMN_ALIASES = {
    "product_id": {"product_id", "id_produit", "produit", "sku", "item", "item_id"},
    "date": {"date", "ds", "jour", "datetime"},
    "demand": {"demand", "quantite", "quantité", "quantity", "qty", "sales", "ventes"},
    "promo": {"promo", "promotion", "is_promo"},
    "is_holiday": {"is_holiday", "holiday", "ferie", "férié", "jour_ferie"},
    "stockout_flag": {"stockout_flag", "stockout", "rupture"},
}


def _rename_columns(frame: pd.DataFrame) -> pd.DataFrame:
    """Aligne les noms de colonnes sur le contrat M3."""
    mapping: dict[str, str] = {}
    for column in frame.columns:
        normalized = str(column).strip().lower()
        for target, aliases in COLUMN_ALIASES.items():
            if normalized in aliases:
                mapping[column] = target
                break
    return frame.rename(columns=mapping)


def normalize(frame: pd.DataFrame) -> pd.DataFrame:
    """Vérifie et normalise un DataFrame au contrat M3."""
    normalized = _rename_columns(frame)
    missing = [column for column in ("product_id", "date", "demand") if column not in normalized]
    if missing:
        raise ValueError(f"Colonnes obligatoires manquantes : {missing}")

    normalized["date"] = pd.to_datetime(normalized["date"])
    normalized["product_id"] = normalized["product_id"].astype(str)
    normalized["demand"] = pd.to_numeric(normalized["demand"], errors="coerce").fillna(0.0)
    normalized = normalized.dropna(subset=["date"])

    for optional in ("promo", "is_holiday", "stockout_flag"):
        if optional in normalized.columns:
            normalized[optional] = (
                pd.to_numeric(normalized[optional], errors="coerce").fillna(0).astype(int)
            )

    return normalized.sort_values(["product_id", "date"]).reset_index(drop=True)


def generate_demo(periods: int = 730, seed: int = 42) -> pd.DataFrame:
    """Génère un catalogue synthétique réaliste pour valider le module."""
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2023-01-01", periods=periods, freq="D")

    holidays = (
        ((dates.month == 1) & (dates.day == 1))
        | ((dates.month == 5) & (dates.day == 1))
        | ((dates.month == 12) & (dates.day == 25))
    )
    promo = rng.random(periods) < 0.08

    frames: list[pd.DataFrame] = []

    # P001 : demande régulière, saisonnalité hebdomadaire et légère tendance.
    weekly = 6.0 * np.sin(2 * np.pi * dates.day_of_week / 7)
    trend = np.linspace(0, 8, periods)
    demand_p1 = np.asarray(
        np.clip(30 + weekly + trend + rng.normal(0, 2.5, periods), 0, None),
        dtype=float,
    )
    demand_p1[promo] *= 1.35
    frames.append(
        pd.DataFrame(
            {
                "product_id": "P001",
                "date": dates,
                "demand": demand_p1,
                "promo": promo.astype(int),
                "is_holiday": holidays.astype(int),
                "stockout_flag": 0,
            }
        )
    )

    # P002 : demande croissante, forte sensibilité aux promotions, ruptures.
    demand_p2 = np.asarray(
        np.clip(12 + 0.02 * np.arange(periods) + rng.normal(0, 2.0, periods), 0, None),
        dtype=float,
    )
    demand_p2[promo] *= 1.8
    stockout_p2 = rng.random(periods) < 0.03
    demand_p2[stockout_p2] = 0.0
    frames.append(
        pd.DataFrame(
            {
                "product_id": "P002",
                "date": dates,
                "demand": demand_p2,
                "promo": promo.astype(int),
                "is_holiday": holidays.astype(int),
                "stockout_flag": stockout_p2.astype(int),
            }
        )
    )

    # P003 : demande intermittente (faible rotation).
    intermittent = rng.random(periods) < 0.22
    demand_p3 = np.where(intermittent, rng.integers(1, 6, periods), 0).astype(float)
    frames.append(
        pd.DataFrame(
            {
                "product_id": "P003",
                "date": dates,
                "demand": demand_p3,
                "promo": np.zeros(periods, dtype=int),
                "is_holiday": holidays.astype(int),
                "stockout_flag": np.zeros(periods, dtype=int),
            }
        )
    )

    return pd.concat(frames, ignore_index=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Préparation du dataset M3")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true", help="Générer un jeu de démonstration")
    source.add_argument("--input", help="CSV à normaliser")
    parser.add_argument("--output", default=str(PROCESSED_PATH))
    parser.add_argument("--sample", default=str(SAMPLE_PATH))
    args = parser.parse_args()

    if args.demo:
        frame = generate_demo()
        sample_path = Path(args.sample)
        sample_path.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(sample_path, index=False)
        print(f"Jeu de démonstration écrit : {sample_path} ({len(frame)} lignes)")
        output_path = sample_path
    else:
        frame = normalize(pd.read_csv(args.input, dtype={"product_id": str}))
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(output_path, index=False)
        print(f"Dataset normalisé écrit : {output_path} ({len(frame)} lignes)")

    print(frame.groupby("product_id")["demand"].agg(["count", "mean", "min", "max"]))


if __name__ == "__main__":
    main()
