from __future__ import annotations

import warnings
from typing import Optional

import pandas as pd

VALID_FREQS = {"D", "W", "MS"}


def infer_frequency(index: pd.DatetimeIndex, default: str = "D") -> str:
    """Déduit la fréquence d'une série (fallback : journalier)."""
    if len(index) < 3:
        return default
    with warnings.catch_warnings():
        # pandas 3 prépare un changement de type de retour pour infer_freq
        warnings.simplefilter("ignore")
        freq = pd.infer_freq(pd.DatetimeIndex(index))
    if freq is None:
        return default
    # Compatible str (pandas < 4) et BaseOffset (pandas >= 4)
    return getattr(freq, "freqstr", str(freq))


def future_index(last_date, horizon: int, freq: str = "D") -> pd.DatetimeIndex:
    """Construit l'index des `horizon` dates futures après `last_date`."""
    offset = pd.tseries.frequencies.to_offset(freq)
    start = pd.Timestamp(last_date) + offset
    return pd.date_range(start=start, periods=horizon, freq=offset)


def as_series(
    df: pd.DataFrame,
    product_id: Optional[str] = None,
    date_col: str = "date",
    value_col: str = "demand",
    freq: str = "D",
) -> pd.Series:
    """Extrait une série temporelle propre pour un produit.

    Contrat d'entrée : colonnes `product_id`, `date`, `demand`.
    """
    data = df
    if product_id is not None:
        data = data[data["product_id"] == product_id]

    series = (
        data[[date_col, value_col]]
        .assign(**{date_col: lambda d: pd.to_datetime(d[date_col])})
        .drop_duplicates(subset=[date_col], keep="last")
        .sort_values(date_col)
        .set_index(date_col)[value_col]
        .astype(float)
    )
    if series.empty:
        raise ValueError(f"Série vide pour product_id={product_id!r}")

    # Réindexation pour combler les trous (0 = aucune demande ce jour-là)
    series = series.asfreq(freq).fillna(0.0)
    series.index.name = "date"
    return series


def clip_non_negative(series: pd.Series) -> pd.Series:
    return series.clip(lower=0.0)
