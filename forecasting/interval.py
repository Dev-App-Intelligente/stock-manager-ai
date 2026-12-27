"""Intervalles de confiance empiriques autour d'une prévision (M3).

Ce helper est partagé par tous les modèles qui construisent un intervalle à
partir des résidus d'entraînement (baselines, Croston, modèles ML).

Garanties offertes, quel que soit le signe des résidus :

* ``lower <= mean <= upper`` : la prévision centrale est toujours comprise
  dans l'intervalle. Un intervalle entièrement sous la prévision (résidus
  tous négatifs, ex. baseline « naïf » sur un pic final) est trompeur pour
  l'utilisateur — c'était le cas de 960 lignes de ``results/previsions_m4.csv``
  avant l'audit ;
* ``lower >= 0`` : une demande négative n'a pas de sens.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def quantile_interval(
    mean,
    residuals,
    alpha: float = 0.05,
):
    """Intervalle centré sur ``mean`` depuis les résidus d'entraînement.

    L'intervalle est symétrique autour de la prévision : sa demi-largeur est
    le maximum des quantiles bas/haut des résidus. Cette demi-largeur symé-
    trique garantit l'inclusion de la prévision tout en reflétant la
    dispersion observée (y compris le cas d'un paquet de résidus unilatéral).

    Retourne ``(None, None)`` si les résidus sont insuffisants (< 2 valeurs
    finies) — l'appelant peut alors omettre l'intervalle.
    """
    residuals = np.asarray(residuals, dtype=float)
    residuals = residuals[np.isfinite(residuals)]
    if residuals.size < 2:
        return None, None

    mean_array = np.asarray(mean, dtype=float)
    q_low, q_high = np.quantile(residuals, [alpha / 2.0, 1.0 - alpha / 2.0])
    half_width = float(max(abs(q_low), abs(q_high)))

    lower = np.maximum(mean_array - half_width, 0.0)
    upper = mean_array + half_width

    if isinstance(mean, pd.Series):
        return (
            pd.Series(lower, index=mean.index, name="lower"),
            pd.Series(upper, index=mean.index, name="upper"),
        )
    return lower, upper