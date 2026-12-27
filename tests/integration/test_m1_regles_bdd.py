"""Règles métier portées par PostgreSQL, pagination et cohérence des indicateurs.

Complète test_m1_inventory.py : ces tests vérifient la base elle-même (triggers,
contraintes) indépendamment de l'API, ainsi que la cohérence des données réelles
importées (lecture seule). Chaque test est annulé à la fin (voir conftest.py).
"""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

TRIGGERS_ATTENDUS = {"trg_maj_stock", "trg_mouvements_immuables", "trg_produits_date_modif"}


def stock_en_base(db_session, id_produit):
    return float(db_session.execute(
        text("SELECT stock_actuel FROM produits WHERE id = :id"), {"id": id_produit}
    ).scalar_one())


def inserer_mouvement(db_session, id_produit, type_mouvement, quantite):
    return db_session.execute(text("""
        INSERT INTO mouvements (id_produit, type, quantite) VALUES (:p, :t, :q) RETURNING id
    """), {"p": id_produit, "t": type_mouvement, "q": quantite}).scalar_one()


# ---------------------------------------------------------------- Triggers PostgreSQL
def test_les_trois_triggers_sont_presents_et_actifs(db_session):
    lignes = db_session.execute(text("""
        SELECT tgname, tgenabled FROM pg_trigger WHERE NOT tgisinternal
    """)).all()
    etats = {nom: etat for nom, etat in lignes}
    assert TRIGGERS_ATTENDUS <= etats.keys()
    assert all(etats[nom] == "O" for nom in TRIGGERS_ATTENDUS), etats


def test_trigger_maj_stock_hors_api(db_session, produit):
    """Une insertion SQL directe met aussi le stock à jour (le calcul est en base)."""
    inserer_mouvement(db_session, produit["id"], "sortie", 30)
    inserer_mouvement(db_session, produit["id"], "retour", 4)
    inserer_mouvement(db_session, produit["id"], "ajustement", -2)
    assert stock_en_base(db_session, produit["id"]) == 100 - 30 + 4 - 2


def test_stock_negatif_refuse_par_la_base(db_session, produit):
    """Même sans passer par l'API, le CHECK stock_actuel >= 0 bloque la sortie."""
    with pytest.raises(IntegrityError) as erreur:
        with db_session.begin_nested():
            inserer_mouvement(db_session, produit["id"], "sortie", 101)
    assert erreur.value.orig.diag.constraint_name == "produits_stock_actuel_check"
    assert stock_en_base(db_session, produit["id"]) == 100


@pytest.mark.parametrize("requete", [
    "UPDATE mouvements SET quantite = 1 WHERE id = :id",
    "DELETE FROM mouvements WHERE id = :id",
])
def test_mouvements_immuables(db_session, produit, requete):
    id_mouvement = inserer_mouvement(db_session, produit["id"], "entree", 5)
    with pytest.raises(DBAPIError, match="ne peuvent pas être modifiés"):
        with db_session.begin_nested():
            db_session.execute(text(requete), {"id": id_mouvement})
    assert stock_en_base(db_session, produit["id"]) == 105


def test_trigger_date_modification_impose_now(db_session, produit):
    """La date de modification est fixée par la base, pas par le client."""
    db_session.execute(text("""
        UPDATE produits SET date_modification = '2000-01-01' WHERE id = :id
    """), {"id": produit["id"]})
    date_modif, maintenant = db_session.execute(text("""
        SELECT date_modification, NOW()::timestamp FROM produits WHERE id = :id
    """), {"id": produit["id"]}).one()
    assert date_modif.year != 2000
    assert date_modif == maintenant


@pytest.mark.parametrize("type_mouvement, quantite", [
    ("entree", 0), ("sortie", -1), ("retour", 0), ("ajustement", 0), ("vol", 1),
])
def test_contrainte_quantite_et_type_en_base(db_session, produit, type_mouvement, quantite):
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            inserer_mouvement(db_session, produit["id"], type_mouvement, quantite)


def test_ajustement_negatif_superieur_au_stock_refuse_par_api(client, produit):
    r = client.post("/mouvements", json={"id_produit": produit["id"], "type": "ajustement", "quantite": -101})
    assert r.status_code == 400
    assert "Stock insuffisant" in r.json()["detail"]
    assert client.get(f"/produits/{produit['id']}").json()["stock_actuel"] == 100


# ---------------------------------------------------------------- Cohérence des données réelles (lecture seule)
def test_stock_de_chaque_produit_egal_a_la_somme_de_ses_mouvements(db_session):
    """Invariant global : vrai pour la démo comme pour les 1,1 M de mouvements importés."""
    ecarts = db_session.execute(text("""
        SELECT COUNT(*) FROM produits p
        LEFT JOIN (
            SELECT id_produit,
                   SUM(CASE WHEN type = 'sortie' THEN -quantite ELSE quantite END) AS solde
            FROM mouvements GROUP BY id_produit
        ) m ON m.id_produit = p.id
        WHERE p.stock_actuel <> COALESCE(m.solde, 0)
    """)).scalar_one()
    assert ecarts == 0


def test_references_etrangeres_des_donnees_reelles(db_session):
    orphelins = db_session.execute(text("""
        SELECT (SELECT COUNT(*) FROM produits p LEFT JOIN categories c ON c.id = p.id_categorie
                 WHERE p.id_categorie IS NOT NULL AND c.id IS NULL)
             + (SELECT COUNT(*) FROM produits p LEFT JOIN fournisseurs f ON f.id = p.id_fournisseur
                 WHERE p.id_fournisseur IS NOT NULL AND f.id IS NULL)
    """)).scalar_one()
    assert orphelins == 0


# ---------------------------------------------------------------- Indicateurs de stock
def test_resume_coherent_avec_etat_detaille(client):
    lignes = client.get("/stock/etat").json()
    resume = client.get("/stock/resume").json()
    assert resume["nb_produits"] == len(lignes)
    for etat in ("rupture", "critique", "a_commander", "surstock", "normal"):
        assert resume[f"nb_{etat}"] == sum(1 for ligne in lignes if ligne["etat"] == etat), etat
    assert resume["valeur_totale"] == pytest.approx(sum(ligne["valeur_stock"] for ligne in lignes), abs=0.01)


def test_etat_stock_filtre_par_etat(client, produit):
    client.post("/mouvements", json={"id_produit": produit["id"], "type": "sortie", "quantite": 100})
    ruptures = client.get("/stock/etat?etat=rupture").json()
    assert "TEST-001" in [ligne["reference"] for ligne in ruptures]
    assert all(ligne["etat"] == "rupture" for ligne in ruptures)
    assert client.get("/stock/etat?etat=inconnu").status_code == 422


def test_produit_archive_exclu_des_indicateurs(client, produit):
    avant = client.get("/stock/resume").json()["nb_produits"]
    client.post(f"/produits/{produit['id']}/archiver")
    assert client.get("/stock/resume").json()["nb_produits"] == avant - 1
    assert "TEST-001" not in [ligne["reference"] for ligne in client.get("/stock/etat").json()]


# ---------------------------------------------------------------- Pagination et historique
def test_pagination_produits(client):
    page1 = client.get("/produits?limit=5&offset=0").json()
    page2 = client.get("/produits?limit=5&offset=5").json()
    refs1, refs2 = [p["reference"] for p in page1], [p["reference"] for p in page2]
    assert len(refs1) <= 5 and len(refs2) <= 5
    assert refs1 == sorted(refs1)
    assert not set(refs1) & set(refs2)
    assert client.get("/produits?limit=501").status_code == 422
    assert client.get("/produits?offset=-1").status_code == 422


def test_historique_trie_du_plus_recent_au_plus_ancien(client, produit):
    for jour in ("2025-03-01", "2025-01-01", "2025-02-01"):
        client.post("/mouvements", json={
            "id_produit": produit["id"], "type": "sortie", "quantite": 1, "date_mouvement": f"{jour}T08:00:00",
        })
    dates = [m["date_mouvement"] for m in client.get(f"/mouvements?id_produit={produit['id']}").json()]
    assert dates == sorted(dates, reverse=True)
    assert client.get("/mouvements?limit=1001").status_code == 422


def test_obtenir_mouvement(client, produit):
    m = client.post("/mouvements", json={"id_produit": produit["id"], "type": "entree", "quantite": 3}).json()
    r = client.get(f"/mouvements/{m['id']}")
    assert r.status_code == 200
    assert r.json()["quantite"] == 3
    assert client.get("/mouvements/999999999").status_code == 404
