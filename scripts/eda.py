"""Analyse exploratoire des séries temporelles (M3.1).

Produit les figures dans ``results/figures/`` et affiche :
    - les statistiques par produit ;
    - le test de stationnarité ADF ;
    - la décomposition tendance / saisonnalité / résidus.

    python scripts/eda.py --input data/sample/demand_demo.csv
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # exécution sans écran (CI, serveur)
import matplotlib.pyplot as plt
import pandas as pd
from statsmodels.graphics.tsaplots import plot_acf, plot_pacf
from statsmodels.tsa.seasonal import seasonal_decompose
from statsmodels.tsa.stattools import adfuller

from forecasting.data import prepare_series


def main() -> None:
    parser = argparse.ArgumentParser(description="EDA des séries de demande")
    parser.add_argument("--input", default="data/sample/demand_demo.csv")
    parser.add_argument("--period", type=int, default=7)
    parser.add_argument("--output", default="results/figures")
    args = parser.parse_args()

    frame = pd.read_csv(args.input, dtype={"product_id": str})
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"Dataset : {len(frame)} lignes, {frame['product_id'].nunique()} produits")
    summary = frame.groupby("product_id")["demand"].agg(
        ["count", "mean", "std", "min", "max"]
    )
    summary["zero_ratio"] = frame.groupby("product_id")["demand"].apply(
        lambda values: float((values == 0).mean())
    )
    print(summary.to_string())

    for product_id in sorted(frame["product_id"].unique(), key=str):
        series = prepare_series(frame, product_id=product_id)
        series.name = str(product_id)

        # Test de stationnarité (l'hypothèse nulle est « série non stationnaire »).
        adf = adfuller(series.dropna(), autolag="AIC", result_object=False)
        print(
            f"\n[{product_id}] ADF = {adf[0]:.3f}, p-value = {adf[1]:.4f} "
            f"=> {'stationnaire' if adf[1] < 0.05 else 'non stationnaire'}"
        )

        # Courbe de demande.
        figure, axis = plt.subplots(figsize=(12, 4))
        axis.plot(series.index, series.to_numpy(), linewidth=1)
        axis.set_title(f"Demande — {product_id}")
        axis.set_xlabel("Date")
        axis.set_ylabel("Demande")
        figure.tight_layout()
        figure.savefig(output_dir / f"{product_id}_demand.png", dpi=120)
        plt.close(figure)

        # Décomposition (uniquement si assez d'historique).
        if len(series.dropna()) >= 2 * args.period:
            decomposition = seasonal_decompose(
                series.interpolate().bfill().ffill(),
                model="additive",
                period=args.period,
            )
            figure = decomposition.plot()
            figure.set_size_inches(12, 8)
            figure.tight_layout()
            figure.savefig(output_dir / f"{product_id}_decomposition.png", dpi=120)
            plt.close(figure)

        # ACF / PACF.
        figure, axes = plt.subplots(1, 2, figsize=(12, 4))
        plot_acf(series.dropna(), ax=axes[0], lags=min(40, len(series) // 2 - 1))
        plot_pacf(series.dropna(), ax=axes[1], lags=min(40, len(series) // 2 - 1))
        figure.tight_layout()
        figure.savefig(output_dir / f"{product_id}_acf_pacf.png", dpi=120)
        plt.close(figure)

    print(f"\nFigures écrites dans {output_dir}")


if __name__ == "__main__":
    main()
