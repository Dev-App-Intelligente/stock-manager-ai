"""Routes API M3 (prévisions) implémentées côté M5.

- ``POST /api/forecasts/generate`` : génère les prévisions avec le
  ``ForecastService`` de M3 et les persiste dans la table ``previsions``.
- ``GET  /api/forecasts/metrics`` : lit les métriques d'évaluation M3.
- ``GET  /api/forecasts/{product_id}`` : lit les prévisions stockées, ou les
  génère à la demande si aucune prévision n'existe encore.

La référence produit canonique est ``produits.reference`` (M1/M2), également
utilisée comme ``product_id`` par M3.
"""

from __future__ import annotations

import csv
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import config
from app.database.session import get_db
from app.models.inventory import Prevision, Produit
from app.schemas.forecast import (
    ForecastGenerateRequest,
    ForecastGenerateResponse,
    ForecastMetrics,
    ForecastPoint,
    ProductForecast,
)
from forecasting.predict import ForecastService

router = APIRouter(prefix="/api/forecasts", tags=["forecasts"])

_FREQ_RULES = {"D": None, "W": "W-SUN", "MS": "MS"}


def get_forecast_service() -> ForecastService:
    """Injecte le service M3 configuré sur le registre de modèles local."""
    return ForecastService(config.FORECAST_ARTIFACTS_DIR)


def _naive_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _to_date(value: object) -> date:
    if isinstance(value, pd.Timestamp):
        return value.date()
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _optional_number(value: object) -> float | None:
    if value is None:
        return None
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if pd.isna(number):
        return None
    return number


def _apply_frequency(frame: pd.DataFrame, freq: str) -> pd.DataFrame:
    """Agrège les points journaliers M3 selon la fréquence demandée."""
    rule = _FREQ_RULES.get(freq)
    if rule is None or frame.empty:
        return frame
    indexed = frame.set_index(pd.to_datetime(frame["date_prevue"]))
    aggregated = (
        indexed[["quantite_prevue", "borne_inf", "borne_sup"]]
        .resample(rule)
        .sum(min_count=1)
        .reset_index()
    )
    aggregated["id_produit"] = frame["id_produit"].iloc[0]
    aggregated["modele"] = frame["modele"].iloc[0]
    aggregated["date_calcul"] = frame["date_calcul"].iloc[0]
    return aggregated[frame.columns]


def _to_product_forecast(product_id: str, frame: pd.DataFrame) -> ProductForecast:
    points = [
        ForecastPoint(
            date_prevue=_to_date(row.date_prevue),
            quantite_prevue=max(float(row.quantite_prevue), 0.0),
            borne_inf=_optional_number(row.borne_inf),
            borne_sup=_optional_number(row.borne_sup),
        )
        for row in frame.itertuples(index=False)
    ]
    return ProductForecast(
        id_produit=product_id,
        modele=str(frame["modele"].iloc[0]),
        date_calcul=_to_datetime(frame["date_calcul"].iloc[0]),
        points=points,
    )


def _to_datetime(value: object) -> datetime:
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime().replace(tzinfo=None)
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    return datetime.fromisoformat(str(value)).replace(tzinfo=None)


def _decimal(value: object) -> Decimal | None:
    number = _optional_number(value)
    if number is None:
        return None
    return Decimal(str(round(number, 2)))


def _persist_forecast(
    db: Session,
    produit: Produit,
    frame: pd.DataFrame,
    date_calcul: datetime,
) -> None:
    for row in frame.itertuples(index=False):
        db.add(
            Prevision(
                id_produit=produit.id,
                date_prevue=_to_date(row.date_prevue),
                quantite_prevue=max(_decimal(row.quantite_prevue) or Decimal("0"), Decimal("0")),
                borne_inf=_decimal(row.borne_inf),
                borne_sup=_decimal(row.borne_sup),
                modele=str(row.modele)[:50],
                date_calcul=date_calcul,
            )
        )


def _stored_forecast(
    db: Session,
    produit: Produit,
    horizon: int,
) -> ProductForecast | None:
    latest = db.scalar(
        select(func.max(Prevision.date_calcul)).where(Prevision.id_produit == produit.id)
    )
    if latest is None:
        return None
    rows = db.scalars(
        select(Prevision)
        .where(
            Prevision.id_produit == produit.id,
            Prevision.date_calcul == latest,
        )
        .order_by(Prevision.date_prevue)
        .limit(horizon)
    ).all()
    if not rows:
        return None
    return ProductForecast(
        id_produit=produit.reference,
        modele=rows[0].modele,
        date_calcul=rows[0].date_calcul,
        points=[
            ForecastPoint(
                date_prevue=row.date_prevue,
                quantite_prevue=float(row.quantite_prevue),
                borne_inf=float(row.borne_inf) if row.borne_inf is not None else None,
                borne_sup=float(row.borne_sup) if row.borne_sup is not None else None,
            )
            for row in rows
        ],
    )


def _find_product(db: Session, product_id: str) -> Produit | None:
    return db.scalar(select(Produit).where(Produit.reference == product_id))


@router.post("/generate", response_model=ForecastGenerateResponse)
def generate_forecasts(
    payload: ForecastGenerateRequest,
    db: Session = Depends(get_db),
    service: ForecastService = Depends(get_forecast_service),
) -> ForecastGenerateResponse:
    if payload.force_retrain:
        raise HTTPException(
            status_code=400,
            detail=(
                "Le réentraînement n'est pas déclenché par l'API. "
                "Lancer le pipeline M3/DVC puis relancer la génération."
            ),
        )

    available_models = set(service.list_products())
    errors: list[dict] = []
    produits_par_reference: dict[str, Produit] = {}

    if payload.product_ids is None:
        if not available_models:
            return ForecastGenerateResponse(
                generated_at=_naive_now(),
                horizon=payload.horizon,
                forecasts=[],
                errors=[
                    {
                        "product_id": None,
                        "error": "Aucun modèle entraîné disponible dans le registre M3.",
                    }
                ],
            )
        produits = db.scalars(
            select(Produit)
            .where(Produit.reference.in_(available_models), Produit.archive.is_(False))
            .order_by(Produit.reference)
        ).all()
        produits_par_reference = {p.reference: p for p in produits}
        target_ids = sorted(produits_par_reference)
        for model_ref in sorted(available_models - set(produits_par_reference)):
            errors.append(
                {
                    "product_id": model_ref,
                    "error": "Produit absent du référentiel M1 (ignoré).",
                }
            )
    else:
        # Dédoublonne en conservant l'ordre demandé pour éviter des insertions en double.
        target_ids = list(dict.fromkeys(str(product_id) for product_id in payload.product_ids))
        if target_ids:
            produits = db.scalars(
                select(Produit).where(Produit.reference.in_(target_ids))
            ).all()
            produits_par_reference = {p.reference: p for p in produits}

    generated_at = _naive_now()
    forecasts: list[ProductForecast] = []

    for product_id in target_ids:
        produit = produits_par_reference.get(product_id)
        if produit is None:
            errors.append(
                {
                    "product_id": product_id,
                    "error": "Produit inconnu dans le référentiel M1.",
                }
            )
            continue
        if product_id not in available_models:
            errors.append(
                {
                    "product_id": product_id,
                    "error": "Aucun modèle entraîné pour ce produit.",
                }
            )
            continue
        try:
            frame = service.generate(
                product_id,
                horizon=payload.horizon,
                alpha=payload.alpha,
            )
            frame = _apply_frequency(frame, payload.freq)
            frame["date_calcul"] = generated_at
            _persist_forecast(db, produit, frame, generated_at)
            forecasts.append(_to_product_forecast(product_id, frame))
        except Exception as exc:  # un produit en échec ne bloque pas les autres
            errors.append({"product_id": product_id, "error": str(exc)})

    if forecasts:
        db.commit()
    else:
        db.rollback()

    return ForecastGenerateResponse(
        generated_at=generated_at,
        horizon=payload.horizon,
        forecasts=forecasts,
        errors=errors,
    )


@router.get("/metrics", response_model=list[ForecastMetrics])
def get_forecast_metrics(
    product_id: str | None = Query(default=None),
) -> list[ForecastMetrics]:
    metrics_path = Path(config.FORECAST_METRICS_FILE)
    if not metrics_path.exists():
        return []

    trained_at = datetime.fromtimestamp(
        metrics_path.stat().st_mtime, tz=timezone.utc
    ).replace(tzinfo=None)
    results: list[ForecastMetrics] = []

    with metrics_path.open(newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            row_product = (row.get("product_id") or "").strip()
            if product_id and row_product != product_id:
                continue
            if (row.get("status") or "ok").strip().lower() not in {"", "ok"}:
                continue
            mae = _optional_number(row.get("test_mae"))
            rmse = _optional_number(row.get("test_rmse"))
            wape = _optional_number(row.get("test_wape"))
            if mae is None or rmse is None:
                continue
            try:
                results.append(
                    ForecastMetrics(
                        id_produit=row_product,
                        modele=(row.get("model") or "").strip(),
                        mae=mae,
                        rmse=rmse,
                        mape=_optional_number(row.get("test_mape")),
                        wape=wape,
                        n_train=int(float(row.get("n_train") or 0)),
                        n_test=int(float(row.get("n_test") or 0)),
                        trained_at=trained_at,
                    )
                )
            except (TypeError, ValueError):
                continue
    return results


# IMPORTANT : cette route doit être déclarée APRÈS /metrics
@router.get("/{product_id}", response_model=ProductForecast)
def get_product_forecast(
    product_id: str,
    horizon: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(get_db),
    service: ForecastService = Depends(get_forecast_service),
) -> ProductForecast:
    produit = _find_product(db, product_id)
    if produit is None:
        raise HTTPException(status_code=404, detail="Produit inconnu dans le référentiel M1.")

    stored = _stored_forecast(db, produit, horizon)
    if stored is not None:
        return stored

    if product_id not in set(service.list_products()):
        raise HTTPException(
            status_code=503,
            detail=f"Aucun modèle entraîné disponible pour le produit {product_id}.",
        )

    generated_at = _naive_now()
    try:
        frame = service.generate(product_id, horizon=horizon)
        frame["date_calcul"] = generated_at
        _persist_forecast(db, produit, frame, generated_at)
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail=f"Prévision indisponible pour {product_id} : {exc}",
        ) from exc
    return _to_product_forecast(product_id, frame)
