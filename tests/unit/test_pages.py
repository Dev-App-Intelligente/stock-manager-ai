"""Tests des pages Streamlit avec un client API simulé (aucun service démarré)."""

from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from services.api_client import ApiError


ROOT = Path(__file__).resolve().parents[2]
HOME = str(ROOT / "frontend" / "Home.py")
PRODUITS = str(ROOT / "frontend" / "pages" / "1_Produits.py")
STOCKS = str(ROOT / "frontend" / "pages" / "2_Stocks.py")
PREVISIONS = str(ROOT / "frontend" / "pages" / "3_Previsions.py")
ALERTES = str(ROOT / "frontend" / "pages" / "4_Alertes.py")
RECOMMANDATIONS = str(ROOT / "frontend" / "pages" / "5_Recommandations.py")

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


def test_previsions_reports_api_error_without_fake_data():
    with patch(
        "services.api_client.generate_forecasts",
        side_effect=ApiError("API (503) : Aucun modèle entraîné pour ce produit."),
    ):
        at = AppTest.from_file(PREVISIONS, default_timeout=15)
        at.run()
        button(at, "Générer la prévision").click().run()

    assert not at.exception
    assert any("503" in item.value for item in at.error)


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
    with patch("services.api_client.generate_forecasts", return_value=response):
        at = AppTest.from_file(PREVISIONS, default_timeout=15)
        at.run()
        button(at, "Générer la prévision").click().run()

    assert not at.exception
    assert any("Holt-Winters" in item.value for item in at.caption)
    assert len(at.dataframe) == 1


def test_alertes_displays_demo_warning_and_alerts():
    with patch("services.api_client.get_m4_alerts", return_value=[ALERT]):
        at = run_page(ALERTES)

    assert any("PostgreSQL" in item.value for item in at.warning)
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

    assert any("PostgreSQL" in item.value for item in at.warning)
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
