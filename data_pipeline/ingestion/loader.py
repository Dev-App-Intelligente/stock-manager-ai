"""M2.2 : ingestion du fichier brut Online Retail II.

Lit le CSV, vérifie la structure, renomme les colonnes (noms du contrat de
données) et convertit les types. AUCUN nettoyage ici : les lignes sont
conservées telles quelles (le nettoyage est fait en M2.3).
"""
from pathlib import Path

import pandas as pd

from data_pipeline.config import RAW_FILE

# Colonnes du fichier brut -> colonnes internes
COLUMN_MAP = {
    "Invoice": "facture",
    "StockCode": "reference",
    "Description": "designation",
    "Quantity": "quantite",
    "InvoiceDate": "date",
    "Price": "prix_unitaire",
    "Customer ID": "id_client",
    "Country": "pays",
}


class IngestionError(ValueError):
    """Fichier brut invalide (colonne absente, date illisible...)."""


def load_raw(path: Path | str = RAW_FILE) -> pd.DataFrame:
    """Charge le fichier brut et retourne un DataFrame typé."""
    path = Path(path)
    if not path.exists():
        raise IngestionError(f"Fichier introuvable : {path}")

    if path.suffix.lower() in (".xlsx", ".xls"):
        # le fichier Excel original a 2 feuilles (2009-2010 et 2010-2011)
        sheets = pd.read_excel(path, sheet_name=None, dtype={"Invoice": str, "StockCode": str})
        df = pd.concat(sheets.values(), ignore_index=True)
    else:
        df = pd.read_csv(path, dtype={"Invoice": str, "StockCode": str})

    missing = set(COLUMN_MAP) - set(df.columns)
    if missing:
        raise IngestionError(f"Colonnes manquantes : {sorted(missing)}")

    df = df[list(COLUMN_MAP)].rename(columns=COLUMN_MAP)

    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    bad_dates = int(df["date"].isna().sum())
    if bad_dates:
        raise IngestionError(f"{bad_dates} dates illisibles")

    df["quantite"] = pd.to_numeric(df["quantite"], errors="raise").astype("int64")
    df["prix_unitaire"] = pd.to_numeric(df["prix_unitaire"], errors="raise").astype("float64")
    df["reference"] = df["reference"].astype(str).str.strip()
    df["facture"] = df["facture"].astype(str).str.strip()
    df["id_client"] = df["id_client"].astype("Int64")  # entier avec valeurs manquantes
    return df


def summary(df: pd.DataFrame) -> dict:
    """Petit résumé pour vérifier le chargement."""
    return {
        "lignes": len(df),
        "date_min": str(df["date"].min()),
        "date_max": str(df["date"].max()),
        "produits": int(df["reference"].nunique()),
        "valeurs_manquantes": df.isna().sum()[lambda s: s > 0].to_dict(),
    }
