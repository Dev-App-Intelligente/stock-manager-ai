"""Génère les prévisions M3 au format de la table ``prévisions`` pour M4.

Le script utilise les modèles sauvegardés dans ``artifacts/forecasting`` et
produit un CSV contenant une ligne par produit, par date future :

    id_produit, date_prevue, quantite_prevue, borne_inf, borne_sup,
    modele, date_calcul

Exemples :
    python scripts/generate_forecasts.py
    python scripts/generate_forecasts.py --horizon 30
    python scripts/generate_forecasts.py --product-id 85099B --output /tmp/prevision.csv

Par défaut, la liste des produits est lue dans ``results/metrics.csv`` afin
d'exclure les produits de démonstration ``P001``–``P003`` et de ne générer
que les produits du dataset réel.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

import pandas as pd

from forecasting.predict import ForecastService

DEFAULT_ARTIFACTS = Path("artifacts/forecasting")
DEFAULT_METRICS = Path("results/metrics.csv")
DEFAULT_OUTPUT = Path("results/previsions_m4.csv")
DEFAULT_HORIZON = 30
DEFAULT_ALPHA = 0.05


def _positive_int(value: str) -> int:
    """Valide un entier strictement positif pour l'horizon."""
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("L'horizon doit être un entier") from exc
    if parsed < 1:
        raise argparse.ArgumentTypeError("L'horizon doit être supérieur à 0")
    return parsed


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse les arguments de la ligne de commande."""
    parser = argparse.ArgumentParser(
        description="Générer les prévisions M3 au format table prévisions"
    )
    parser.add_argument(
        "--artifacts",
        type=Path,
        default=DEFAULT_ARTIFACTS,
        help="Dossier contenant les modèles sauvegardés",
    )
    parser.add_argument(
        "--metrics",
        type=Path,
        default=DEFAULT_METRICS,
        help="CSV des produits à prévoir (par défaut results/metrics.csv)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Fichier CSV de sortie",
    )
    parser.add_argument(
        "--horizon",
        type=_positive_int,
        default=DEFAULT_HORIZON,
        help="Nombre de jours à prévoir (défaut : 30)",
    )
    parser.add_argument(
        "--alpha",
        type=float,
        default=DEFAULT_ALPHA,
        help="Risque de l'intervalle de confiance (défaut : 0.05 = 95%%)",
    )
    parser.add_argument(
        "--product-id",
        action="append",
        dest="product_ids",
        help=(
            "Produit à prévoir (répétable). Si omis, utilise les produits "
            "valides de --metrics."
        ),
    )
    return parser.parse_args(argv)


def resolve_product_ids(
    metrics_path: Path,
    requested_product_ids: Sequence[str] | None = None,
) -> list[str]:
    """Retourne la liste triée des produits à prévoir."""
    if requested_product_ids:
        return sorted({str(product_id) for product_id in requested_product_ids})

    if not metrics_path.exists():
        raise FileNotFoundError(
            f"Fichier de métriques introuvable : {metrics_path}. "
            "Utiliser --product-id pour préciser des produits."
        )

    metrics = pd.read_csv(metrics_path, dtype={"product_id": str})
    if "product_id" not in metrics.columns:
        raise ValueError(
            f"Colonne 'product_id' absente de {metrics_path}"
        )
    if "status" in metrics.columns:
        metrics = metrics[metrics["status"].eq("ok")]

    product_ids = sorted(metrics["product_id"].dropna().astype(str).unique())
    if not product_ids:
        raise ValueError(f"Aucun produit à prévoir dans {metrics_path}")
    return product_ids


def main(argv: Sequence[str] | None = None) -> int:
    """Génère le fichier de prévisions et retourne un code de sortie."""
    args = parse_args(argv)

    product_ids = resolve_product_ids(args.metrics, args.product_ids)
    service = ForecastService(args.artifacts)
    forecasts, errors = service.generate_batch(
        product_ids=product_ids,
        horizon=args.horizon,
        alpha=args.alpha,
    )

    if forecasts.empty:
        print("Aucune prévision générée.")
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        forecasts.to_csv(args.output, index=False)
        print(
            f"Prévisions générées : {len(forecasts)} lignes "
            f"pour {forecasts['id_produit'].nunique()} produit(s)"
        )
        print(f"Fichier écrit : {args.output}")

    if errors:
        print(f"Attention : {len(errors)} produit(s) en erreur")
        for error in errors[:10]:
            print(f"  - {error['product_id']}: {error['error']}")
        if len(errors) > 10:
            print(f"  ... et {len(errors) - 10} autre(s)")
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
