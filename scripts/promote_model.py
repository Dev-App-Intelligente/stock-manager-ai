"""Promeut une version de modèle M3 dans le MLflow Model Registry.

Exemples ::

    # Dernière version entraînée -> alias champion
    python scripts/promote_model.py --product-id 10002

    # Version explicite
    python scripts/promote_model.py --product-id 10002 --version 2 --alias champion
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence

from forecasting.mlflow_tracking import (
    DEFAULT_MODEL_ALIAS,
    DEFAULT_MODEL_PREFIX,
    promote_model_version,
)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product-id", required=True, help="Référence produit")
    parser.add_argument(
        "--version",
        default=None,
        help="Version du modèle (défaut : la plus récente)",
    )
    parser.add_argument(
        "--alias",
        default=DEFAULT_MODEL_ALIAS,
        help="Alias à attribuer (défaut : champion)",
    )
    parser.add_argument(
        "--prefix",
        default=DEFAULT_MODEL_PREFIX,
        help="Préfixe du modèle enregistré",
    )
    parser.add_argument(
        "--tracking-uri",
        default=None,
        help="URI MLflow (défaut : $MLFLOW_TRACKING_URI)",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    result = promote_model_version(
        args.product_id,
        version=args.version,
        alias=args.alias,
        prefix=args.prefix,
        tracking_uri=args.tracking_uri,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
