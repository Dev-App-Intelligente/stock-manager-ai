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
