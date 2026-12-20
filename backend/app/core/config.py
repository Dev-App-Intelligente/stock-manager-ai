"""Configuration de l'application, lue depuis le fichier .env à la racine du projet."""
import os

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
APP_VERSION = "0.1.0"
