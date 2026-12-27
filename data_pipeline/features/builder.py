"""M2.5 : feature engineering sur la demande journalière.

Entrée : `daily_demand` (reference_produit, date, quantite_vendue, ...).
Sortie : une ligne par produit et par jour avec la cible `quantite_vendue`
et des variables explicatives.

IMPORTANT : aucune fuite d'information. Toutes les variables d'historique
(retards, moyennes mobiles...) n'utilisent que les jours PRÉCÉDENTS (jusqu'à J-1).

Variables de calendrier
  jour_semaine (0=lundi), mois, jour_du_mois, semaine_annee, trimestre,
  est_weekend, est_ferie (jours fériés britanniques), jour_ferme (la boutique
  n'a eu AUCUNE vente ce jour-là, tous produits confondus),
  jours_avant_noel (0 à 365)
Variables d'historique (par produit)
  lag_1, lag_7, lag_14, lag_28            ventes d'il y a 1, 7, 14, 28 jours
  moy_mobile_7/14/28                      moyenne des 7/14/28 jours précédents
  ecart_type_28                           volatilité sur les 28 jours précédents
  jours_depuis_derniere_vente             nombre de jours sans vente (0 si vente hier)
  age_produit_jours                       jours écoulés depuis la 1re vente
  prix_veille                             prix moyen connu de la veille
"""
import numpy as np
import pandas as pd

# Jours fériés (Angleterre et Pays de Galles) sur la période du dataset
HOLIDAYS = pd.to_datetime([
    "2009-12-25", "2009-12-28",
    "2010-01-01", "2010-04-02", "2010-04-05", "2010-05-03", "2010-05-31",
    "2010-08-30", "2010-12-25", "2010-12-26", "2010-12-27", "2010-12-28",
    "2011-01-03", "2011-04-22", "2011-04-25", "2011-04-29", "2011-05-02",
    "2011-05-30", "2011-08-29", "2011-12-26", "2011-12-27",
])

LAGS = (1, 7, 14, 28)
WINDOWS = (7, 14, 28)


def calendar_features(df: pd.DataFrame) -> pd.DataFrame:
    d = df["date"]
    out = df.copy()
    out["jour_semaine"] = d.dt.dayofweek.astype("int8")
    out["mois"] = d.dt.month.astype("int8")
    out["jour_du_mois"] = d.dt.day.astype("int8")
    out["semaine_annee"] = d.dt.isocalendar().week.astype("int8")
    out["trimestre"] = d.dt.quarter.astype("int8")
    out["est_weekend"] = (d.dt.dayofweek >= 5)
    out["est_ferie"] = d.isin(HOLIDAYS)
    # jour fermé : aucune vente dans toute la boutique ce jour-là
    total = df.groupby("date")["quantite_vendue"].transform("sum")
    out["jour_ferme"] = total == 0
    noel = pd.to_datetime(d.dt.year.astype(str) + "-12-25")
    noel = noel.where(d <= noel, pd.to_datetime((d.dt.year + 1).astype(str) + "-12-25"))
    out["jours_avant_noel"] = (noel - d).dt.days.astype("int16")
    return out


def history_features(df: pd.DataFrame) -> pd.DataFrame:
    """Variables d'historique, calculées par produit sans utiliser le jour J."""
    out = df.sort_values(["reference_produit", "date"]).reset_index(drop=True)
    g = out.groupby("reference_produit", sort=False)
    q = out["quantite_vendue"].astype("float64")
    pos = g.cumcount()                                    # 0 pour le 1er jour du produit

    for k in LAGS:
        out[f"lag_{k}"] = g["quantite_vendue"].shift(k)

    # sommes cumulées par produit (méthode rapide pour les fenêtres glissantes)
    out["_q"] = q
    out["_q2"] = q * q
    cs = out.groupby("reference_produit", sort=False)["_q"].cumsum()
    cs2 = out.groupby("reference_produit", sort=False)["_q2"].cumsum()
    gcs = cs.groupby(out["reference_produit"], sort=False)
    gcs2 = cs2.groupby(out["reference_produit"], sort=False)
    prev = gcs.shift(1)
    prev2 = gcs2.shift(1)
    for w in WINDOWS:
        n = np.minimum(pos, w).replace(0, np.nan)         # nb de jours réellement disponibles
        s = prev - gcs.shift(w + 1).fillna(0)
        out[f"moy_mobile_{w}"] = s / n
        if w == 28:
            s2 = prev2 - gcs2.shift(w + 1).fillna(0)
            var = (s2 / n - (s / n) ** 2).clip(lower=0)
            out["ecart_type_28"] = np.sqrt(var)

    # jours écoulés depuis la dernière vente (vente = quantite_vendue > 0), jour J exclu
    vendu = out["quantite_vendue"] > 0
    jour_idx = pos.where(vendu)
    last_sale = jour_idx.groupby(out["reference_produit"], sort=False).ffill()
    last_sale_prev = last_sale.groupby(out["reference_produit"], sort=False).shift(1)
    out["jours_depuis_derniere_vente"] = (pos - last_sale_prev - 1)
    out["age_produit_jours"] = pos.astype("int32")
    out["prix_veille"] = g["prix_moyen"].shift(1)

    out = out.drop(columns=["_q", "_q2"])
    return out


def build_features(daily: pd.DataFrame) -> pd.DataFrame:
    base = daily[["reference_produit", "date", "quantite_vendue", "quantite_retournee",
                  "nb_commandes", "prix_moyen", "jour_aberrant"]].copy()
    feats = history_features(calendar_features(base))
    # `nb_commandes` et `quantite_retournee` du jour J ne sont pas connus à l'avance : retirés
    feats = feats.drop(columns=["nb_commandes", "quantite_retournee", "prix_moyen"])
    for c in feats.select_dtypes("float64").columns:
        feats[c] = feats[c].round(4)
    return feats
