import pandas as pd

from data_pipeline.simulation.simulator import categorize, make_suppliers, simulate_stock


def test_categorize():
    assert categorize("WHITE HANGING HEART T-LIGHT HOLDER") == "Bougies et éclairage"
    assert categorize("CHRISTMAS TREE") == "Noël"
    assert categorize("XYZ") == "Divers"


def test_suppliers_reproducible():
    assert make_suppliers().equals(make_suppliers())
    assert len(make_suppliers()) == 12


def test_stock_never_negative_and_balanced():
    dates = pd.date_range("2010-01-01", periods=60)
    daily = pd.DataFrame({"reference_produit": "A", "date": dates,
                          "quantite_vendue": [5, 0, 9] * 20, "quantite_retournee": [0, 1, 0] * 20,
                          "jour_aberrant": False})
    prods = pd.DataFrame({"reference": ["A"], "delai_livraison": [5]})
    ent, finals = simulate_stock(daily, prods)
    net = (daily.quantite_vendue - daily.quantite_retournee).sum()
    assert finals["A"] >= 0
    assert ent["quantite"].sum() - net == finals["A"]   # stock = entrées - sorties nettes


def test_run_emits_contract_files():
    from data_pipeline.simulation.simulator import run

    clean = pd.DataFrame({
        "reference": ["A", "A"], "designation": ["Article X", "Article X"],
        "type": ["sortie", "retour"], "quantite": [5.0, 1.0],
        "date": pd.to_datetime(["2010-01-01", "2010-01-02"]),
        "prix_unitaire": [2.0, 2.0], "facture": ["1", "C2"],
    })
    daily = pd.DataFrame({
        "reference_produit": "A", "date": pd.date_range("2010-01-01", periods=3),
        "quantite_vendue": [5, 0, 0], "quantite_retournee": [0, 1, 0], "jour_aberrant": False,
    })
    suppliers, categories, products, movements = run(clean, daily)
    assert set(categories.columns) == {"id_categorie", "categorie"}
    assert categories["id_categorie"].is_unique
    # contrat d'import : id_categorie présent et référencé par les produits
    assert {"categorie", "id_categorie"} <= set(products.columns)
    assert set(products["id_categorie"]) <= set(categories["id_categorie"])
    assert set(movements["type"]) <= {"entree", "sortie", "retour"}
    assert len(suppliers) == 12
