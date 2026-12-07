"""Démonstration de bout en bout du module M3 sur des données synthétiques.

    python scripts/demo.py
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from forecasting.predict import ForecastService
from forecasting.train import TrainConfig, train_all


def make_demo_data(periods: int = 400, seed: int = 42) -> pd.DataFrame:
    """Génère 400 jours de demande : tendance + saisonnalité + bruit."""
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2024-01-01", periods=periods, freq="D")
    weekly = 5.0 * np.sin(2 * np.pi * dates.day_of_week / 7)
    trend = np.linspace(0, 10, periods)
    demand = np.clip(20 + weekly + trend + rng.normal(0, 2, periods), 0, None)
    return pd.DataFrame({"product_id": "P001", "date": dates, "demand": demand})


def main() -> None:
    data = make_demo_data()
    print(f"Dataset : {len(data)} jours pour {data['product_id'].nunique()} produit(s)")

    config = TrainConfig(validation_size=30, test_size=30)
    report = train_all(data, config)

    print("\n=== Synthèse par produit (results/metrics.csv) ===")
    print(report.summary.to_string(index=False))

    print("\n=== Comparaison des modèles (results/model_comparison.csv) ===")
    print(report.comparison.to_string(index=False))

    service = ForecastService(config.artifacts_dir)
    forecast = service.generate("P001", horizon=7)
    print("\n=== Prévision à 7 jours (format table `prévisions`) ===")
    print(forecast.to_string(index=False))


if __name__ == "__main__":
    main()
