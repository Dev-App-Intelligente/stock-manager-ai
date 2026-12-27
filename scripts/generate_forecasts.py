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

from forecasting.mlflow_tracking import (
    DEFAULT_MODEL_ALIAS,
    load_registered_model,
)
from forecasting.predict import ForecastService

DEFAULT_ARTIFACTS = Path("artifacts/forecasting")
DEFAULT_METRICS = Path("results/metrics.csv")
DEFAULT_OUTPUT = Path("results/previsions_m4.csv")
DEFAULT_HORIZON = 30
DEFAULT_ALPHA = 0.05
FORECAST_COLUMNS = [
    "id_produit",
    "date_prevue",
    "quantite_prevue",
    "borne_inf",
    "borne_sup",
    "modele",
    "date_calcul",
]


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
    parser.add_argument(
        "--from-registry",
        action="store_true",
        help=(
            "Charge chaque modèle depuis le MLflow Model Registry (alias) "
            "au lieu de artifacts/forecasting."
        ),
    )
    parser.add_argument(
        "--alias",
        default=DEFAULT_MODEL_ALIAS,
        help="Alias MLflow utilisé avec --from-registry (défaut : champion).",
    )
    parser.add_argument(
        "--tracking-uri",
        default=None,
        help="URI MLflow pour --from-registry (défaut : $MLFLOW_TRACKING_URI).",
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


def generate_batch_from_registry(
    product_ids: Sequence[str],
    *,
    alias: str = DEFAULT_MODEL_ALIAS,
    tracking_uri: str | None = None,
    horizon: int = DEFAULT_HORIZON,
    alpha: float = DEFAULT_ALPHA,
) -> tuple[pd.DataFrame, list[dict]]:
    """Prévoit en chargeant les modèles champions depuis le Model Registry."""
    frames: list[pd.DataFrame] = []
    errors: list[dict] = []
    for product_id in product_ids:
        try:
            model = load_registered_model(
                product_id, alias=alias, tracking_uri=tracking_uri
            )
            forecast = model.predict(
                pd.DataFrame({"horizon": [horizon]}),
                params={"horizon": horizon, "alpha": alpha},
            )
            forecast = forecast[FORECAST_COLUMNS].copy()
            forecast["date_prevue"] = pd.to_datetime(
                forecast["date_prevue"]
            ).dt.strftime("%Y-%m-%d")
            forecast["date_calcul"] = pd.to_datetime(
                forecast["date_calcul"]
            ).dt.strftime("%Y-%m-%d %H:%M:%S.%f")
            frames.append(forecast)
        except Exception as exc:  # noqa: BLE001 - un produit en erreur n'arrête pas le lot
            errors.append({"product_id": str(product_id), "error": str(exc)})
    data = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    return data, errors


def main(argv: Sequence[str] | None = None) -> int:
    """Génère le fichier de prévisions et retourne un code de sortie."""
    args = parse_args(argv)

    product_ids = resolve_product_ids(args.metrics, args.product_ids)
    if args.from_registry:
        forecasts, errors = generate_batch_from_registry(
            product_ids,
            alias=args.alias,
            tracking_uri=args.tracking_uri,
            horizon=args.horizon,
            alpha=args.alpha,
        )
    else:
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
