"""Préparation des séries temporelles — frontière entre M2 (data) et M3 (forecasting).

Contrat d'entrée (une ligne par produit et par date) :
    product_id   : identifiant du produit
    date         : date (ISO)
    demand       : quantité demandée (>= 0)
    promo        : 0/1, optionnel (variable externe)
    is_holiday   : 0/1, optionnel (variable externe)
    stockout_flag: 0/1, optionnel (1 = rupture : demande censurée)

Ce module ne contient aucune logique de modèle : uniquement de la
normalisation de données, pour rester simple et testable.
"""

from __future__ import annotations

import warnings
from collections.abc import Sequence

import numpy as np
import pandas as pd

REQUIRED_COLUMNS = ("product_id", "date", "demand")
EXOG_COLUMNS = ("promo", "is_holiday")


def prepare_series(
    df: pd.DataFrame,
    product_id: object | None = None,
    date_col: str = "date",
    value_col: str = "demand",
    freq: str = "D",
    drop_stockouts: bool = False,
) -> pd.Series:
    """Retourne une série temporelle propre pour un produit.

    Étapes :
        1. vérification des colonnes du contrat M2 ;
        2. filtrage du produit demandé ;
        3. dédoublonnage + tri chronologique ;
        4. réindexation sur la fréquence cible (un jour sans vente vaut 0) ;
        5. si ``drop_stockouts`` est vrai, les jours de rupture sont marqués
           ``NaN`` (demande censurée) : les modèles les ignorent à l'entraînement.

    Args:
        df: DataFrame contenant au moins ``product_id``, ``date`` et ``demand``.
        product_id: produit à extraire (``None`` = ne pas filtrer).
        date_col: nom de la colonne de date.
        value_col: nom de la colonne de demande.
        freq: fréquence cible (``"D"``, ``"W"``, ``"MS"``).
        drop_stockouts: exclure les jours marqués ``stockout_flag == 1``.

    Raises:
        ValueError: si une colonne du contrat manque ou si la série est vide.
    """
    missing = [column for column in REQUIRED_COLUMNS if column not in df.columns]
    if missing:
        raise ValueError(f"Colonnes manquantes dans le contrat M2 : {missing}")

    data = df
    if product_id is not None:
        # Les références M2 sont des chaînes (ex. "10002", "15044A"). Pandas
        # peut les typer en int/str mélangés : on compare toujours en texte
        # pour ne pas éclater un produit en deux séries.
        data = df[df["product_id"].astype(str) == str(product_id)]
    if data.empty:
        raise ValueError(f"Aucune donnée pour product_id={product_id!r}")

    data = data.copy()
    data[date_col] = pd.to_datetime(data[date_col])

    flags: pd.Series | None = None
    if drop_stockouts and "stockout_flag" in data.columns:
        flags = (
            data.set_index(date_col)["stockout_flag"]
            .astype(float)
            .groupby(level=0)
            .last()
        )

    series = (
        data[[date_col, value_col]]
        .drop_duplicates(subset=[date_col], keep="last")
        .sort_values(date_col)
        .set_index(date_col)[value_col]
        .astype(float)
    )

    # Réindexation journalière : les dates absentes représentent une demande
    # nulle. Pour une fréquence agrégée (W, MS...), on SOMME ensuite les jours
    # inclus — ``asfreq`` réindexerait au lieu d'agréger et écraserait la
    # demande (ex. 6 jours sur 7 perdus en hebdomadaire, série vide en
    # mensuel selon l'ancre).
    daily = series.asfreq("D").fillna(0.0)
    if freq == "D":
        series = daily
    else:
        offset = pd.tseries.frequencies.to_offset(freq)
        series = daily.resample(offset).sum()
        if series.empty:
            raise ValueError(
                f"Aucune donnée après agrégation en fréquence {freq!r} "
                f"(série vide)."
            )
    series.index.name = "date"

    if flags is not None:
        stockout = flags.reindex(series.index).fillna(0.0)
        series[stockout == 1] = np.nan

    return series


def prepare_exog(
    df: pd.DataFrame,
    product_id: object | None,
    index: pd.DatetimeIndex,
    columns: Sequence[str] = EXOG_COLUMNS,
    date_col: str = "date",
) -> pd.DataFrame | None:
    """Extrait les variables externes disponibles et les aligne sur la série.

    Retourne ``None`` si aucune colonne externe n'est présente, ce qui permet
    au pipeline de fonctionner avec un dataset minimal.
    """
    present = [column for column in columns if column in df.columns]
    if not present:
        return None

    data = df
    if product_id is not None:
        data = df[df["product_id"].astype(str) == str(product_id)]
    if data.empty:
        return None

    exog = data[[date_col, *present]].copy()
    exog[date_col] = pd.to_datetime(exog[date_col])
    exog = (
        exog.drop_duplicates(subset=[date_col], keep="last")
        .set_index(date_col)[present]
        .astype(float)
    )
    # Les valeurs externes manquantes sont neutralisées à 0.
    return exog.reindex(index).fillna(0.0)


def infer_frequency(index: pd.DatetimeIndex, default: str = "D") -> str:
    """Déduit la fréquence d'une série (fallback : journalier)."""
    if len(index) < 3:
        return default

    with warnings.catch_warnings():
        # pandas 3/4 : le type de retour de infer_freq est en transition.
        warnings.simplefilter("ignore")
        frequency = pd.infer_freq(pd.DatetimeIndex(index))

    if frequency is None:
        return default
    # Compatible str (pandas < 4) et BaseOffset (pandas >= 4).
    return getattr(frequency, "freqstr", str(frequency))


def future_index(last_date, horizon: int, freq: str = "D") -> pd.DatetimeIndex:
    """Construit l'index des ``horizon`` dates futures après ``last_date``."""
    offset = pd.tseries.frequencies.to_offset(freq)
    return pd.date_range(
        start=pd.Timestamp(last_date) + offset,
        periods=horizon,
        freq=offset,
    )
