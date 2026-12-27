"""M2.6 : contrôles de cohérence des données produites par le pipeline.

`validate_all(tables)` reçoit un dict de DataFrames :
  transactions, jour, semaine, mois, fournisseurs, produits, mouvements, features
et retourne un DataFrame (fichier, controle, ok, detail).
Le pipeline s'arrête si un contrôle échoue (voir `assert_valid`).
"""
import pandas as pd

# L'import PostgreSQL (scripts/import_anas.py / import_dataset.py) n'accepte
# que trois types de mouvements pour l'archive M2 : le pipeline doit produire
# uniquement ceux-là (ajustement / inventaire n'existe pas dans le dataset).
TYPES = {"entree", "sortie", "retour"}
DATE_MIN, DATE_MAX = pd.Timestamp("2009-12-01"), pd.Timestamp("2011-12-10")


class ValidationError(AssertionError):
    pass


def _add(rows, fichier, controle, ok, detail=""):
    rows.append((fichier, controle, bool(ok), str(detail)))


def validate_all(t: dict) -> pd.DataFrame:
    r = []
    tr, jour, sem, mois = t["transactions"], t["jour"], t["semaine"], t["mois"]
    four, prod, mvt, feat = t["fournisseurs"], t["produits"], t["mouvements"], t["features"]
    cats = t.get("categories")

    # --- transactions propres
    f = "transactions_clean"
    _add(r, f, "aucune valeur manquante", tr.isna().sum().sum() == 0, tr.isna().sum().sum())
    _add(r, f, "aucun doublon exact", not tr.duplicated().any(), tr.duplicated().sum())
    _add(r, f, "quantite > 0", (tr["quantite"] > 0).all())
    _add(r, f, "prix_unitaire > 0", (tr["prix_unitaire"] > 0).all())
    _add(r, f, "type valide (sortie/retour)", tr["type"].isin(["sortie", "retour"]).all())
    _add(r, f, "dates dans la période", tr["date"].between(DATE_MIN, DATE_MAX).all())
    _add(r, f, "une désignation par référence", tr.groupby("reference")["designation"].nunique().max() == 1)

    # --- demande journalière
    f = "demande_journaliere"
    _add(r, f, "aucune valeur manquante", jour.isna().sum().sum() == 0, jour.isna().sum().sum())
    _add(r, f, "clé (produit, date) unique", not jour.duplicated(["reference_produit", "date"]).any())
    _add(r, f, "quantités >= 0", (jour[["quantite_vendue", "nb_commandes", "quantite_retournee"]] >= 0).all().all())
    span = jour.groupby("reference_produit")["date"].agg(["min", "max", "count"])
    attendu = (span["max"] - span["min"]).dt.days + 1
    _add(r, f, "calendrier continu sans trou", (attendu == span["count"]).all(),
         f"{(attendu != span['count']).sum()} produits avec trou")
    _add(r, f, "produits connus dans produits.csv", set(jour["reference_produit"]) <= set(prod["reference"]))
    ventes_tr = tr[(tr["type"] == "sortie") & tr["reference"].isin(jour["reference_produit"].unique())]["quantite"].sum()
    _add(r, f, "total ventes = total transactions", jour["quantite_vendue"].sum() == ventes_tr,
         f"{jour['quantite_vendue'].sum()} vs {ventes_tr}")
    ret_tr = tr[(tr["type"] == "retour") & tr["reference"].isin(jour["reference_produit"].unique())]["quantite"].sum()
    _add(r, f, "total retours = total transactions", jour["quantite_retournee"].sum() == ret_tr,
         f"{jour['quantite_retournee'].sum()} vs {ret_tr}")

    # --- agrégations hebdo / mensuelle
    for nom, df in (("demande_hebdomadaire", sem), ("demande_mensuelle", mois)):
        _add(r, nom, "aucune valeur manquante", df.isna().sum().sum() == 0)
        _add(r, nom, "clé (produit, date) unique", not df.duplicated(["reference_produit", "date"]).any())
        _add(r, nom, "total ventes = journalier", df["quantite_vendue"].sum() == jour["quantite_vendue"].sum())
        _add(r, nom, "total retours = journalier", df["quantite_retournee"].sum() == jour["quantite_retournee"].sum())

    # --- fournisseurs
    f = "fournisseurs"
    _add(r, f, "id unique", four["id"].is_unique)
    _add(r, f, "délai moyen entre 1 et 60 jours", four["delai_moyen"].between(1, 60).all())
    _add(r, f, "aucune valeur manquante", four.isna().sum().sum() == 0)

    # --- produits (contrat d'import PostgreSQL)
    f = "produits"
    _add(r, f, "référence unique", prod["reference"].is_unique)
    _add(r, f, "fournisseur existant", prod["id_fournisseur"].isin(four["id"]).all())
    _add(r, f, "catégorie et id_categorie présents", {"categorie", "id_categorie"} <= set(prod.columns))
    _add(r, f, "prix_unitaire > 0", (prod["prix_unitaire"] > 0).all())
    _add(r, f, "delai_livraison > 0", (prod["delai_livraison"] > 0).all())
    _add(r, f, "stock_actuel >= 0", (prod["stock_actuel"] >= 0).all())
    _add(r, f, "aucune valeur manquante", prod.isna().sum().sum() == 0)
    if cats is not None and {"categorie", "id_categorie"} <= set(prod.columns):
        _add(r, "categories", "id unique et noms non vides",
             cats["id_categorie"].is_unique and cats["categorie"].dropna().astype(str).str.strip().ne("").all())
        _add(r, f, "id_categorie connu dans categories.csv",
             prod["id_categorie"].isin(cats["id_categorie"]).all(),
             f"{prod['id_categorie'].nunique()} catégorie(s) référencée(s)")

    # --- mouvements
    f = "mouvements"
    _add(r, f, "produit existant", mvt["reference_produit"].isin(prod["reference"]).all())
    _add(r, f, "type valide", mvt["type"].isin(TYPES).all())
    _add(r, f, "quantite > 0", (mvt["quantite"] > 0).all())
    _add(r, f, "dates dans la période", mvt["date"].between(DATE_MIN, DATE_MAX).all())
    sg = mvt["type"].map({"entree": 1, "retour": 1, "ajustement": 1, "sortie": -1}) * mvt["quantite"]
    somme = sg.groupby(mvt["reference_produit"]).sum().reindex(prod["reference"]).fillna(0)
    ecart = (somme.to_numpy() != prod["stock_actuel"].to_numpy()).sum()
    _add(r, f, "stock_actuel = somme des mouvements", ecart == 0, f"{ecart} produits en écart")
    jr = sg.groupby([mvt["reference_produit"], mvt["date"].dt.normalize()]).sum()
    cum = jr.groupby(level=0).cumsum()
    _add(r, f, "stock jamais négatif (fin de journée)", (cum >= 0).all(), f"minimum = {cum.min()}")

    # --- features
    f = "features_journalieres"
    _add(r, f, "clé (produit, date) unique", not feat.duplicated(["reference_produit", "date"]).any())
    _add(r, f, "cible quantite_vendue sans valeur manquante", feat["quantite_vendue"].notna().all())
    _add(r, f, "produits connus", set(feat["reference_produit"]) <= set(prod["reference"]))
    fs = feat.sort_values(["reference_produit", "date"])
    prev = fs.groupby("reference_produit")["quantite_vendue"].shift(1)
    ok_lag = (fs["lag_1"].fillna(-1) == prev.fillna(-1)).all()
    _add(r, f, "lag_1 = ventes de la veille (pas de fuite)", ok_lag)
    _add(r, f, "valeurs d'historique >= 0", (fs[["moy_mobile_7", "moy_mobile_28", "ecart_type_28"]].fillna(0) >= 0).all().all())

    return pd.DataFrame(r, columns=["fichier", "controle", "ok", "detail"])


def assert_valid(report: pd.DataFrame) -> None:
    echecs = report[~report["ok"]]
    if len(echecs):
        raise ValidationError("Contrôles en échec :\n" + echecs.to_string(index=False))
