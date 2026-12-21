"""Modèle pyfunc MLflow pour les prévisions M3.

Le wrapper recharge le modèle ``joblib`` sauvegardé par M3 et expose une
interface ``predict`` standard MLflow, utilisable depuis le Model Registry.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import mlflow.pyfunc
import numpy as np
import pandas as pd


class ForecastPyFunc(mlflow.pyfunc.PythonModel):
    """Wrapper MLflow d'un modèle de prévision M3.

    L'horizon peut être passé dans ``params={"horizon": 30}`` ou dans une
    colonne ``horizon`` du DataFrame d'entrée. Par défaut : 30 jours.
    """

    def __init__(
        self,
        default_horizon: int = 30,
        default_alpha: float | None = None,
    ) -> None:
        self.default_horizon = default_horizon
        self.default_alpha = default_alpha

    def load_context(self, context) -> None:  # type: ignore[override]
        state_dir = Path(context.artifacts["state"])
        payload = joblib.load(state_dir / "model.joblib")
        self.model_ = payload["model"]
        self.metadata_ = payload.get("metadata", {})

    def predict(
        self,
        context,
        model_input: pd.DataFrame,
        params: dict[str, Any] | None = None,
    ) -> pd.DataFrame:
        params = params or {}
        horizon = params.get("horizon")
        alpha = params.get("alpha")

        if (
            horizon is None
            and isinstance(model_input, pd.DataFrame)
            and "horizon" in model_input.columns
            and not model_input.empty
        ):
            horizon = model_input["horizon"].iloc[0]

        horizon = int(horizon if horizon is not None else self.default_horizon)
        if alpha is None:
            alpha = self.default_alpha
        if alpha is None:
            alpha = float(self.metadata_.get("alpha", 0.05))

        output = self.model_.predict(horizon, alpha=float(alpha))
        mean = output.mean.clip(lower=0.0)
        lower = output.lower.clip(lower=0.0) if output.lower is not None else None
        upper = output.upper.clip(lower=0.0) if output.upper is not None else None
        missing = np.full(len(mean), np.nan)

        return pd.DataFrame(
            {
                "id_produit": str(self.metadata_.get("product_id", "")),
                "date_prevue": mean.index,
                "quantite_prevue": mean.to_numpy(),
                "borne_inf": lower.to_numpy() if lower is not None else missing,
                "borne_sup": upper.to_numpy() if upper is not None else missing,
                "modele": output.model_name,
                "date_calcul": datetime.now(UTC).replace(tzinfo=None),
            }
        )
