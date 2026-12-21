"""Configuration pytest commune : chemins d'import et fixtures M1 PostgreSQL."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
TESTS_DIR = Path(__file__).resolve().parent

for path in (str(ROOT), str(TESTS_DIR), str(BACKEND_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

from app.database.session import engine, get_db  # noqa: E402
from app.main import app  # noqa: E402

# Empreinte des données réelles (démo + import M2) : identique avant et après la suite.
EMPREINTE_SQL = text("""
    SELECT (SELECT COUNT(*) FROM categories),
           (SELECT COUNT(*) FROM fournisseurs),
           (SELECT COUNT(*) FILTER (WHERE actif) FROM fournisseurs),
           (SELECT COUNT(*) FROM produits),
           (SELECT COUNT(*) FILTER (WHERE archive) FROM produits),
           (SELECT COALESCE(SUM(stock_actuel), 0) FROM produits),
           (SELECT COUNT(*) FROM mouvements),
           (SELECT COALESCE(MAX(id), 0) FROM produits)
""")


def empreinte_base():
    with engine.connect() as connexion:
        return tuple(connexion.execute(EMPREINTE_SQL).one())


@pytest.fixture(scope="session", autouse=True)
def base_reelle_inchangee():
    """Garde-fou : échoue si un test a laissé une trace dans la base réelle."""
    try:
        avant = empreinte_base()
    except Exception:  # base non démarrée : les tests unitaires restent exécutables
        yield None
        return
    yield avant
    apres = empreinte_base()
    assert apres == avant, f"La base réelle a été modifiée par les tests : {avant} -> {apres}"


@pytest.fixture()
def db_session():
    connexion = engine.connect()
    transaction = connexion.begin()
    # Chaque commit() du code devient un SAVEPOINT : tout est annulé à la fin du test
    session = Session(bind=connexion, join_transaction_mode="create_savepoint", autoflush=False)
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connexion.close()


@pytest.fixture()
def client(db_session):
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture()
def produit(client):
    """Un produit neuf, avec un stock initial de 100 unités."""
    reponse = client.post("/produits", json={
        "reference": "TEST-001",
        "designation": "Produit de test",
        "prix_unitaire": 10,
        "stock_securite": 10,
        "point_commande": 30,
        "stock_max": 200,
    })
    assert reponse.status_code == 201, reponse.text
    p = reponse.json()
    r = client.post("/mouvements", json={"id_produit": p["id"], "type": "entree", "quantite": 100})
    assert r.status_code == 201, r.text
    return p
