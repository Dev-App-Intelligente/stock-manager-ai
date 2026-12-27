import pandas as pd

from data_pipeline.cleaning import clean


def make(rows):
    cols = ["facture", "reference", "designation", "quantite", "date", "prix_unitaire", "id_client", "pays"]
    df = pd.DataFrame(rows, columns=cols)
    df["date"] = pd.to_datetime(df["date"])
    return df


D = "2010-01-01"


def test_rules():
    df = make([
        ["1", "85048", "Ball", 5, D, 2.0, 1, "UK"],
        ["1", "85048", "Ball", 5, D, 2.0, 1, "UK"],          # doublon
        ["2", "POST", "Postage", 1, D, 10.0, 1, "UK"],        # non produit
        ["3", "85048", "Ball", 3, D, 0.0, 1, "UK"],           # prix 0
        ["C4", "85048", None, -2, D, 2.0, 1, "UK"],           # retour, description manquante
        ["5", "79323P", "Lights", 7, D, 1.5, None, "FR"],
    ])
    out, rep = clean(df)
    assert len(out) == 3
    assert "id_client" not in out.columns
    assert set(out["type"]) == {"sortie", "retour"}
    assert (out["quantite"] > 0).all()
    assert out.loc[out["facture"] == "C4", "designation"].iloc[0] == "BALL"
    assert out.loc[out["facture"] == "C4", "type"].iloc[0] == "retour"


def test_outlier_flag():
    rows = [[str(i), "85048", "Ball", 1, D, 1.0, 1, "UK"] for i in range(1000)]
    rows.append(["x", "85048", "Ball", 10000, D, 1.0, 1, "UK"])
    out, _ = clean(make(rows))
    assert out["est_aberrant"].sum() >= 1
    assert out.loc[out["quantite"] == 10000, "est_aberrant"].iloc[0]


def test_duplicates_after_description_harmonisation():
    df = make([
        ["1", "85048", "Ball", 5, D, 2.0, 1, "UK"],
        ["1", "85048", "BALL ", 5, D, 2.0, 1, "UK"],   # même ligne, description écrite autrement
        ["2", "85048", "Ball", 5, D, 2.0, 1, "UK"],
    ])
    out, _ = clean(df)
    assert len(out) == 2


def test_incoherent_sign_rows_dropped():
    # Une vente sans facture C à quantité négative (ajustement) et un avoir C
    # à quantité positive (incohérent) ne doivent pas polluer la demande.
    df = make([
        ["1", "85048", "Ball", 5, D, 2.0, 1, "UK"],        # vente ok
        ["2", "85048", "Ball", -4, D, 2.0, 1, "UK"],        # vente négative -> suppression
        ["C3", "85048", "Ball", 3, D, 2.0, 1, "UK"],        # avoir positif -> suppression
        ["C4", "85048", "Ball", -2, D, 2.0, 1, "UK"],       # avoir négatif -> retour ok
    ])
    out, rep = clean(df)
    assert len(out) == 2
    types = out.set_index("facture")["type"].to_dict()
    assert types["1"] == "sortie"
    assert types["C4"] == "retour"
