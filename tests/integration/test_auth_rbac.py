"""Tests d'authentification et de permissions par role (M1 / M5)."""

from __future__ import annotations

from app.core.security import create_token, hash_password
from app.models.inventory import Utilisateur


def _creer_utilisateurs(db_session):
    users = {
        "admin": Utilisateur(
            nom="Admin Test",
            email="admin-rbac@test.local",
            mot_de_passe_hache=hash_password("AdminPass123!"),
            role="admin",
            actif=True,
        ),
        "gestionnaire_stock": Utilisateur(
            nom="Gestion Test",
            email="gestion-rbac@test.local",
            mot_de_passe_hache=hash_password("GestionPass123!"),
            role="gestionnaire_stock",
            actif=True,
        ),
        "responsable_achats": Utilisateur(
            nom="Achats Test",
            email="achats-rbac@test.local",
            mot_de_passe_hache=hash_password("AchatsPass123!"),
            role="responsable_achats",
            actif=True,
        ),
        "direction": Utilisateur(
            nom="Direction Test",
            email="direction-rbac@test.local",
            mot_de_passe_hache=hash_password("DirectionPass123!"),
            role="direction",
            actif=True,
        ),
    }
    db_session.add_all(users.values())
    db_session.flush()
    tokens = {
        role: {"Authorization": f"Bearer {create_token(user.id, user.email, user.role)}"}
        for role, user in users.items()
    }
    return users, tokens


def test_login_and_protected_routes_require_token(client, db_session, monkeypatch):
    monkeypatch.setenv("STOCK_REQUIRE_AUTH", "true")
    users, tokens = _creer_utilisateurs(db_session)

    assert client.get("/health").status_code == 200
    assert client.get("/produits").status_code == 401
    assert client.get("/produits", headers={"Authorization": "Bearer invalide"}).status_code == 401

    bad = client.post(
        "/auth/login",
        json={"email": users["admin"].email, "password": "mauvais"},
    )
    assert bad.status_code == 401
    good = client.post(
        "/auth/login",
        json={"email": users["admin"].email, "password": "AdminPass123!"},
    )
    assert good.status_code == 200
    payload = good.json()
    assert payload["user"]["role"] == "admin"
    me = client.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {payload['access_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["email"] == users["admin"].email
    assert client.get("/produits", headers=tokens["direction"]).status_code == 200


def test_rbac_permissions_and_audit_identity(client, db_session, monkeypatch):
    monkeypatch.setenv("STOCK_REQUIRE_AUTH", "true")
    users, tokens = _creer_utilisateurs(db_session)

    # Produits : ecriture reservee a admin/gestionnaire.
    assert client.post(
        "/produits",
        headers=tokens["direction"],
        json={"reference": "RBAC-1", "designation": "Produit RBAC"},
    ).status_code == 403
    assert client.post(
        "/produits",
        headers=tokens["responsable_achats"],
        json={"reference": "RBAC-1", "designation": "Produit RBAC"},
    ).status_code == 403
    created = client.post(
        "/produits",
        headers=tokens["gestionnaire_stock"],
        json={"reference": "RBAC-1", "designation": "Produit RBAC"},
    )
    assert created.status_code == 201
    product_id = created.json()["id"]

    # Mouvements : role autorise, utilisateur impose par le jeton (pas le corps).
    assert client.post(
        "/mouvements",
        headers=tokens["direction"],
        json={"id_produit": product_id, "type": "entree", "quantite": 1},
    ).status_code == 403
    movement = client.post(
        "/mouvements",
        headers=tokens["gestionnaire_stock"],
        json={
            "id_produit": product_id,
            "type": "entree",
            "quantite": 5,
            "id_utilisateur": users["admin"].id,
        },
    )
    assert movement.status_code == 201
    assert movement.json()["id_utilisateur"] == users["gestionnaire_stock"].id

    # Referentiels : direction interdite, responsable achats autorise.
    assert client.post(
        "/categories",
        headers=tokens["direction"],
        json={"nom": "Categorie RBAC"},
    ).status_code == 403
    assert client.post(
        "/categories",
        headers=tokens["responsable_achats"],
        json={"nom": "Categorie RBAC"},
    ).status_code == 201

    # Utilisateurs : admin uniquement.
    assert client.get("/utilisateurs", headers=tokens["gestionnaire_stock"]).status_code == 403
    assert client.get("/utilisateurs", headers=tokens["direction"]).status_code == 403
    assert client.get("/utilisateurs", headers=tokens["admin"]).status_code == 200

    # Journal : lecture admin/direction ; ecriture authentifiee avec identite du jeton.
    assert client.get("/journal", headers=tokens["gestionnaire_stock"]).status_code == 403
    assert client.get("/journal", headers=tokens["direction"]).status_code == 200
    assert client.post(
        "/journal",
        json={"action": "TEST", "entite": "test"},
    ).status_code == 401
    entry = client.post(
        "/journal",
        headers=tokens["direction"],
        json={
            "action": "CONSULTATION_TEST",
            "entite": "test",
            "id_utilisateur": users["admin"].id,
        },
    )
    assert entry.status_code == 201
    assert entry.json()["id_utilisateur"] == users["direction"].id


def test_rbac_retrain_endpoints_admin_only(client, db_session, monkeypatch):
    from app.services import ml_retrain_service

    monkeypatch.setenv("STOCK_REQUIRE_AUTH", "true")
    users, tokens = _creer_utilisateurs(db_session)
    started = []
    monkeypatch.setattr(
        ml_retrain_service,
        "start_retrain",
        lambda **kwargs: started.append(kwargs)
        or {"status": "running", "run_name": "app-retrain-test"},
    )
    monkeypatch.setattr(
        ml_retrain_service,
        "get_status",
        lambda **kwargs: {"enabled": True, "status": "never"},
    )

    assert client.post("/api/forecasts/retrain").status_code == 401
    assert client.post("/api/forecasts/retrain", headers=tokens["direction"]).status_code == 403
    assert (
        client.post("/api/forecasts/retrain", headers=tokens["gestionnaire_stock"]).status_code
        == 403
    )
    response = client.post("/api/forecasts/retrain", headers=tokens["admin"])
    assert response.status_code == 202
    assert response.json()["run_name"] == "app-retrain-test"
    assert started[0]["user_id"] == users["admin"].id

    assert client.get("/api/forecasts/retrain/status").status_code == 401
    assert (
        client.get("/api/forecasts/retrain/status", headers=tokens["direction"]).status_code
        == 403
    )
    status_response = client.get("/api/forecasts/retrain/status", headers=tokens["admin"])
    assert status_response.status_code == 200
    assert status_response.json()["status"] == "never"
