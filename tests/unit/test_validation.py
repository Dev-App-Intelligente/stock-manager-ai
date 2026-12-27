import pandas as pd
import pytest

from data_pipeline.validation import ValidationError, assert_valid, validate_all


def tables():
    d = pd.date_range("2010-01-01", periods=3)
    tr = pd.DataFrame({"facture": ["1", "2", "C3"], "reference": ["A", "A", "A"], "designation": "X",
                       "type": ["sortie", "sortie", "retour"], "quantite": [5, 3, 1],
                       "date": d, "prix_unitaire": 2.0, "pays": "UK", "est_aberrant": False})
    jour = pd.DataFrame({"reference_produit": "A", "date": d, "quantite_vendue": [5, 3, 0],
                         "nb_commandes": [1, 1, 0], "quantite_retournee": [0, 0, 1],
                         "prix_moyen": 2.0, "jour_aberrant": False})
    four = pd.DataFrame({"id": [1], "nom": "F", "contact": "c", "delai_moyen": [5]})
    prod = pd.DataFrame({"reference": ["A"], "designation": "X", "categorie": "Divers",
                         "id_categorie": 1, "id_fournisseur": 1,
                         "prix_unitaire": 2.0, "unite": "piece", "delai_livraison": 5, "stock_actuel": [3]})
    cats = pd.DataFrame({"id_categorie": [1], "categorie": ["Divers"]})
    mvt = pd.DataFrame({"reference_produit": "A", "type": ["entree", "sortie", "sortie", "retour"],
                        "quantite": [10, 5, 3, 1], "date": [d[0], d[0], d[1], d[2]], "commentaire": ""})
    feat = pd.DataFrame({"reference_produit": "A", "date": d, "quantite_vendue": [5, 3, 0],
                         "lag_1": [None, 5, 3], "moy_mobile_7": [None, 5, 4], "moy_mobile_28": [None, 5, 4],
                         "ecart_type_28": [None, 0, 1]})
    return {"transactions": tr, "jour": jour, "semaine": jour.copy(), "mois": jour.copy(),
            "fournisseurs": four, "categories": cats, "produits": prod,
            "mouvements": mvt, "features": feat}


def test_valid_data_passes():
    rep = validate_all(tables())
    assert rep["ok"].all(), rep[~rep["ok"]]
    assert_valid(rep)


def test_detects_wrong_stock():
    t = tables()
    t["produits"]["stock_actuel"] = 99
    rep = validate_all(t)
    assert not rep.loc[rep.controle == "stock_actuel = somme des mouvements", "ok"].iloc[0]
    with pytest.raises(ValidationError):
        assert_valid(rep)


def test_detects_gap_in_calendar():
    t = tables()
    t["jour"] = t["jour"].drop(index=1)
    rep = validate_all(t)
    assert not rep.loc[rep.controle == "calendrier continu sans trou", "ok"].iloc[0]


def test_detects_leakage_in_lag():
    t = tables()
    t["features"]["lag_1"] = [None, 5, 999]
    rep = validate_all(t)
    assert not rep.loc[rep.controle.str.startswith("lag_1"), "ok"].iloc[0]


def test_detects_unknown_category_in_products():
    t = tables()
    t["produits"]["id_categorie"] = 99
    rep = validate_all(t)
    assert not rep.loc[rep.controle == "id_categorie connu dans categories.csv", "ok"].iloc[0]


def test_detects_missing_id_categorie_column():
    t = tables()
    t["produits"] = t["produits"].drop(columns=["id_categorie"])
    rep = validate_all(t)
    assert not rep.loc[rep.controle == "catégorie et id_categorie présents", "ok"].iloc[0]
