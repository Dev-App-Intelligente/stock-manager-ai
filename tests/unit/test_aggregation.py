import pandas as pd

from data_pipeline.transformation import daily_demand, monthly_demand, weekly_demand


def make():
    rows = [
        # facture, ref, type, qte, date, prix, aberrant
        ["1", "A", "sortie", 10, "2010-01-04 10:00", 2.0, False],
        ["2", "A", "sortie", 5, "2010-01-04 15:00", 2.0, False],
        ["3", "A", "sortie", 3, "2010-01-07 09:00", 3.0, False],
        ["C4", "A", "retour", 2, "2010-01-07 11:00", 3.0, False],
        ["5", "B", "sortie", 4, "2010-01-06 09:00", 1.0, False],
    ]
    df = pd.DataFrame(rows, columns=["facture", "reference", "type", "quantite", "date", "prix_unitaire", "est_aberrant"])
    df["date"] = pd.to_datetime(df["date"])
    return df


def test_daily_no_gaps_and_zeros():
    d = daily_demand(make())
    a = d[d.reference_produit == "A"].set_index("date")
    assert len(a) == 4                               # 4 au 7 janvier, sans trou
    assert a.loc["2010-01-04", "quantite_vendue"] == 15
    assert a.loc["2010-01-04", "nb_commandes"] == 2
    assert a.loc["2010-01-05", "quantite_vendue"] == 0
    assert a.loc["2010-01-07", "quantite_retournee"] == 2
    assert a.loc["2010-01-05", "prix_moyen"] == 2.0  # dernier prix connu
    b = d[d.reference_produit == "B"]
    assert b["date"].min() == pd.Timestamp("2010-01-06")  # pas de zéros avant la 1re vente


def test_weekly_monthly_conserve_totals():
    d = daily_demand(make())
    for agg in (weekly_demand(d), monthly_demand(d)):
        assert agg["quantite_vendue"].sum() == d["quantite_vendue"].sum()
    w = weekly_demand(d)
    assert (w["date"].dt.dayofweek == 0).all()       # semaines commencent le lundi


def test_return_only_product_excluded():
    df = make()
    extra = pd.DataFrame([["C9", "Z", "retour", 1, pd.Timestamp("2010-01-05 10:00"), 1.0, False]], columns=df.columns)
    d = daily_demand(pd.concat([df, extra], ignore_index=True))
    assert "Z" not in set(d.reference_produit)
    assert d["prix_moyen"].isna().sum() == 0


def test_returns_on_days_without_sales_are_kept():
    df = make()
    extra = pd.DataFrame([["C8", "A", "retour", 4, pd.Timestamp("2010-01-05 10:00"), 2.0, False]], columns=df.columns)
    d = daily_demand(pd.concat([df, extra], ignore_index=True))
    assert d["quantite_retournee"].sum() == 2 + 4
    a = d[d.reference_produit == "A"].set_index("date")
    assert a.loc["2010-01-05", "quantite_retournee"] == 4
    assert a.loc["2010-01-05", "quantite_vendue"] == 0
