"""M2.4 : agrégation des transactions propres en séries de demande.

Entrée : DataFrame issu de `cleaning.clean`.
Sorties :
  - demande_journaliere : 1 ligne par produit et par jour, SANS trou
    (jours sans vente = 0), de la 1re vente du produit à la dernière date du jeu
  - demande_hebdomadaire / demande_mensuelle : mêmes colonnes agrégées
    (date = début de semaine (lundi) ou début de mois)

Colonnes :
  reference_produit, date, quantite_vendue, nb_commandes, quantite_retournee,
  prix_moyen, jour_aberrant
"""
import pandas as pd

KEY = ["reference_produit", "date"]


def daily_demand(clean_df: pd.DataFrame) -> pd.DataFrame:
    df = clean_df.copy()
    df["jour"] = df["date"].dt.normalize()
    df["val"] = df["quantite"] * df["prix_unitaire"]

    ventes = df[df["type"] == "sortie"]
    retours = df[df["type"] == "retour"]

    g = ventes.groupby(["reference", "jour"]).agg(
        quantite_vendue=("quantite", "sum"),
        nb_commandes=("facture", "nunique"),
        valeur=("val", "sum"),
        jour_aberrant=("est_aberrant", "any"),
    )
    r = retours.groupby(["reference", "jour"])["quantite"].sum().rename("quantite_retournee")
    g = g.join(r, how="outer").reset_index()
    # produits sans aucune vente exclus (rien à prévoir)
    vendus = ventes["reference"].unique()
    g = g[g["reference"].isin(vendus)]
    g[["quantite_vendue", "nb_commandes", "quantite_retournee", "valeur"]] = (
        g[["quantite_vendue", "nb_commandes", "quantite_retournee", "valeur"]].fillna(0)
    )
    g["jour_aberrant"] = g["jour_aberrant"].fillna(False).astype(bool)

    fin = df["jour"].max()
    pieces = []
    for ref, sub in g.groupby("reference"):
        debut = sub["jour"].min()
        idx = pd.date_range(debut, fin, freq="D", name="jour")
        s = sub.set_index("jour").reindex(idx)
        s["reference_produit"] = ref
        pieces.append(s.reset_index())
    out = pd.concat(pieces, ignore_index=True)

    for c in ["quantite_vendue", "nb_commandes", "quantite_retournee", "valeur"]:
        out[c] = out[c].fillna(0)
    out["jour_aberrant"] = out["jour_aberrant"].fillna(False).astype(bool)
    out["prix_moyen"] = (out["valeur"] / out["quantite_vendue"].where(out["quantite_vendue"] > 0))
    out = out.sort_values(["reference_produit", "jour"])
    out["prix_moyen"] = out.groupby("reference_produit")["prix_moyen"].transform(lambda s: s.ffill().bfill())
    out["prix_moyen"] = out["prix_moyen"].round(4)

    out = out.rename(columns={"jour": "date"})
    for c in ["quantite_vendue", "nb_commandes", "quantite_retournee"]:
        out[c] = out[c].astype("int64")
    return out[["reference_produit", "date", "quantite_vendue", "nb_commandes",
                "quantite_retournee", "prix_moyen", "jour_aberrant"]].reset_index(drop=True)


def _resample(daily: pd.DataFrame, rule: str) -> pd.DataFrame:
    d = daily.copy()
    d["valeur"] = d["prix_moyen"] * d["quantite_vendue"]
    d["periode"] = d["date"].dt.to_period("W-SUN" if rule == "W" else "M").dt.start_time
    g = d.groupby(["reference_produit", "periode"]).agg(
        quantite_vendue=("quantite_vendue", "sum"),
        nb_commandes=("nb_commandes", "sum"),
        quantite_retournee=("quantite_retournee", "sum"),
        valeur=("valeur", "sum"),
        prix_dernier=("prix_moyen", "last"),
        jour_aberrant=("jour_aberrant", "any"),
    ).reset_index()
    g["prix_moyen"] = (g["valeur"] / g["quantite_vendue"].where(g["quantite_vendue"] > 0)).fillna(g["prix_dernier"]).round(4)
    g = g.rename(columns={"periode": "date"})
    return g[["reference_produit", "date", "quantite_vendue", "nb_commandes",
              "quantite_retournee", "prix_moyen", "jour_aberrant"]]


def weekly_demand(daily: pd.DataFrame) -> pd.DataFrame:
    return _resample(daily, "W")


def monthly_demand(daily: pd.DataFrame) -> pd.DataFrame:
    return _resample(daily, "M")
