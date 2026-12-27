"""Simulation des données absentes du dataset (SYNTHÉTIQUES, graine fixe).

Produit :
  - fournisseurs.csv : 12 fournisseurs fictifs
  - categories.csv   : identifiants et noms des catégories (contrat d'import M1)
  - produits.csv     : référence, désignation, catégorie, id_categorie,
                       fournisseur, prix, délai, stock
  - mouvements.csv   : sorties et retours RÉELS + entrées (réceptions) SIMULÉES

Simulation du stock (par produit, jour par jour) :
  - stock initial = environ 30 jours de demande moyenne
  - quand le stock passe sous le point de commande (demande moyenne x (délai + 7 j) + sécurité),
    une commande de 45 jours de demande est passée et arrive après le délai du produit
  - si une vente dépasse le stock, une réception urgente est créée le même jour
    (le stock n'est jamais négatif)
  stock_actuel = stock à la dernière date du jeu de données.
"""
import hashlib
import re

import numpy as np
import pandas as pd

from data_pipeline.config import RANDOM_SEED

CATEGORIES = [  # (catégorie, mots-clés) : première correspondance gagne
    ("Noël", r"CHRISTMAS|XMAS|SANTA|ADVENT|REINDEER|SNOWMAN|SNOWFLAKE|TINSEL"),
    ("Bougies et éclairage", r"CANDLE|T-LIGHT|TEALIGHT|LANTERN|LIGHT|LAMP|HOLDER"),
    ("Cuisine et table", r"MUG|CUP|PLATE|BOWL|TEAPOT|CAKE|SPOON|KITCHEN|JAR|TEA |COASTER|APRON|BAKING|NAPKIN|CUTLERY"),
    ("Sacs et rangement", r"BAG|BOX|BASKET|TIN|STORAGE|CASE|TRUNK|CRATE|BOTTLE"),
    ("Jardin et extérieur", r"GARDEN|BIRD|FLOWER|PLANT|WATERING|POT |PARASOL|OUTDOOR"),
    ("Jouets et enfants", r"TOY|DOLL|CHILDREN|KIDS|GAME|PUZZLE|SKITTLE|PLAY|BABY"),
    ("Bijoux et accessoires", r"NECKLACE|BRACELET|EARRING|BEAD|JEWEL|RING|PURSE|SCARF|HAIR"),
    ("Papeterie et fêtes", r"CARD|PAPER|WRAP|NOTEBOOK|PARTY|BALLOON|GIFT|RIBBON|PENCIL|STICKER|BANNER"),
    ("Décoration", r"FRAME|HEART|SIGN|CLOCK|MIRROR|DECORATION|HANGING|WREATH|CUSHION|VINTAGE|DOORMAT|HOOK"),
]
N_SUPPLIERS = 12


def categorize(designation: str) -> str:
    for nom, motif in CATEGORIES:
        if re.search(motif, designation):
            return nom
    return "Divers"


def make_suppliers() -> pd.DataFrame:
    rng = np.random.default_rng(RANDOM_SEED)
    delais = rng.integers(3, 22, size=N_SUPPLIERS)
    return pd.DataFrame({
        "id": range(1, N_SUPPLIERS + 1),
        "nom": [f"Fournisseur {chr(64 + i)} (fictif)" for i in range(1, N_SUPPLIERS + 1)],
        "contact": [f"contact{i}@fournisseur-fictif.example" for i in range(1, N_SUPPLIERS + 1)],
        "delai_moyen": delais.astype(int),
    })


def category_names() -> list[str]:
    """Noms des catégories dans l'ordre d'identification (contrat d'import)."""
    return [nom for nom, _ in CATEGORIES] + ["Divers"]


def make_categories() -> pd.DataFrame:
    """Fichier ``categories.csv`` du contrat d'import (id_categorie, categorie)."""
    return pd.DataFrame(
        {"id_categorie": range(1, len(category_names()) + 1), "categorie": category_names()}
    )


def _stable_int(text: str) -> int:
    return int(hashlib.md5(text.encode()).hexdigest(), 16)


def make_products(clean_df: pd.DataFrame, suppliers: pd.DataFrame) -> pd.DataFrame:
    p = clean_df[clean_df["type"] == "sortie"].groupby("reference").agg(
        designation=("designation", "first"), prix_unitaire=("prix_unitaire", "median")
    ).reset_index()
    p["categorie"] = p["designation"].map(categorize)
    cats = category_names()
    # identifiant de catégorie stable, aligné sur categories.csv émis par make_categories()
    p["id_categorie"] = p["categorie"].map({name: index + 1 for index, name in enumerate(cats)})
    # chaque catégorie travaille avec 2 fournisseurs
    sup_ids = suppliers["id"].tolist()
    cat_sup = {c: [sup_ids[(2 * i) % N_SUPPLIERS], sup_ids[(2 * i + 1) % N_SUPPLIERS]] for i, c in enumerate(cats)}
    p["id_fournisseur"] = [cat_sup[c][_stable_int(r) % 2] for r, c in zip(p["reference"], p["categorie"], strict=False)]
    delai = suppliers.set_index("id")["delai_moyen"]
    jitter = np.array([(_stable_int(r + "d") % 7) - 3 for r in p["reference"]])  # -3..+3
    p["delai_livraison"] = np.maximum(1, p["id_fournisseur"].map(delai).to_numpy() + jitter).astype(int)
    p["unite"] = "piece"
    p["prix_unitaire"] = p["prix_unitaire"].round(2)
    return p


def simulate_stock(daily: pd.DataFrame, products: pd.DataFrame):
    """Retourne (entrées simulées, stock final par produit)."""
    lead = products.set_index("reference")["delai_livraison"].to_dict()
    entrees, finals = [], {}
    for ref, sub in daily.groupby("reference_produit", sort=False):
        dates = sub["date"].to_numpy()
        net = (sub["quantite_vendue"] - sub["quantite_retournee"]).to_numpy()
        n = len(net)
        # les jours aberrants (commandes géantes) sont ignorés pour dimensionner le stock
        ventes = sub["quantite_vendue"].where(~sub["jour_aberrant"], 0)
        pos = ventes[ventes > 0]
        cap = pos.quantile(0.95) if len(pos) else 1.0
        vclip = ventes.clip(upper=cap)           # ignore les pics extrêmes
        avg = max(float(vclip.mean()), 0.1)
        sd = float(vclip.std()) if n > 1 else 0.0
        L = int(lead[ref])
        rop = avg * (L + 7) + 1.65 * sd * np.sqrt(L + 7)   # point de commande avec sécurité
        qty_cmd = max(1, int(np.ceil(max(avg * 45, 2 * cap))))
        stock = int(np.ceil(avg * 30))
        entrees.append((ref, dates[0], stock, "Stock initial simulé"))
        arrivals = {}
        on_order = False
        for i in range(n):
            if i in arrivals:
                q = arrivals.pop(i)
                stock += q
                entrees.append((ref, dates[i], q, "Réception simulée"))
                on_order = False
            stock -= int(net[i])
            if stock < 0:  # réception urgente pour ne pas passer en négatif
                q = -stock
                stock = 0
                entrees.append((ref, dates[i], q, "Réception urgente simulée"))
            if not on_order and stock <= rop and i + L < n:
                arrivals[i + L] = qty_cmd
                on_order = True
        finals[ref] = stock
    ent = pd.DataFrame(entrees, columns=["reference_produit", "date", "quantite", "commentaire"])
    ent["type"] = "entree"
    return ent, pd.Series(finals, name="stock_actuel")


def make_movements(clean_df: pd.DataFrame, entrees: pd.DataFrame) -> pd.DataFrame:
    real = clean_df[["reference", "type", "quantite", "date", "facture"]].rename(
        columns={"reference": "reference_produit", "facture": "commentaire"})
    real["commentaire"] = "Facture " + real["commentaire"].astype(str)
    cols = ["reference_produit", "type", "quantite", "date", "commentaire"]
    out = pd.concat([real[cols], entrees[cols]], ignore_index=True)
    return out.sort_values(["date", "reference_produit"], kind="stable").reset_index(drop=True)


def run(clean_df: pd.DataFrame, daily: pd.DataFrame):
    suppliers = make_suppliers()
    categories = make_categories()
    products = make_products(clean_df, suppliers)
    products = products[products["reference"].isin(daily["reference_produit"].unique())].reset_index(drop=True)
    entrees, finals = simulate_stock(daily, products)
    products["stock_actuel"] = products["reference"].map(finals).astype(int)
    movements = make_movements(clean_df[clean_df["reference"].isin(products["reference"])], entrees)
    products = products[["reference", "designation", "categorie", "id_categorie", "id_fournisseur",
                         "prix_unitaire", "unite", "delai_livraison", "stock_actuel"]]
    return suppliers, categories, products, movements
