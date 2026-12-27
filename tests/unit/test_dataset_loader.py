"""Tests unitaires de l'adaptateur du dataset reel M2 (``dataset_loader.py``)."""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

import pytest

from inventory_intelligence.config import Thresholds
from inventory_intelligence.dataset_loader import load_m2_dataset, read_suppliers
from inventory_intelligence.engine import StockIntelligenceEngine
from inventory_intelligence.schemas import MovementType, StockStatus


def _write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


@pytest.fixture
def m2_dataset(tmp_path: Path) -> Path:
    """Mini dataset M2 reproduisant les particularites du vrai dataset.

    * produits.csv : colonnes francaises, fournisseur a joindre ;
    * mouvements.csv : types en minuscules, dates avec heure, sortie brute
      aberrante pour P1 (ecartee car P1 est dans training_data.csv),
      sorties brutes conservees pour P2 (hors training, repli) ;
    * training_data.csv : demande nettoyee M2 pour P1 uniquement.
    """
    stock = tmp_path / "M2_donnees_stock"
    train = tmp_path / "M2_donnees_entrainement"

    _write_csv(
        stock / "fournisseurs.csv",
        ["id", "nom", "contact", "delai_moyen"],
        [["1", "Fournisseur A", "contact@example.test", "4"]],
    )
    _write_csv(
        stock / "produits.csv",
        [
            "reference",
            "designation",
            "categorie",
            "id_categorie",
            "id_fournisseur",
            "prix_unitaire",
            "unite",
            "delai_livraison",
            "stock_actuel",
        ],
        [
            ["P1", "Produit nettoye", "Categorie A", "1", "1", "10.5", "piece", "7", "50"],
            ["P2", "Produit intermittent", "Categorie B", "2", "1", "2.0", "piece", "4", "20"],
            ["P3", "Produit dormant", "Categorie B", "2", "1", "5.0", "piece", "10", "30"],
            ["P4", "Produit sans stock", "Categorie A", "1", "1", "3.0", "piece", "5", "0"],
        ],
    )
    _write_csv(
        stock / "mouvements.csv",
        ["reference_produit", "type", "quantite", "date", "commentaire"],
        [
            ["P1", "entree", "100", "2026-03-04 00:00:00", "Stock initial"],
            ["P1", "sortie", "9999", "2026-06-01 10:00:00", "Facture aberrante"],
            ["P1", "retour", "40", "2026-06-01 11:00:00", "Retour"],
            ["P2", "entree", "50", "2026-03-04 00:00:00", "Stock initial"],
            ["P2", "sortie", "4", "2026-05-01 09:00:00", "Vente"],
            ["P2", "sortie", "6", "2026-06-01 09:00:00", "Vente"],
            ["P3", "entree", "30", "2026-03-04 00:00:00", "Stock initial"],
            ["P4", "entree", "10", "2025-12-01 00:00:00", "Stock initial"],
            ["P4", "sortie", "10", "2025-12-02 09:00:00", "Vente ancienne"],
        ],
    )
    _write_csv(
        train / "training_data.csv",
        ["product_id", "date", "demand"],
        [
            ["P1", "2026-05-30", "0"],
            ["P1", "2026-05-31", "4"],
            ["P1", "2026-06-01", "5"],
        ],
    )
    return tmp_path


def test_hybrid_mode_prefers_cleaned_training_demand(m2_dataset: Path) -> None:
    repository, info = load_m2_dataset(m2_dataset)

    assert info.demand_source == "hybrid"
    assert info.as_of == date(2026, 6, 1)
    assert info.history_start == date(2025, 12, 1)
    assert info.products_total == 4
    assert info.products_with_history == 3
    assert info.products_dormant == 1
    assert info.training_products == 1
    assert info.fallback_products == 2  # P2 et P4 (sorties brutes), P3 sans sortie
    assert info.stock_value == pytest.approx(50 * 10.5 + 20 * 2.0 + 30 * 5.0)
    assert info.warnings == ()

    # P1 : la sortie brute aberrante (9999) est remplacee par la demande nettoyee.
    p1_sorties = [
        m for m in repository.movements("P1") if m.type is MovementType.SORTIE
    ]
    assert sorted(m.quantity for m in p1_sorties) == [4.0, 5.0]
    assert all(m.comment and "training_data" in m.comment for m in p1_sorties)
    # Les jours a 0 de training_data ne sont pas stockes (zero-fill par le moteur).
    assert info.demand_movements_total == 5  # 2 P1 + 2 P2 + 1 vieille sortie P4

    # P2 : hors training -> repli sur les sorties brutes.
    p2_sorties = [
        m for m in repository.movements("P2") if m.type is MovementType.SORTIE
    ]
    assert sorted(m.quantity for m in p2_sorties) == [4.0, 6.0]

    # Jointure fournisseur + dates avec heure parsees.
    p1 = repository.product("P1")
    assert p1 is not None
    assert p1.supplier_name == "Fournisseur A"
    assert p1.unit_price == pytest.approx(10.5)
    assert p1.lead_time_days == 7
    assert p1.current_stock == 50.0


def test_hybrid_mode_analysis_uses_clean_demand(m2_dataset: Path) -> None:
    repository, info = load_m2_dataset(m2_dataset)
    engine = StockIntelligenceEngine(repository, Thresholds())
    engine.run(info.as_of)

    p1 = engine.get_analysis("P1")
    # Fenetre de 90 jours (2026-03-04 -> 2026-06-01), jours sans vente a 0.
    assert p1.demand.source == "HISTORY"
    assert p1.demand.total_quantity == pytest.approx(9.0)
    assert p1.demand.mean_daily == pytest.approx(0.1)
    assert p1.demand.observed_days == 2
    assert any("peu de jours" in note for note in p1.notes)

    # P3 : aucune sortie -> dormant ; P4 : stock 0 sans demande recente -> OK.
    assert engine.get_analysis("P3").status is StockStatus.SURSTOCK
    assert engine.get_analysis("P4").status is StockStatus.OK


def test_raw_mode_uses_all_raw_sorties(m2_dataset: Path) -> None:
    repository, info = load_m2_dataset(m2_dataset, demand_source="raw")

    assert info.demand_source == "raw"
    assert info.training_products == 0
    assert info.fallback_products == 3  # P1, P2, P4
    p1_quantities = sorted(
        m.quantity for m in repository.movements("P1") if m.type is MovementType.SORTIE
    )
    assert p1_quantities == [9999.0]


def test_training_mode_scopes_to_cleaned_products(m2_dataset: Path) -> None:
    repository, info = load_m2_dataset(
        m2_dataset, demand_source="training", only_with_history=True
    )

    assert info.demand_source == "training"
    assert info.products_with_history == 1
    assert info.training_products == 1
    assert info.fallback_products == 0
    assert [p.id for p in repository.products() if p.active] == ["P1"]
    assert all(
        m.type is not MovementType.SORTIE for m in repository.movements("P2")
    )

    # Sans only_with_history, tous les produits restent analyses (les autres
    # sans demande -> dormants / surstock).
    repository_all, info_all = load_m2_dataset(m2_dataset, demand_source="training")
    assert info_all.products_total == 4
    assert all(p.active for p in repository_all.products())


def test_forecasts_file_and_as_of_override(m2_dataset: Path) -> None:
    forecasts_path = m2_dataset / "forecasts.csv"
    _write_csv(
        forecasts_path,
        ["product_id", "date", "quantity", "lower", "upper", "model"],
        [
            ["P1", "2026-06-02", "3.5", "2.5", "4.5", "M3_TEST"],
            ["P1", "2026-06-03", "4.0", "", "", "M3_TEST"],
        ],
    )

    repository, info = load_m2_dataset(
        m2_dataset, forecasts_file=forecasts_path, as_of=date(2026, 5, 31)
    )

    assert info.as_of == date(2026, 5, 31)
    assert info.forecasts_total == 2
    forecasts = repository.forecasts("P1")
    assert forecasts[0].date == date(2026, 6, 2)
    assert forecasts[0].quantity == pytest.approx(3.5)
    assert forecasts[0].lower == pytest.approx(2.5)
    assert forecasts[0].upper == pytest.approx(4.5)
    assert forecasts[0].model == "M3_TEST"
    assert forecasts[1].lower is None and forecasts[1].upper is None


def test_forecasts_file_accepts_m3_export_columns(m2_dataset: Path) -> None:
    """L'export M3 ``previsions_m4.csv`` utilise les colonnes francaises."""
    forecasts_path = m2_dataset / "previsions_m4.csv"
    _write_csv(
        forecasts_path,
        ["id_produit", "date_prevue", "quantite_prevue", "borne_inf", "borne_sup", "modele", "date_calcul"],
        [
            ["P1", "2026-06-02", "3.5", "2.5", "4.5", "sma_7", "2026-06-01 10:00:00"],
            ["P1", "2026-06-03", "0.0", "", "", "naive", "2026-06-01 10:00:00"],
        ],
    )

    repository, info = load_m2_dataset(
        m2_dataset, forecasts_file=forecasts_path, as_of=date(2026, 5, 31)
    )

    assert info.forecasts_total == 2
    forecast = repository.forecasts("P1")[0]
    assert forecast.product_id == "P1"
    assert forecast.date == date(2026, 6, 2)
    assert forecast.quantity == pytest.approx(3.5)
    assert forecast.lower == pytest.approx(2.5)
    assert forecast.upper == pytest.approx(4.5)
    assert forecast.model == "sma_7"


def test_as_of_after_last_date_only_warns(m2_dataset: Path) -> None:
    _, info = load_m2_dataset(m2_dataset, as_of=date(2026, 6, 15))
    assert info.as_of == date(2026, 6, 15)
    assert any("posterieur" in warning for warning in info.warnings)


def test_read_suppliers_and_unknown_source(m2_dataset: Path) -> None:
    suppliers = read_suppliers(m2_dataset)
    assert suppliers["1"]["nom"] == "Fournisseur A"
    with pytest.raises(ValueError):
        load_m2_dataset(m2_dataset, demand_source="inconnue")


def test_training_mode_requires_training_file(tmp_path: Path) -> None:
    stock = tmp_path / "M2_donnees_stock"
    _write_csv(stock / "produits.csv", ["reference"], [])
    _write_csv(stock / "mouvements.csv", ["reference_produit", "type", "quantite", "date", "commentaire"], [])
    with pytest.raises(FileNotFoundError):
        load_m2_dataset(tmp_path, demand_source="training")
    # En mode auto, on retombe sur les sorties brutes avec un avertissement.
    _, info = load_m2_dataset(
        tmp_path, demand_source="auto", as_of=date(2026, 6, 1)
    )
    assert info.demand_source == "raw"
    assert any("training_data.csv introuvable" in warning for warning in info.warnings)
