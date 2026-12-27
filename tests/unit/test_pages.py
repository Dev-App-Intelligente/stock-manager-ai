"""Tests des pages Streamlit avec un client API simulé (aucun service démarré)."""

from pathlib import Path
from unittest.mock import patch

from services.api_client import ApiError
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
HOME = str(ROOT / "frontend" / "Home.py")
PRODUITS = str(ROOT / "frontend" / "pages" / "1_Produits.py")
STOCKS = str(ROOT / "frontend" / "pages" / "2_Stocks.py")
PREVISIONS = str(ROOT / "frontend" / "pages" / "3_Previsions.py")
ALERTES = str(ROOT / "frontend" / "pages" / "4_Alertes.py")
RECOMMANDATIONS = str(ROOT / "frontend" / "pages" / "5_Recommandations.py")
MOUVEMENTS = str(ROOT / "frontend" / "pages" / "6_Mouvements.py")
REFERENTIELS = str(ROOT / "frontend" / "pages" / "7_Referentiels.py")
PARAMETRES = str(ROOT / "frontend" / "pages" / "8_Parametres.py")
ADMINISTRATION = str(ROOT / "frontend" / "pages" / "9_Administration.py")

STOCK_ROWS = [
    {
        "reference": "10002",
        "designation": "Bougie luminaire",
        "stock_actuel": 4,
        "etat": "critique",
    },
    {
        "reference": "10002R",
        "designation": "Bougie luminaire rouge",
        "stock_actuel": 80,
        "etat": "normal",
    },
]
MOVEMENT_ROWS = [
    {
        "reference_produit": "10002",
        "type": "sortie",
        "quantite": 3,
        "date_mouvement": "2026-12-18T10:00:00",
    }
]
SUMMARY = {
    "nb_produits": 5,
    "nb_rupture": 1,
    "nb_critique": 2,
    "nb_a_commander": 3,
    "valeur_totale": 12345,
}
ALERT = {
    "id": "AL-1",
    "product_reference": "10002",
    "product_name": "Bougie luminaire",
    "type": "RUPTURE",
    "level": "CRITIQUE",
    "priority_score": 90,
    "status": "NOUVELLE",
    "message": "Rupture imminente",
    "justification": "Stock sous le seuil",
    "metrics": {"stock_actuel": 4},
}
RECOMMENDATION = {
    "id": "R-1",
    "product_reference": "10002",
    "product_name": "Bougie luminaire",
    "supplier_name": "Fournisseur A",
    "recommended_quantity": 12,
    "order_date": "2026-12-20",
    "urgency": "HAUTE",
    "estimated_cost": 120.5,
    "status": "PROPOSEE",
    "justification": "Stock insuffisant",
    "explanation": {"stock_actuel": 4},
}


def run_page(path):
    at = AppTest.from_file(path, default_timeout=15)
    at.run()
    assert not at.exception, [item.message for item in at.exception]
    return at


def button(at, label):
    return next(item for item in at.button if item.label == label)


def by_key(widgets, key):
    return next(item for item in widgets if getattr(item, "key", None) == key)


def test_home_displays_api_data():
    with (
        patch("services.api_client.get_health", return_value={"status": "ok"}),
        patch("services.api_client.get_stock_summary", return_value=SUMMARY),
        patch("services.api_client.get_stock_state", return_value=STOCK_ROWS),
        patch("services.api_client.get_recent_movements", return_value=MOVEMENT_ROWS),
    ):
        at = run_page(HOME)

    assert not at.error
    metrics = {metric.label: metric.value for metric in at.metric}
    assert metrics["Produits actifs"] == "5"
    assert metrics["Alertes à traiter"] == "6"
    assert metrics["Valeur du stock"] == "12,345"
    assert metrics["À réapprovisionner"] == "3"


def test_home_reports_api_error_without_fake_data():
    with patch("services.api_client.get_health", side_effect=ApiError("API (503) : indisponible")):
        at = run_page(HOME)

    assert any("indisponible" in item.value for item in at.error)
    assert not at.metric


def test_home_search_without_match_shows_empty_message():
    with (
        patch("services.api_client.get_health", return_value={"status": "ok"}),
        patch("services.api_client.get_stock_summary", return_value=SUMMARY),
        patch("services.api_client.get_stock_state", return_value=STOCK_ROWS),
        patch("services.api_client.get_recent_movements", return_value=[]),
    ):
        at = AppTest.from_file(HOME, default_timeout=15)
        at.run()
        at.text_input[0].input("introuvable").run()

    assert not at.exception
    assert any("Aucun produit" in item.value for item in at.info)


def test_produits_displays_products():
    products = [{"reference": "10002", "designation": "Bougie luminaire"}]
    with patch("services.api_client.get_products", return_value=products):
        at = run_page(PRODUITS)

    assert len(at.dataframe) == 1
    assert list(at.dataframe[0].value["reference"]) == ["10002"]


def test_produits_shows_api_error():
    with patch("services.api_client.get_products", side_effect=ApiError("API (500) : erreur")):
        at = run_page(PRODUITS)

    assert any("erreur" in item.value for item in at.error)
    assert not at.dataframe


def test_stocks_filters_state():
    with patch("services.api_client.get_stock_state", return_value=STOCK_ROWS):
        at = AppTest.from_file(STOCKS, default_timeout=15)
        at.run()
        at.multiselect[0].set_value(["critique"]).run()

    assert not at.exception
    assert list(at.dataframe[0].value["reference"]) == ["10002"]


RETRAIN_DISABLED = {
    "enabled": False,
    "reason": "ML_RETRAIN_ENABLED=false",
    "status": "never",
    "max_products": 5,
}


def test_previsions_reports_unimplemented_m3_route():
    with (
        patch(
            "services.api_client.generate_forecasts",
            side_effect=ApiError("API (501) : Not implemented"),
        ),
        patch("services.api_client.get_ml_retrain_status", return_value=RETRAIN_DISABLED),
    ):
        at = AppTest.from_file(PREVISIONS, default_timeout=15)
        at.run()
        button(at, "Afficher la prévision").click().run()

    assert not at.exception
    assert any("501" in item.value for item in at.error)


def test_previsions_displays_forecast_when_m3_available():
    response = {
        "forecasts": [
            {
                "id_produit": "10002",
                "modele": "Holt-Winters",
                "points": [
                    {
                        "date_prevue": "2026-12-21",
                        "quantite_prevue": 8.5,
                        "borne_inf": 6.0,
                        "borne_sup": 11.0,
                    }
                ],
            }
        ],
        "errors": [],
    }
    with (
        patch("services.api_client.generate_forecasts", return_value=response),
        patch("services.api_client.get_ml_retrain_status", return_value=RETRAIN_DISABLED),
    ):
        at = AppTest.from_file(PREVISIONS, default_timeout=15)
        at.run()
        button(at, "Afficher la prévision").click().run()

    assert not at.exception
    assert any("Holt-Winters" in item.value for item in at.caption)
    assert len(at.dataframe) == 1


def test_previsions_admin_can_trigger_retrain():
    status = {
        "enabled": True,
        "reason": None,
        "status": "never",
        "max_products": 5,
        "run_name": None,
        "mlflow_url": "https://mlflow.naoufalelouahabi.com",
    }
    with (
        patch("services.api_client.get_ml_retrain_status", return_value=status),
        patch(
            "services.api_client.start_ml_retrain",
            return_value={"run_name": "app-retrain-test", "status": "running"},
        ) as start_retrain,
    ):
        at = AppTest.from_file(PREVISIONS, default_timeout=15)
        at.run()
        button(at, "Lancer un réentraînement M3").click().run()

    assert not at.exception
    start_retrain.assert_called_once_with()
    assert any("Réentraînement lancé" in item.value for item in at.success)


def test_previsions_retrain_running_shows_refresh_action():
    status = {
        "enabled": True,
        "reason": None,
        "status": "running",
        "max_products": 5,
        "run_name": "app-retrain-test",
        "started_at": "2026-12-27T20:00:00",
        "elapsed_seconds": 42.0,
        "mlflow_url": "https://mlflow.naoufalelouahabi.com",
    }
    with patch("services.api_client.get_ml_retrain_status", return_value=status):
        at = AppTest.from_file(PREVISIONS, default_timeout=15)
        at.run()

    assert not at.exception
    assert any("en cours" in item.value for item in at.info)
    assert any(item.label == "Actualiser l'état" for item in at.button)


def test_alertes_displays_alerts_without_demo_warning():
    with patch("services.api_client.get_m4_alerts", return_value=[ALERT]):
        at = run_page(ALERTES)

    assert not any("démonstration" in item.value for item in at.warning if hasattr(item, "value"))
    assert len(at.dataframe) == 1
    assert any(metric.label == "Critiques" and metric.value == "1" for metric in at.metric)


def test_alertes_shows_api_error():
    with patch("services.api_client.get_m4_alerts", side_effect=ApiError("API M4 (503) : arrêté")):
        at = run_page(ALERTES)

    assert any("arrêté" in item.value for item in at.error)


def test_alertes_marks_alert_as_seen():
    with (
        patch("services.api_client.get_m4_alerts", return_value=[ALERT]),
        patch("services.api_client.update_m4_alert_status", return_value={}) as update_status,
    ):
        at = AppTest.from_file(ALERTES, default_timeout=15)
        at.run()
        button(at, "Marquer comme vue").click().run()

    assert not at.exception
    update_status.assert_called_once_with("AL-1", "VUE", None)


def test_recommandations_displays_recommendation_and_export():
    with (
        patch("services.api_client.get_m4_recommendations", return_value=[RECOMMENDATION]),
        patch("services.api_client.get_m4_recommendations_csv", return_value=b"a,b\n1,2\n"),
    ):
        at = run_page(RECOMMANDATIONS)

    assert not any("démonstration" in item.value for item in at.warning if hasattr(item, "value"))
    assert any(metric.label == "Propositions" and metric.value == "1" for metric in at.metric)
    assert len(at.dataframe) == 1
    assert len(at.download_button) == 1


def test_recommandations_handles_unavailable_export():
    with (
        patch("services.api_client.get_m4_recommendations", return_value=[]),
        patch(
            "services.api_client.get_m4_recommendations_csv",
            side_effect=ApiError("API M4 (503) : export indisponible"),
        ),
    ):
        at = run_page(RECOMMANDATIONS)

    assert any("Aucune recommandation" in item.value for item in at.info)
    assert any("Export indisponible" in item.value for item in at.caption)


def test_recommandations_validates_and_rejects():
    with (
        patch("services.api_client.get_m4_recommendations", return_value=[RECOMMENDATION]),
        patch("services.api_client.get_m4_recommendations_csv", return_value=b"csv"),
        patch("services.api_client.validate_m4_recommendation", return_value={}) as validate,
    ):
        at = AppTest.from_file(RECOMMANDATIONS, default_timeout=15)
        at.run()
        button(at, "Valider la commande").click().run()

    assert not at.exception
    validate.assert_called_once()
    args, kwargs = validate.call_args
    assert args == ("R-1",)
    assert kwargs["quantity"] == 12.0
    assert kwargs["order_date"] == "2026-12-20"
    assert kwargs["comment"] is None

    with (
        patch("services.api_client.get_m4_recommendations", return_value=[RECOMMENDATION]),
        patch("services.api_client.get_m4_recommendations_csv", return_value=b"csv"),
        patch("services.api_client.reject_m4_recommendation", return_value={}) as reject,
    ):
        at = AppTest.from_file(RECOMMANDATIONS, default_timeout=15)
        at.run()
        next(item for item in at.text_input if item.label == "Motif").input("Doublon")
        button(at, "Rejeter").click().run()

    assert not at.exception
    reject.assert_called_once_with("R-1", "Doublon")


MOUVEMENT_PRODUCTS = [
    {
        "id": 1,
        "reference": "REF-1",
        "designation": "Produit test",
        "stock_actuel": 10,
        "prix_unitaire": 5,
        "archive": False,
    }
]
MOUVEMENT_ROWS = [
    {
        "id": 9,
        "id_produit": 1,
        "reference_produit": "REF-1",
        "type": "entree",
        "quantite": 5,
        "date_mouvement": "2026-12-20T10:00:00",
        "commentaire": "Réception",
    }
]


def test_mouvements_lists_and_creates_movement():
    created = {
        "id": 10,
        "id_produit": 1,
        "reference_produit": "REF-1",
        "type": "entree",
        "quantite": 1.0,
        "date_mouvement": "2026-12-27T00:00:00",
        "stock_produit_apres": 11,
    }
    with (
        patch("services.api_client.get_products", return_value=MOUVEMENT_PRODUCTS),
        patch("services.api_client.get_movements", return_value=MOUVEMENT_ROWS),
        patch("services.api_client.create_movement", return_value=created) as create_movement,
        patch("services.api_client.log_action", return_value={}),
    ):
        at = run_page(MOUVEMENTS)
        assert len(at.dataframe) == 1
        assert "Référence" in at.dataframe[0].value.columns
        assert any(metric.label == "Mouvements affichés" and metric.value == "1" for metric in at.metric)
        button(at, "Enregistrer le mouvement").click().run()

    assert not at.exception
    create_movement.assert_called_once()
    payload = create_movement.call_args.args[0]
    assert payload["id_produit"] == 1
    assert payload["type"] == "entree"
    assert payload["quantite"] == 1.0
    assert any("Nouveau stock" in item.value for item in at.success)


def test_mouvements_shows_api_error_and_empty_history():
    with (
        patch("services.api_client.get_products", return_value=MOUVEMENT_PRODUCTS),
        patch("services.api_client.get_movements", side_effect=ApiError("API (503) : historique indisponible")),
    ):
        at = run_page(MOUVEMENTS)

    assert any("historique indisponible" in item.value for item in at.error)
    assert any("Enregistrer le mouvement" == item.label for item in at.button)


CATEGORIES = [{"id": 1, "nom": "Boissons", "description": "Eaux et jus"}]
SUPPLIERS = [
    {
        "id": 1,
        "nom": "Fournisseur A",
        "contact": "M. Ali",
        "email": "a@test.local",
        "telephone": "0600000000",
        "delai_moyen": 5,
        "actif": True,
    }
]


def test_referentiels_displays_and_creates_category():
    created = {"id": 2, "nom": "Nouvelle catégorie", "description": None}
    with (
        patch("services.api_client.get_categories", return_value=CATEGORIES),
        patch("services.api_client.get_suppliers", return_value=SUPPLIERS),
        patch("services.api_client.create_category", return_value=created) as create_category,
        patch("services.api_client.log_action", return_value={}),
    ):
        at = run_page(REFERENTIELS)
        assert len(at.dataframe) == 2
        by_key(at.text_input, "cat_create_name").input("Nouvelle catégorie")
        button(at, "Créer la catégorie").click().run()

    assert not at.exception
    create_category.assert_called_once_with({"nom": "Nouvelle catégorie", "description": None})
    assert any("Nouvelle catégorie" in item.value for item in at.success)


SETTINGS = {
    "service_level": 0.95,
    "history_window_days": 90,
    "min_history_days": 21,
    "review_period_days": 7,
    "default_horizon_days": 30,
    "max_coverage_days": 60.0,
    "low_rotation_threshold": 4.0,
    "near_reorder_factor": 1.4,
    "default_ordering_cost": 60.0,
    "default_holding_rate": 0.2,
    "default_lead_time_std_ratio": 0.1,
    "default_min_order_qty": 1.0,
    "default_pack_size": 1,
    "currency": "MAD",
    "priority_value_scale": 10000.0,
}
M4_HEALTH = {
    "status": "ok",
    "module": "stock-intelligence",
    "source": "postgresql",
    "as_of": "2026-12-14",
    "products": 10,
    "forecasts": 20,
    "demand_source": "raw",
}


def test_parametres_displays_and_saves_thresholds():
    with (
        patch("services.api_client.get_m4_settings", return_value=SETTINGS),
        patch("services.api_client.get_m4_health", return_value=M4_HEALTH),
        patch("services.api_client.update_m4_settings", return_value=SETTINGS) as update_settings,
        patch("services.api_client.log_action", return_value={}),
    ):
        at = run_page(PARAMETRES)
        assert any(metric.label == "Source de données" and metric.value == "PostgreSQL" for metric in at.metric)
        button(at, "Enregistrer et recalculer").click().run()

    assert not at.exception
    update_settings.assert_called_once()
    payload = update_settings.call_args.args[0]
    assert payload["service_level"] == 0.95
    assert payload["default_pack_size"] == 1
    assert payload["priority_value_scale"] == 10000.0
    assert "currency" not in payload
    assert any("Paramètres enregistrés" in item.value for item in at.success)


def test_parametres_recalculates_engine():
    run_result = {"analyses": [1, 2], "alerts": [1], "recommendations": [], "kpis": {}}
    with (
        patch("services.api_client.get_m4_settings", return_value=SETTINGS),
        patch("services.api_client.get_m4_health", return_value=M4_HEALTH),
        patch("services.api_client.run_m4", return_value=run_result) as run_m4,
        patch("services.api_client.log_action", return_value={}),
    ):
        at = run_page(PARAMETRES)
        button(at, "Recalculer le moteur maintenant").click().run()

    assert not at.exception
    run_m4.assert_called_once_with()
    assert any("2 analyse(s)" in item.value for item in at.success)


def test_parametres_shows_api_error():
    with patch("services.api_client.get_m4_settings", side_effect=ApiError("API M4 (503) : arrêté")):
        at = run_page(PARAMETRES)

    assert any("arrêté" in item.value for item in at.error)


USERS = [
    {
        "id": 1,
        "nom": "Administrateur",
        "email": "admin@stock.local",
        "role": "admin",
        "actif": True,
        "date_creation": "2026-12-01T10:00:00",
    }
]
JOURNAL = [
    {
        "id": 1,
        "id_utilisateur": 1,
        "utilisateur_nom": "Administrateur",
        "action": "CREATION_PRODUIT",
        "entite": "produit",
        "id_entite": 5,
        "details": {"reference": "REF-1"},
        "date_action": "2026-12-20T10:00:00",
    }
]


def test_administration_displays_users_and_journal():
    with (
        patch("services.api_client.get_users", return_value=USERS),
        patch("services.api_client.get_journal", return_value=JOURNAL),
    ):
        at = run_page(ADMINISTRATION)

    assert len(at.dataframe) == 2
    assert list(at.dataframe[0].value["Email"]) == ["admin@stock.local"]
    assert list(at.dataframe[1].value["Action"]) == ["CREATION_PRODUIT"]


def test_administration_creates_user():
    created = {
        "id": 2,
        "nom": "Nouveau Gestionnaire",
        "email": "new@stock.local",
        "role": "admin",
        "actif": True,
        "date_creation": "2026-12-27T10:00:00",
    }
    with (
        patch("services.api_client.get_users", return_value=USERS),
        patch("services.api_client.get_journal", return_value=JOURNAL),
        patch("services.api_client.create_user", return_value=created) as create_user,
        patch("services.api_client.log_action", return_value={}),
    ):
        at = run_page(ADMINISTRATION)
        by_key(at.text_input, "user_create_name").input("Nouveau Gestionnaire")
        by_key(at.text_input, "user_create_email").input("new@stock.local")
        by_key(at.text_input, "user_create_password").input("secret123")
        button(at, "Créer l'utilisateur").click().run()

    assert not at.exception
    create_user.assert_called_once_with(
        {
            "nom": "Nouveau Gestionnaire",
            "email": "new@stock.local",
            "password": "secret123",
            "role": "admin",
            "actif": True,
        }
    )
    assert any("new@stock.local" in item.value for item in at.success)


def test_login_required_when_auth_enabled(monkeypatch):
    from services import api_client

    monkeypatch.setenv("STOCK_REQUIRE_AUTH", "true")
    logged_in = {
        "access_token": "tok",
        "user": {"id": 1, "nom": "Administrateur", "email": "admin@stock.local", "role": "admin", "actif": True},
    }
    try:
        with (
            patch("services.api_client.login", return_value=logged_in) as login,
            patch("services.api_client.get_m4_alerts", return_value=[ALERT]),
            patch("services.api_client.get_m4_health", side_effect=ApiError("M4 arrêté")),
            patch("services.api_client.log_action", return_value={}),
        ):
            at = AppTest.from_file(ALERTES, default_timeout=15)
            at.run()
            assert not at.exception
            assert not at.dataframe
            by_key(at.text_input, "login_email").input("admin@stock.local")
            by_key(at.text_input, "login_password").input("motdepasse-test")
            button(at, "Se connecter").click().run()
            assert not at.exception
            assert any(metric.label == "Alertes affichées" and metric.value == "1" for metric in at.metric)

        login.assert_called_once_with("admin@stock.local", "motdepasse-test")
    finally:
        api_client.set_auth_token(None)
