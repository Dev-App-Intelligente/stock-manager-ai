"""Tests métier du module M1 (tâche M1.8).

Lancement depuis la racine du projet :  pytest -v
"""


# ---------------------------------------------------------------- Système
def test_health(client):
    assert client.get("/health").json() == {
        "status": "ok",
        "database": "ok",
        "modules": ["M1", "M3", "M4"],
    }


# ---------------------------------------------------------------- Produits (M1.3)
def test_creer_produit_stock_initial_a_zero(client):
    r = client.post("/produits", json={"reference": "NEW-1", "designation": "Nouveau"})
    assert r.status_code == 201
    assert r.json()["stock_actuel"] == 0
    assert r.json()["archive"] is False


def test_reference_en_double_refusee(client, produit):
    r = client.post("/produits", json={"reference": "TEST-001", "designation": "Doublon"})
    assert r.status_code == 400
    assert "existe déjà" in r.json()["detail"]


def test_stock_max_inferieur_au_point_commande_refuse(client):
    r = client.post("/produits", json={
        "reference": "BAD-1", "designation": "x", "point_commande": 50, "stock_max": 10,
    })
    assert r.status_code == 422


def test_modifier_produit(client, produit):
    r = client.put(f"/produits/{produit['id']}", json={"prix_unitaire": 12.5})
    assert r.status_code == 200
    assert r.json()["prix_unitaire"] == 12.5
    assert r.json()["designation"] == "Produit de test"  # champ non envoyé = inchangé


def test_modifier_un_seuil_le_marque_comme_manuel(client):
    p = client.post("/produits", json={"reference": "S-1", "designation": "x"}).json()
    assert p["seuils_manuels"] is False
    r = client.put(f"/produits/{p['id']}", json={"stock_securite": 5})
    assert r.json()["seuils_manuels"] is True


def test_modification_seuils_incoherents_refusee(client, produit):
    r = client.put(f"/produits/{produit['id']}", json={"stock_max": 5})  # < point_commande (30)
    assert r.status_code == 400


def test_produit_introuvable(client):
    assert client.get("/produits/999999").status_code == 404


def test_archiver_produit_le_retire_de_la_liste(client, produit):
    assert client.post(f"/produits/{produit['id']}/archiver").json()["archive"] is True
    # Filtre sur la référence : la liste est paginée (100 par défaut) et la base
    # contient des milliers de produits importés, TEST-001 n'est pas en 1re page.
    refs = [p["reference"] for p in client.get("/produits?recherche=TEST-001").json()]
    assert "TEST-001" not in refs
    refs_avec_archives = [
        p["reference"] for p in client.get("/produits?recherche=TEST-001&inclure_archives=true").json()
    ]
    assert "TEST-001" in refs_avec_archives


def test_produit_archive_non_modifiable_puis_restaure(client, produit):
    client.post(f"/produits/{produit['id']}/archiver")
    assert client.put(f"/produits/{produit['id']}", json={"prix_unitaire": 1}).status_code == 400
    assert client.post(f"/produits/{produit['id']}/restaurer").json()["archive"] is False


def test_recherche_produit(client, produit):
    r = client.get("/produits?recherche=de test")
    assert [p["reference"] for p in r.json()] == ["TEST-001"]


# ---------------------------------------------------------------- Mouvements et stock (M1.5, M1.6)
def test_entree_augmente_le_stock(client, produit):
    r = client.post("/mouvements", json={"id_produit": produit["id"], "type": "entree", "quantite": 50})
    assert r.status_code == 201
    assert r.json()["stock_produit_apres"] == 150


def test_sortie_diminue_le_stock(client, produit):
    r = client.post("/mouvements", json={"id_produit": produit["id"], "type": "sortie", "quantite": 40})
    assert r.json()["stock_produit_apres"] == 60
    assert client.get(f"/produits/{produit['id']}").json()["stock_actuel"] == 60


def test_retour_augmente_le_stock(client, produit):
    r = client.post("/mouvements", json={"id_produit": produit["id"], "type": "retour", "quantite": 5})
    assert r.json()["stock_produit_apres"] == 105


def test_ajustement_negatif_et_positif(client, produit):
    r = client.post("/mouvements", json={"id_produit": produit["id"], "type": "ajustement", "quantite": -3})
    assert r.json()["stock_produit_apres"] == 97
    r = client.post("/mouvements", json={"id_produit": produit["id"], "type": "ajustement", "quantite": 2})
    assert r.json()["stock_produit_apres"] == 99


def test_sortie_superieure_au_stock_refusee(client, produit):
    r = client.post("/mouvements", json={"id_produit": produit["id"], "type": "sortie", "quantite": 101})
    assert r.status_code == 400
    assert "Stock insuffisant" in r.json()["detail"]
    assert client.get(f"/produits/{produit['id']}").json()["stock_actuel"] == 100  # inchangé


def test_quantite_negative_refusee_pour_une_sortie(client, produit):
    r = client.post("/mouvements", json={"id_produit": produit["id"], "type": "sortie", "quantite": -5})
    assert r.status_code == 422


def test_ajustement_a_zero_refuse(client, produit):
    r = client.post("/mouvements", json={"id_produit": produit["id"], "type": "ajustement", "quantite": 0})
    assert r.status_code == 422


def test_type_inconnu_refuse(client, produit):
    r = client.post("/mouvements", json={"id_produit": produit["id"], "type": "vol", "quantite": 1})
    assert r.status_code == 422


def test_mouvement_date_future_refuse(client, produit):
    r = client.post("/mouvements", json={
        "id_produit": produit["id"], "type": "entree", "quantite": 1, "date_mouvement": "2999-01-01T00:00:00",
    })
    assert r.status_code == 422


def test_mouvement_sur_produit_inexistant(client):
    r = client.post("/mouvements", json={"id_produit": 999999, "type": "entree", "quantite": 1})
    assert r.status_code == 404


def test_mouvement_sur_produit_archive_refuse(client, produit):
    client.post(f"/produits/{produit['id']}/archiver")
    r = client.post("/mouvements", json={"id_produit": produit["id"], "type": "entree", "quantite": 1})
    assert r.status_code == 400


def test_historique_filtre_par_produit_et_type(client, produit):
    client.post("/mouvements", json={"id_produit": produit["id"], "type": "sortie", "quantite": 10})
    client.post("/mouvements", json={"id_produit": produit["id"], "type": "sortie", "quantite": 5})
    tous = client.get(f"/mouvements?id_produit={produit['id']}").json()
    sorties = client.get(f"/mouvements?id_produit={produit['id']}&type=sortie").json()
    assert len(tous) == 3  # entrée initiale + 2 sorties
    assert len(sorties) == 2
    assert all(m["reference_produit"] == "TEST-001" for m in tous)


def test_historique_filtre_par_periode(client, produit):
    client.post("/mouvements", json={
        "id_produit": produit["id"], "type": "sortie", "quantite": 1, "date_mouvement": "2025-01-15T10:00:00",
    })
    r = client.get(f"/mouvements?id_produit={produit['id']}&date_debut=2025-01-01&date_fin=2025-01-31")
    assert len(r.json()) == 1


# ---------------------------------------------------------------- État du stock
def test_etat_stock_selon_les_seuils(client, produit):
    def etat():
        lignes = client.get("/stock/etat").json()
        return next(l["etat"] for l in lignes if l["reference"] == "TEST-001")

    assert etat() == "normal"          # 100 : entre 30 et 200
    client.post("/mouvements", json={"id_produit": produit["id"], "type": "sortie", "quantite": 75})
    assert etat() == "a_commander"     # 25 <= point de commande (30)
    client.post("/mouvements", json={"id_produit": produit["id"], "type": "sortie", "quantite": 20})
    assert etat() == "critique"        # 5 <= stock de sécurité (10)
    client.post("/mouvements", json={"id_produit": produit["id"], "type": "sortie", "quantite": 5})
    assert etat() == "rupture"         # 0
    client.post("/mouvements", json={"id_produit": produit["id"], "type": "entree", "quantite": 250})
    assert etat() == "surstock"        # 250 > stock max (200)


def test_resume_stock(client, produit):
    r = client.get("/stock/resume").json()
    assert r["nb_produits"] >= 1
    assert r["valeur_totale"] >= 1000  # 100 unités x 10


# ---------------------------------------------------------------- Catégories et fournisseurs (M1.4)
def test_crud_categorie(client):
    c = client.post("/categories", json={"nom": "Catégorie test"}).json()
    assert client.put(f"/categories/{c['id']}", json={"description": "desc"}).json()["description"] == "desc"
    assert client.post("/categories", json={"nom": "Catégorie test"}).status_code == 400
    assert client.delete(f"/categories/{c['id']}").status_code == 204
    assert client.get(f"/categories/{c['id']}").status_code == 404


def test_supprimer_categorie_garde_les_produits(client):
    c = client.post("/categories", json={"nom": "Temporaire"}).json()
    p = client.post("/produits", json={"reference": "CAT-1", "designation": "x", "id_categorie": c["id"]}).json()
    assert p["nom_categorie"] == "Temporaire"
    client.delete(f"/categories/{c['id']}")
    assert client.get(f"/produits/{p['id']}").json()["id_categorie"] is None


def test_crud_fournisseur(client):
    f = client.post("/fournisseurs", json={"nom": "Fournisseur test", "delai_moyen": 12}).json()
    assert f["actif"] is True
    assert client.put(f"/fournisseurs/{f['id']}", json={"delai_moyen": 8}).json()["delai_moyen"] == 8
    assert client.delete(f"/fournisseurs/{f['id']}").json()["actif"] is False
    noms = [x["nom"] for x in client.get("/fournisseurs").json()]
    assert "Fournisseur test" not in noms


def test_produit_avec_fournisseur_inexistant_refuse(client):
    r = client.post("/produits", json={"reference": "F-1", "designation": "x", "id_fournisseur": 999999})
    assert r.status_code == 400
    assert "fournisseur" in r.json()["detail"].lower()
