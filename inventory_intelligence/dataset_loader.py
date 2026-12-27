"""Adaptateur du dataset reel M2 vers les contrats du module M4.

Le dataset fourni par M2 (repertoire ``dataset/``) est organise ainsi :

* ``M2_donnees_stock/produits.csv``      -> produits
* ``M2_donnees_stock/mouvements.csv``    -> mouvements (types en minuscules, dates avec heure)
* ``M2_donnees_stock/fournisseurs.csv``  -> noms des fournisseurs
* ``M2_donnees_entrainement/training_data.csv`` -> demande journaliere nettoyee
* ``M2_features/features_journalieres.csv``     -> features (M2/M3, non utilisees par M4)

Source de la demande
--------------------
``mouvements.csv`` est le journal brut : il contient des ventes ponctuelles
hors normes (ex. produit 23843 : 80 995 unites achetees puis retournees le
meme jour). M2 a produit ``training_data.csv`` : une serie journaliere
**nettoyee** (jours aberrants ecretes, jours sans vente inclus a 0) pour les
produits ayant un historique suffisant (1 855 produits sur 4 877).

Le chargeur applique donc la strategie suivante (``demand_source="auto"``) :

1. produit present dans ``training_data.csv`` -> demande nettoyee M2 ;
2. sinon -> repli sur les ``sortie`` brutes de ``mouvements.csv`` (produits
   a demande intermittente / historique court, hors perimetre d'entrainement).

Les modes explicites ``demand_source="training"`` (uniquement la demande
nettoyee) et ``demand_source="raw"`` (uniquement les sorties brutes) sont
egalement disponibles pour comparer ou isoler les deux sources.

Correspondance des colonnes
----------------------------
============================  ==============================
Colonne M2                    Champ M4
============================  ==============================
``produits.reference``        ``Product.id`` et ``Product.reference``
``produits.designation``      ``Product.designation``
``produits.categorie``        ``Product.category``
``produits.id_fournisseur``   ``Product.supplier_id`` (joint avec ``fournisseurs.nom``)
``produits.prix_unitaire``    ``Product.unit_price``
``produits.delai_livraison``  ``Product.lead_time_days``
``produits.stock_actuel``     ``Product.current_stock``
``mouvements.reference_produit`` -> ``Movement.product_id``
``mouvements.type``           ``Movement.type`` (entree/sortie/retour -> majuscules)
``mouvements.quantite``       ``Movement.quantity``
``mouvements.date``           ``Movement.date`` (partie date uniquement)
``mouvements.commentaire``    ``Movement.comment``
``training_data.demand``      ``Movement.type=SORTIE`` (uniquement les jours > 0)
============================  ==============================

Les colonnes absentes du dataset (``on_order_qty``, ``max_stock``,
``ordering_cost``, ``holding_rate``, ``service_level``, ``min_order_qty``,
``pack_size``, ``lead_time_std_days``) restent ``None`` : le moteur applique
alors les valeurs par defaut de ``Thresholds``.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from inventory_intelligence.repository import InMemoryRepository, iter_csv_rows
from inventory_intelligence.schemas import (
    DEMAND_MOVEMENT_TYPES,
    ForecastPoint,
    Movement,
    MovementType,
    Product,
)

#: Correspondance des libelles de type de mouvement du dataset M2.
M2_MOVEMENT_TYPES: dict[str, MovementType] = {
    "entree": MovementType.ENTREE,
    "reception": MovementType.ENTREE,
    "sortie": MovementType.SORTIE,
    "vente": MovementType.SORTIE,
    "retour": MovementType.RETOUR,
    "ajustement": MovementType.AJUSTEMENT,
    "inventaire": MovementType.AJUSTEMENT,
}

FORECAST_COLUMNS = ("product_id", "date", "quantity", "lower", "upper", "model")
#: Colonnes exportees par M3 (``scripts/generate_forecasts.py`` -> ``previsions_m4.csv``).
M3_FORECAST_ALIASES: dict[str, tuple[str, ...]] = {
    "product_id": ("product_id", "id_produit"),
    "date": ("date", "date_prevue"),
    "quantity": ("quantity", "quantite_prevue"),
    "lower": ("lower", "borne_inf"),
    "upper": ("upper", "borne_sup"),
    "model": ("model", "modele"),
}
DEMAND_SOURCES = ("auto", "training", "raw")


@dataclass(frozen=True)
class DatasetInfo:
    """Resume de chargement, utile pour les logs, le CLI et le rapport."""

    as_of: date
    history_start: date | None
    products_total: int
    products_with_history: int
    products_dormant: int
    movements_total: int
    demand_movements_total: int
    forecasts_total: int
    stock_value: float
    dormant_stock_value: float
    warnings: tuple[str, ...] = ()
    demand_source: str = "raw"
    training_products: int = 0
    fallback_products: int = 0


def _parse_day(value: str) -> date:
    # Format M2 : "2009-12-01 00:00:00" ou "2009-12-01".
    return date.fromisoformat(value[:10])


def _locate_stock_dir(dataset_dir: Path) -> Path:
    candidate = dataset_dir / "M2_donnees_stock"
    if candidate.is_dir():
        return candidate
    if (dataset_dir / "produits.csv").exists():
        return dataset_dir
    raise FileNotFoundError(
        f"Repertoire M2_donnees_stock introuvable dans {dataset_dir}. "
        "Attendu : dataset/M2_donnees_stock/produits.csv"
    )


def _locate_training_file(dataset_dir: Path) -> Path:
    candidate = dataset_dir / "M2_donnees_entrainement" / "training_data.csv"
    if candidate.exists():
        return candidate
    return dataset_dir / "training_data.csv"


def load_m2_dataset(
    dataset_dir: str | Path,
    *,
    forecasts_file: str | Path | None = None,
    as_of: date | None = None,
    only_with_history: bool = False,
    demand_source: str = "auto",
) -> tuple[InMemoryRepository, DatasetInfo]:
    """Charge le dataset M2 en memoire et le convertit aux contrats M4.

    Parametres
    ----------
    dataset_dir:
        Repertoire contenant ``M2_donnees_stock/`` (ou directement les CSV).
    forecasts_file:
        CSV de previsions (M3) au format ``product_id,date,quantity,lower,upper,model``.
        Optionnel : sans lui, le moteur fonctionne en repli sur la demande moyenne.
    as_of:
        Date d'analyse. Par defaut, derniere date des mouvements / de la demande.
    only_with_history:
        Si vrai, les produits sans aucun mouvement de demande (dans la source
        retenue) sont marques ``active=False`` et ignores par le moteur.
        Avec ``demand_source="training"``, le perimetre se limite donc aux
        1 855 produits couverts par la demande nettoyee M2.
    demand_source:
        ``"auto"`` (defaut) : demande nettoyee ``training_data.csv`` en
        priorite, repli sur les sorties brutes pour les produits absents ;
        ``"training"`` : uniquement la demande nettoyee M2 ;
        ``"raw"`` : uniquement les sorties brutes de ``mouvements.csv``.
    """
    if demand_source not in DEMAND_SOURCES:
        raise ValueError(
            f"Source de demande inconnue : {demand_source!r} "
            f"(attendu : {', '.join(DEMAND_SOURCES)})."
        )
    root = Path(dataset_dir)
    stock_dir = _locate_stock_dir(root)
    warnings: list[str] = []

    # -- fournisseurs -----------------------------------------------------
    suppliers: dict[str, str] = {}
    suppliers_path = stock_dir / "fournisseurs.csv"
    if suppliers_path.exists():
        for row in iter_csv_rows(suppliers_path):
            suppliers[row.get("id", "")] = row.get("nom", "")
    else:
        warnings.append("fournisseurs.csv absent : noms de fournisseurs non renseignes.")

    # -- produits (bruts, en attente du scan des mouvements) --------------
    raw_products: list[dict[str, str]] = list(iter_csv_rows(stock_dir / "produits.csv"))

    movements: list[Movement] = []
    references_with_demand: set[str] = set()
    first_day: date | None = None
    last_day: date | None = None
    demand_count = 0
    unknown_types: dict[str, int] = {}

    # -- demande nettoyee M2 (training_data.csv) --------------------------
    training_refs: set[str] = set()
    training_used = False
    if demand_source in {"auto", "training"}:
        training_path = _locate_training_file(root)
        if training_path.exists():
            training_used = True
            for row in iter_csv_rows(training_path):
                product_ref = row.get("product_id", "")
                if not product_ref:
                    continue
                day = _parse_day(row["date"])
                quantity = float(row.get("demand") or 0.0)
                training_refs.add(product_ref)
                if first_day is None or day < first_day:
                    first_day = day
                if last_day is None or day > last_day:
                    last_day = day
                if quantity <= 0:
                    # Les jours a 0 sont recrees par le moteur (zero-fill) :
                    # inutile de stocker 1,2 M de mouvements nuls en memoire.
                    continue
                references_with_demand.add(product_ref)
                demand_count += 1
                movements.append(
                    Movement.model_construct(
                        id=None,
                        product_id=product_ref,
                        type=MovementType.SORTIE,
                        quantity=quantity,
                        date=day,
                        comment="Demande journaliere nettoyee M2 (training_data)",
                    )
                )
        elif demand_source == "training":
            raise FileNotFoundError(
                f"Demande nettoyee introuvable : {training_path}. "
                "Utiliser demand_source='raw' ou 'auto' pour les sorties brutes."
            )
        else:
            warnings.append(
                "training_data.csv introuvable : repli sur les sorties brutes de mouvements.csv."
            )

    # -- mouvements bruts (existence produits + repli demande) ------------
    raw_fallback_refs: set[str] = set()
    for row in iter_csv_rows(stock_dir / "mouvements.csv"):
        type_label = (row.get("type") or "").strip().lower()
        movement_type = M2_MOVEMENT_TYPES.get(type_label)
        if movement_type is None:
            unknown_types[type_label] = unknown_types.get(type_label, 0) + 1
            continue
        product_ref = row["reference_produit"]
        day = _parse_day(row["date"])
        is_demand = movement_type in DEMAND_MOVEMENT_TYPES

        if is_demand:
            if training_used and product_ref in training_refs:
                # La serie nettoyee M2 fait foi pour ce produit.
                continue
            if demand_source == "training":
                # Mode strict : les sorties brutes non couvertes par M2 sont
                # ignorees (produit hors perimetre de la demande nettoyee).
                continue
            references_with_demand.add(product_ref)
            raw_fallback_refs.add(product_ref)
            demand_count += 1

        if first_day is None or day < first_day:
            first_day = day
        if last_day is None or day > last_day:
            last_day = day
        movements.append(
            Movement.model_construct(
                id=None,
                product_id=product_ref,
                type=movement_type,
                quantity=float(row["quantite"]),
                date=day,
                comment=row.get("commentaire") or None,
            )
        )

    if unknown_types:
        warnings.append(f"Types de mouvement ignores : {unknown_types}")

    # -- produits ----------------------------------------------------------
    products: list[Product] = []
    seen: set[str] = set()
    stock_value = 0.0
    dormant_stock_value = 0.0

    for row in raw_products:
        reference = row["reference"]
        if reference in seen:
            warnings.append(f"Reference produit dupliquee ignoree : {reference}")
            continue
        seen.add(reference)
        has_history = reference in references_with_demand
        supplier_id = row.get("id_fournisseur") or None
        stock = float(row.get("stock_actuel") or 0.0)
        price = float(row.get("prix_unitaire") or 0.0)
        products.append(
            Product(
                id=reference,
                reference=reference,
                designation=row.get("designation") or reference,
                category=row.get("categorie") or "NON_CLASSE",
                supplier_id=supplier_id,
                supplier_name=suppliers.get(supplier_id or ""),
                unit_price=price,
                lead_time_days=int(float(row.get("delai_livraison") or 0)),
                current_stock=stock,
                active=has_history if only_with_history else True,
            )
        )
        stock_value += stock * price
        if not has_history:
            dormant_stock_value += stock * price

    missing = references_with_demand - seen
    if missing:
        warnings.append(
            f"{len(missing)} reference(s) avec des sorties absentes de produits.csv (ignorees)."
        )

    # -- previsions (M3) si fournies --------------------------------------
    # Accepte le contrat M4 (product_id,date,quantity,...) et l'export M3
    # (id_produit,date_prevue,quantite_prevue,borne_inf,borne_sup,modele).
    forecasts: list[ForecastPoint] = []
    if forecasts_file is not None:
        for row in iter_csv_rows(Path(forecasts_file)):
            normalised = {
                canonical: next(
                    (row[alias] for alias in aliases if row.get(alias) not in (None, "")),
                    "",
                )
                for canonical, aliases in M3_FORECAST_ALIASES.items()
            }
            forecasts.append(
                ForecastPoint.model_construct(
                    product_id=normalised["product_id"],
                    date=_parse_day(normalised["date"]),
                    quantity=float(normalised["quantity"]),
                    lower=float(normalised["lower"]) if normalised.get("lower") else None,
                    upper=float(normalised["upper"]) if normalised.get("upper") else None,
                    model=normalised.get("model") or None,
                )
            )

    # -- date d'analyse ----------------------------------------------------
    if as_of is None:
        if last_day is None:
            raise ValueError("Aucun mouvement : impossible de deduire la date d'analyse.")
        as_of = last_day
    elif last_day is not None and as_of > last_day:
        warnings.append(
            f"as_of ({as_of}) est posterieur a la date la plus recente ({last_day}) : "
            "seuls les mouvements jusqu'a as_of seront pris en compte."
        )

    with_history = sum(1 for product in products if product.id in references_with_demand)
    training_products = len(training_refs & seen) if training_used else 0
    fallback_products = len(raw_fallback_refs & seen)
    if training_used and fallback_products:
        resolved_source = "hybrid"
    elif training_used:
        resolved_source = "training"
    else:
        resolved_source = "raw"

    info = DatasetInfo(
        as_of=as_of,
        history_start=first_day,
        products_total=len(products),
        products_with_history=with_history,
        products_dormant=len(products) - with_history,
        movements_total=len(movements),
        demand_movements_total=demand_count,
        forecasts_total=len(forecasts),
        stock_value=round(stock_value, 2),
        dormant_stock_value=round(dormant_stock_value, 2),
        warnings=tuple(warnings),
        demand_source=resolved_source,
        training_products=training_products,
        fallback_products=fallback_products,
    )
    repository = InMemoryRepository(
        _products=products, _movements=movements, _forecasts=forecasts
    )
    return repository, info


def read_suppliers(dataset_dir: str | Path) -> dict[str, dict[str, str]]:
    """Retourne ``{id_fournisseur: ligne}`` depuis ``fournisseurs.csv``."""
    stock_dir = _locate_stock_dir(Path(dataset_dir))
    path = stock_dir / "fournisseurs.csv"
    if not path.exists():
        return {}
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return {
            row["id"].strip(): {key: (value or "").strip() for key, value in row.items()}
            for row in csv.DictReader(handle)
            if row.get("id")
        }
