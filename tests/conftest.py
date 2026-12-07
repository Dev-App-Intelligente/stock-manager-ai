"""Configuration commune des tests.

Les tests utilisent la vraie base PostgreSQL (DATABASE_URL du .env), mais chaque test
tourne dans une transaction annulée à la fin : la base n'est jamais modifiée.
"""
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.database.session import engine, get_db  # noqa: E402
from app.main import app  # noqa: E402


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
