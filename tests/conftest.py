"""Configuration pytest commune à tous les modules du dépôt.

Ajoute la racine, ``tests/`` et ``backend/`` au ``sys.path``.

Les fixtures M1 (``db_session``, ``client``, ``produit``) utilisent la vraie base
PostgreSQL (``DATABASE_URL`` du ``.env``), mais chaque test tourne dans une
transaction annulée à la fin : la base n'est jamais modifiée. Les imports M1
sont différés dans les fixtures pour que les tests M2/M3/M4/M5 puissent tourner
sans PostgreSQL démarré.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

# Les tests s'exécutent sans authentification obligatoire, avec une clé de
# signature dédiée. Les tests d'authentification surchargent ces variables.
os.environ["STOCK_REQUIRE_AUTH"] = "false"
os.environ.setdefault("SECRET_KEY", "secret-key-pour-les-tests")

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent

for path in (str(ROOT), str(TESTS_DIR), str(ROOT / "backend")):
    if path not in sys.path:
        sys.path.insert(0, path)

# Empreinte des données réelles importées (M2/M3) : identique avant et après la suite.
EMPREINTE_SQL = """
    SELECT (SELECT COUNT(*) FROM categories),
           (SELECT COUNT(*) FROM fournisseurs),
           (SELECT COUNT(*) FILTER (WHERE actif) FROM fournisseurs),
           (SELECT COUNT(*) FROM produits),
           (SELECT COUNT(*) FILTER (WHERE archive) FROM produits),
           (SELECT COALESCE(SUM(stock_actuel), 0) FROM produits),
           (SELECT COUNT(*) FROM mouvements),
           (SELECT COALESCE(MAX(id), 0) FROM produits)
"""


_M1_DB_OK: bool | None = None


def empreinte_base():
    from sqlalchemy import text

    from app.database.session import engine

    with engine.connect() as connexion:
        return tuple(connexion.execute(text(EMPREINTE_SQL)).one())


def pytest_collection_modifyitems(session, config, items):
    """Ignore proprement les tests M1 si PostgreSQL n'est pas disponible."""
    global _M1_DB_OK
    m1_items = [item for item in items if "test_m1_" in item.nodeid]
    if not m1_items:
        return
    try:
        empreinte_base()
    except Exception as exc:  # pragma: no cover - dépend de l'environnement local
        _M1_DB_OK = False
        marqueur = pytest.mark.skip(reason=f"PostgreSQL M1 indisponible : {exc}")
        for item in m1_items:
            item.add_marker(marqueur)
    else:
        _M1_DB_OK = True


@pytest.fixture(scope="session", autouse=True)
def base_reelle_inchangee():
    """Garde-fou M1 : échoue si un test M1 a laissé une trace dans la base réelle."""
    if _M1_DB_OK is not True:
        yield None
        return

    avant = empreinte_base()
    yield avant
    apres = empreinte_base()
    assert apres == avant, f"La base réelle a été modifiée par les tests : {avant} -> {apres}"


@pytest.fixture()
def db_session():
    from sqlalchemy.orm import Session

    from app.database.session import engine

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
    from fastapi.testclient import TestClient

    from app.database.session import get_db
    from app.main import app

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
