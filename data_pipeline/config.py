"""Chemins et paramètres communs du pipeline."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
SAMPLE_DIR = ROOT / "data" / "sample"

RAW_FILE = RAW_DIR / "online_retail_II.csv"
RANDOM_SEED = 42  # graine fixe pour toute donnée simulée (reproductibilité)

# Types de mouvements autorisés (contrat partagé avec M1)
MOVEMENT_TYPES = ("entree", "sortie", "retour", "ajustement")
