"""Lance ingestion -> cleaning -> agrégation -> simulation et écrit les CSV dans data/processed/."""
from data_pipeline.cleaning import clean
from data_pipeline.config import PROCESSED_DIR
from data_pipeline.features import build_features
from data_pipeline.ingestion import load_raw
from data_pipeline.simulation.simulator import run as simulate
from data_pipeline.transformation import daily_demand, monthly_demand, weekly_demand
from data_pipeline.validation import assert_valid, validate_all

PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

print("1/7 Ingestion...")
raw = load_raw()
print("2/7 Nettoyage...")
propre, rapport = clean(raw)
print(rapport.to_string(index=False))
propre.to_csv(PROCESSED_DIR / "transactions_clean.csv", index=False)

print("3/7 Agrégation...")
jour = daily_demand(propre)
jour.to_csv(PROCESSED_DIR / "demande_journaliere.csv", index=False)
weekly_demand(jour).to_csv(PROCESSED_DIR / "demande_hebdomadaire.csv", index=False)
monthly_demand(jour).to_csv(PROCESSED_DIR / "demande_mensuelle.csv", index=False)

print("4/7 Simulation fournisseurs / catégories / stock / réceptions (données synthétiques)...")
fournisseurs, categories, produits, mouvements = simulate(propre, jour)
fournisseurs.to_csv(PROCESSED_DIR / "fournisseurs.csv", index=False)
categories.to_csv(PROCESSED_DIR / "categories.csv", index=False)
produits.to_csv(PROCESSED_DIR / "produits.csv", index=False)
mouvements.to_csv(PROCESSED_DIR / "mouvements.csv", index=False)

print("5/7 Features (produits avec au moins 100 jours de ventes)...")
feats = build_features(jour)
jours_vente = jour.groupby("reference_produit")["quantite_vendue"].apply(lambda s: (s > 0).sum())
eligibles = jours_vente[jours_vente >= 100].index
feats = feats[feats["reference_produit"].isin(eligibles)]
feats.to_csv(PROCESSED_DIR / "features_journalieres.csv", index=False)

print("6/7 Validation des données...")
rapport_val = validate_all({
    "transactions": propre, "jour": jour, "semaine": weekly_demand(jour), "mois": monthly_demand(jour),
    "fournisseurs": fournisseurs, "categories": categories, "produits": produits,
    "mouvements": mouvements, "features": feats,
})
rapport_val.to_csv(PROCESSED_DIR / "validation_report.csv", index=False)
print(f"   {int(rapport_val['ok'].sum())} contrôles réussis sur {len(rapport_val)}")
assert_valid(rapport_val)   # s'arrête avec la liste des échecs

print("7/7 Terminé : fichiers dans", PROCESSED_DIR)
