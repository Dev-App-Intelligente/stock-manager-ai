from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

import joblib
import pandas as pd


class ForecastService:
    """Service de prévision réutilisable par l'API (M3.9)."""

    def __init__(self, registry_dir: str | Path) -> None:
        self.registry_dir = Path(registry_dir)

    # ---------- chargement ----------
    def list_products(self) -> list[str]:
        if not self.registry_dir.exists():
            return []
        return sorted(
            p.name
            for p in self.registry_dir.iterdir()
            if p.is_dir() and (p / "model.joblib").exists()
        )

    def _load(self, product_id: str) -> tuple[object, dict]:
        path = self.registry_dir / str(product_id) / "model.joblib"
        if not path.exists():
            raise FileNotFoundError(f"Modèle introuvable pour {product_id!r}")
        payload = joblib.load(path)
        return payload["model"], payload["metadata"]

    # ---------- génération ----------
    def generate(
        self,
        product_id: str,
        horizon: int = 30,
        alpha: float | None = None,
    ) -> pd.DataFrame:
        """Retourne un DataFrame au format exact de la table `prévisions`."""
        model, metadata = self._load(product_id)
        alpha = alpha if alpha is not None else float(metadata.get("alpha", 0.05))
        output = model.predict(horizon, alpha=alpha)

        mean = output.mean.clip(lower=0.0)
        lower = output.lower.clip(lower=0.0) if output.lower is not None else None
        upper = output.upper.clip(lower=0.0) if output.upper is not None else None
        computed_at = datetime.now(timezone.utc).replace(tzinfo=None)

        return pd.DataFrame(
            {
                "id_produit": str(product_id),
                "date_prevue": mean.index,
                "quantite_prevue": mean.to_numpy(),
                "borne_inf": lower.to_numpy() if lower is not None else None,
                "borne_sup": upper.to_numpy() if upper is not None else None,
                "modele": output.model_name,
                "date_calcul": computed_at,
            }
        )

    def generate_batch(
        self,
        product_ids: Iterable[str] | None = None,
        horizon: int = 30,
        alpha: float | None = None,
    ) -> tuple[pd.DataFrame, list[dict]]:
        """Génère les prévisions de tout le catalogue ; retourne (data, erreurs)."""
        ids = list(product_ids) if product_ids is not None else self.list_products()
        frames: list[pd.DataFrame] = []
        errors: list[dict] = []
        for product_id in ids:
            try:
                frames.append(self.generate(product_id, horizon=horizon, alpha=alpha))
            except Exception as exc:
                errors.append({"product_id": str(product_id), "error": str(exc)})
        data = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
        return data, errors

    # ---------- aide M4 (F13) ----------
    def cumulative_demand(self, product_id: str, lead_time: int) -> float:
        """Demande cumulée sur le délai de livraison (stock de sécurité / ROP)."""
        forecasts = self.generate(product_id, horizon=lead_time)
        return float(forecasts["quantite_prevue"].sum())
