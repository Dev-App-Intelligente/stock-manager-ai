"""Lecture des résultats M3 pour les routes FastAPI de prévision.

Les fichiers de référence sont produits par le module M3 :

* ``results/metrics.csv`` : métriques du modèle retenu par produit ;
* ``results/previsions_m4.csv`` : prévisions journalières (contrat table
  ``prévisions`` : ``id_produit, date_prevue, quantite_prevue, borne_inf,
  borne_sup, modele, date_calcul``).

Le répertoire peut être surchargé avec la variable ``FORECAST_RESULTS_DIR``.
"""
from __future__ import annotations

import csv
import math
import os
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
METRICS_FILE = "metrics.csv"
FORECASTS_FILE = "previsions_m4.csv"


class ForecastDataError(RuntimeError):
    """Résultats M3 absents ou illisibles."""


class ForecastNotFoundError(LookupError):
    """Aucune prévision / métrique pour le produit demandé."""


def results_dir() -> Path:
    return Path(os.getenv("FORECAST_RESULTS_DIR", str(ROOT / "results")))


def _float(value: str | None, default: float = 0.0) -> float:
    if value is None or value.strip() == "":
        return default
    try:
        number = float(value)
    except ValueError:
        return default
    return number if math.isfinite(number) else default


def _optional_float(value: str | None) -> float | None:
    if value is None or value.strip() == "":
        return None
    try:
        number = float(value)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _parse_date(value: str) -> date:
    return date.fromisoformat(value.strip()[:10])


def _parse_datetime(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc).replace(tzinfo=None)
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return datetime.fromtimestamp(results_dir().stat().st_mtime) if results_dir().exists() else datetime.now()
    return parsed.replace(tzinfo=None) if parsed.tzinfo else parsed


def _metrics_path() -> Path:
    path = results_dir() / METRICS_FILE
    if not path.exists():
        raise ForecastDataError(
            f"Fichier de métriques M3 introuvable : {path}. "
            "Générez les résultats avec le pipeline M3."
        )
    return path


def _forecasts_path() -> Path:
    path = results_dir() / FORECASTS_FILE
    if not path.exists():
        raise ForecastDataError(
            f"Fichier de prévisions M3 introuvable : {path}. "
            "Exécutez scripts/generate_forecasts.py."
        )
    return path


def list_metrics(product_id: str | None = None) -> list[dict]:
    path = _metrics_path()
    trained_at = datetime.fromtimestamp(path.stat().st_mtime)
    metrics: list[dict] = []
    with path.open(newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            identifiant = (row.get("product_id") or "").strip()
            if not identifiant:
                continue
            if product_id is not None and identifiant != str(product_id):
                continue
            metrics.append(
                {
                    "id_produit": identifiant,
                    "modele": row.get("model") or "inconnu",
                    "mae": _float(row.get("test_mae")),
                    "rmse": _float(row.get("test_rmse")),
                    "mape": _optional_float(row.get("test_mape")),
                    "wape": _float(row.get("test_wape")),
                    "n_train": int(_float(row.get("n_train"))),
                    "n_test": int(_float(row.get("n_test"))),
                    "trained_at": trained_at,
                }
            )
    metrics.sort(key=lambda item: item["id_produit"])
    return metrics


def _load_forecasts(product_ids: set[str] | None = None) -> dict[str, dict]:
    path = _forecasts_path()
    grouped: dict[str, list[dict]] = defaultdict(list)
    meta: dict[str, dict] = {}
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            identifiant = (row.get("id_produit") or row.get("product_id") or "").strip()
            if not identifiant:
                continue
            if product_ids is not None and identifiant not in product_ids:
                continue
            quantite = _float(row.get("quantite_prevue", row.get("quantity")))
            grouped[identifiant].append(
                {
                    "date_prevue": _parse_date(row.get("date_prevue") or row.get("date") or ""),
                    "quantite_prevue": max(0.0, quantite),
                    "borne_inf": _optional_float(row.get("borne_inf", row.get("lower"))),
                    "borne_sup": _optional_float(row.get("borne_sup", row.get("upper"))),
                }
            )
            if identifiant not in meta:
                meta[identifiant] = {
                    "modele": row.get("modele") or row.get("model") or "inconnu",
                    "date_calcul": _parse_datetime(row.get("date_calcul")),
                }
    for identifiant, points in grouped.items():
        points.sort(key=lambda point: point["date_prevue"])
        meta[identifiant]["points"] = points
    return meta


def get_product_forecast(product_id: str, horizon: int = 30) -> dict:
    forecasts = _load_forecasts({str(product_id)})
    if product_id not in forecasts:
        raise ForecastNotFoundError(f"Aucune prévision disponible pour le produit {product_id}.")
    entry = forecasts[product_id]
    return {
        "id_produit": product_id,
        "modele": entry["modele"],
        "date_calcul": entry["date_calcul"],
        "points": entry["points"][:horizon],
    }


def generate_forecasts(
    *,
    product_ids: list[str] | None = None,
    horizon: int = 30,
) -> dict:
    requested = [str(item) for item in product_ids] if product_ids is not None else None
    filter_ids = set(requested) if requested is not None else None
    forecasts = _load_forecasts(filter_ids)
    generated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    results: list[dict] = []
    errors: list[dict] = []

    for product_id in (requested if requested is not None else sorted(forecasts)):
        entry = forecasts.get(product_id)
        if entry is None:
            errors.append({"product_id": product_id, "error": "Aucune prévision disponible pour ce produit."})
            continue
        results.append(
            {
                "id_produit": product_id,
                "modele": entry["modele"],
                "date_calcul": entry["date_calcul"],
                "points": entry["points"][:horizon],
            }
        )
    return {
        "generated_at": generated_at,
        "horizon": horizon,
        "forecasts": results,
        "errors": errors,
    }
