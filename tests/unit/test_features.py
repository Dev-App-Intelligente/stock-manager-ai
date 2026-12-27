import numpy as np
import pandas as pd

from data_pipeline.features import build_features


def make(values, ref="A", start="2010-12-20"):
    dates = pd.date_range(start, periods=len(values))
    return pd.DataFrame({"reference_produit": ref, "date": dates, "quantite_vendue": values,
                         "nb_commandes": 1, "quantite_retournee": 0, "prix_moyen": 2.0,
                         "jour_aberrant": False})


def test_lags_and_no_leakage():
    f = build_features(make([1, 2, 3, 4, 5, 6, 7, 8, 9, 10]))
    assert np.isnan(f.loc[0, "lag_1"])
    assert f.loc[3, "lag_1"] == 3
    assert f.loc[8, "lag_7"] == 2
    # jour 8 (valeur 9) : les 7 jours précédents sont les valeurs 2..8, le jour 8 lui-même est exclu
    assert abs(f.loc[8, "moy_mobile_7"] - np.mean([2, 3, 4, 5, 6, 7, 8])) < 1e-9


def test_moving_average_ignores_today():
    f = build_features(make([0, 0, 0, 100]))
    assert f.loc[3, "moy_mobile_7"] == 0          # le 100 du jour J n'est pas utilisé


def test_calendar_and_closed_days():
    a = make([5, 0, 3, 4, 2, 6, 1, 7], start="2010-12-22")        # 22 au 29 décembre 2010
    f = build_features(a).set_index("date")
    assert f.loc["2010-12-27", "est_ferie"]
    assert not f.loc["2010-12-22", "est_ferie"]
    assert f.loc["2010-12-23", "jour_ferme"]                      # 0 vente pour toute la boutique
    assert f.loc["2010-12-24", "jours_avant_noel"] == 1
    assert f.loc["2010-12-25", "est_weekend"]


def test_days_since_last_sale_and_age():
    f = build_features(make([3, 0, 0, 5]))
    assert f.loc[3, "jours_depuis_derniere_vente"] == 2           # hier et avant-hier : 0 vente
    assert f.loc[1, "jours_depuis_derniere_vente"] == 0           # vente la veille
    assert f.loc[3, "age_produit_jours"] == 3


def test_products_independent():
    a = make([10, 10, 10], ref="A")
    b = make([1, 1, 1], ref="B")
    f = build_features(pd.concat([a, b], ignore_index=True))
    assert f[(f.reference_produit == "B") & (f.date == "2010-12-22")]["lag_1"].iloc[0] == 1


def test_christmas_holidays_included():
    # Noël et lendemain de Noël 2010 étaient fermés : la colonne est_ferie
    # doit les marquer (le calendrier historique les omettait).
    f = build_features(make([5] * 7, start="2010-12-22")).set_index("date")
    assert f.loc["2010-12-25", "est_ferie"]
    assert f.loc["2010-12-26", "est_ferie"]
