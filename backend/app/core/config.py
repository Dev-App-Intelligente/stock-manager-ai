"""Configuration de l'application, lue depuis le fichier .env à la racine du projet."""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()  # cherche le fichier .env en remontant les dossiers

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://stock_user:change_moi@localhost:5433/stock_db",
)
# On impose le pilote psycopg2 (SQLAlchemy 2.1 choisit psycopg 3 par défaut)
if DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg2://", 1)

APP_TITLE = "Assistant intelligent de gestion des stocks - API"
APP_VERSION = "0.2.0"

PROJECT_ROOT = Path(__file__).resolve().parents[3]

# Artefacts M3 (modèles joblib) et résultats d'évaluation
FORECAST_ARTIFACTS_DIR = Path(
    os.getenv("FORECAST_ARTIFACTS_DIR", str(PROJECT_ROOT / "artifacts" / "forecasting"))
)
FORECAST_RESULTS_DIR = Path(
    os.getenv("FORECAST_RESULTS_DIR", str(PROJECT_ROOT / "results" / "forecasting"))
)
FORECAST_METRICS_FILE = Path(
    os.getenv("FORECAST_METRICS_FILE", str(PROJECT_ROOT / "results" / "metrics.csv"))
)
