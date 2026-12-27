#!/usr/bin/env python3
"""Valide et importe le dataset réel M2 (+ sorties M3) dans PostgreSQL.

Le script est la source unique de vérité pour M1 et M4 :

* référentiels et catalogue : ``dataset/M2_donnees_stock/*.csv`` ;
* mouvements bruts : ``dataset/M2_donnees_stock/mouvements.csv`` ;
* demande journalière nettoyée : ``dataset/M2_donnees_entrainement/training_data.csv`` ;
* prévisions M3 : ``results/previsions_m4.csv`` ;
* métriques M3 : ``results/metrics.csv``.

Usage ::

    python scripts/import_dataset.py --dataset-dir dataset --results-dir results --check-only
    python scripts/import_dataset.py --dataset-dir dataset --results-dir results --apply
    python scripts/import_dataset.py --dataset-dir dataset --results-dir results --apply --if-empty
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import secrets
import sys
from collections import Counter, defaultdict
from collections.abc import Iterator
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ZERO = Decimal("0")

STOCK_FILES = {
    "categories.csv": ["id_categorie", "categorie"],
    "fournisseurs.csv": ["id", "nom", "contact", "delai_moyen"],
    "produits.csv": [
        "reference", "designation", "categorie", "id_categorie",
        "id_fournisseur", "prix_unitaire", "unite", "delai_livraison", "stock_actuel",
    ],
    "mouvements.csv": ["reference_produit", "type", "quantite", "date", "commentaire"],
}
TRAINING_COLUMNS = ["product_id", "date", "demand"]
FORECAST_COLUMNS = [
    "id_produit", "date_prevue", "quantite_prevue", "borne_inf", "borne_sup",
    "modele", "date_calcul",
]
METRICS_COLUMNS = [
    "product_id", "model", "status", "selection_strategy", "n_train", "n_test",
    "test_mae", "test_rmse", "test_mape", "test_wape", "zero_ratio",
    "primary_metric_used", "mlflow_run_id", "mlflow_model_version",
]


class ImportErrorM2(ValueError):
    """Erreur de validation bloquante."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ImportErrorM2(message)


def decimal_value(value: str, label: str, *, positive: bool = False) -> Decimal:
    try:
        n = Decimal(value)
    except (InvalidOperation, TypeError) as exc:
        raise ImportErrorM2(f"{label}: nombre invalide ({value!r})") from exc
    require(
        n.is_finite()
        and (n > 0 if positive else n >= 0)
        and n <= Decimal("9999999999.99")
        and n == n.quantize(Decimal("0.01")),
        f"{label}: valeur incompatible avec NUMERIC(12,2)",
    )
    return n


def iter_rows(path: Path, columns: list[str]) -> Iterator[tuple[int, dict[str, str]]]:
    require(path.exists(), f"Fichier introuvable : {path}")
    with path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        require(
            reader.fieldnames == columns,
            f"Colonnes inattendues dans {path.name} : {reader.fieldnames}",
        )
        for line, row in enumerate(reader, 2):
            require(
                None not in row and None not in row.values(),
                f"{path.name}:{line}: nombre de colonnes incorrect",
            )
            yield line, row


def validate_dataset(dataset_dir: Path, results_dir: Path) -> dict:
    stock_dir = dataset_dir / "M2_donnees_stock"
    require(stock_dir.is_dir(), f"Dossier M2_donnees_stock introuvable dans {dataset_dir}")
    training_path = dataset_dir / "M2_donnees_entrainement" / "training_data.csv"
    forecasts_path = results_dir / "previsions_m4.csv"
    metrics_path = results_dir / "metrics.csv"

    categories: dict[str, str] = {}
    category_names: set[str] = set()
    for line, row in iter_rows(stock_dir / "categories.csv", STOCK_FILES["categories.csv"]):
        key = row["id_categorie"].strip()
        name = row["categorie"].strip()
        require(key.isdigit() and int(key) > 0 and name, f"categories.csv:{line}: ligne invalide")
        require(key not in categories and name not in category_names, f"Catégorie dupliquée : {key}")
        categories[key] = name
        category_names.add(name)

    suppliers: dict[str, str] = {}
    supplier_names: set[str] = set()
    for line, row in iter_rows(stock_dir / "fournisseurs.csv", STOCK_FILES["fournisseurs.csv"]):
        key = row["id"].strip()
        name = row["nom"].strip()
        require(key.isdigit() and int(key) > 0 and name, f"fournisseurs.csv:{line}: ligne invalide")
        require(row["delai_moyen"].strip().isdigit(), f"fournisseurs.csv:{line}: délai invalide")
        require(key not in suppliers and name not in supplier_names, f"Fournisseur dupliqué : {key}")
        suppliers[key] = name
        supplier_names.add(name)

    products: dict[str, Decimal] = {}
    for line, row in iter_rows(stock_dir / "produits.csv", STOCK_FILES["produits.csv"]):
        ref = row["reference"].strip()
        require(ref and ref not in products, f"produits.csv:{line}: référence vide ou dupliquée ({ref})")
        require(row["designation"].strip(), f"produits.csv:{line}: désignation vide")
        require(row["id_categorie"].strip() in categories, f"{ref}: catégorie inconnue")
        require(row["id_fournisseur"].strip() in suppliers, f"{ref}: fournisseur inconnu")
        decimal_value(row["prix_unitaire"], f"{ref}:prix_unitaire")
        require(row["delai_livraison"].strip().isdigit(), f"{ref}: délai invalide")
        products[ref] = decimal_value(row["stock_actuel"], f"{ref}:stock_actuel")

    balances: dict[str, Decimal] = defaultdict(lambda: ZERO)
    movement_counts: Counter[str] = Counter()
    first_date = last_date = None
    for line, row in iter_rows(stock_dir / "mouvements.csv", STOCK_FILES["mouvements.csv"]):
        ref = row["reference_produit"].strip()
        kind = row["type"].strip()
        require(ref in products, f"mouvements.csv:{line}: référence inconnue {ref}")
        require(kind in ("entree", "sortie", "retour"), f"mouvements.csv:{line}: type invalide {kind}")
        quantity = decimal_value(row["quantite"], f"mouvements.csv:{line}: quantite", positive=True)
        try:
            timestamp = datetime.fromisoformat(row["date"].strip())
        except ValueError as exc:
            raise ImportErrorM2(f"mouvements.csv:{line}: date invalide") from exc
        if first_date is None or timestamp < first_date:
            first_date = timestamp
        if last_date is None or timestamp > last_date:
            last_date = timestamp
        balances[ref] += -quantity if kind == "sortie" else quantity
        require(
            ZERO <= balances[ref] <= Decimal("9999999999.99"),
            f"mouvements.csv:{line}: stock négatif pour {ref}",
        )
        movement_counts[kind] += 1

    mismatches = [ref for ref, stock in products.items() if balances[ref] != stock]
    require(not mismatches, f"Stock final incohérent pour {len(mismatches)} produit(s) : {mismatches[:5]}")

    training_products: set[str] = set()
    training_positive = 0
    training_dates = []
    for line, row in iter_rows(training_path, TRAINING_COLUMNS):
        ref = row["product_id"].strip()
        require(ref in products, f"training_data.csv:{line}: référence inconnue {ref}")
        training_products.add(ref)
        if Decimal(row["demand"] or "0") > 0:
            training_positive += 1
        training_dates.append(row["date"].strip()[:10])

    forecast_products: set[str] = set()
    forecast_rows = 0
    for line, row in iter_rows(forecasts_path, FORECAST_COLUMNS):
        ref = row["id_produit"].strip()
        require(ref in products, f"previsions_m4.csv:{line}: référence inconnue {ref}")
        forecast_products.add(ref)
        forecast_rows += 1

    metric_products: set[str] = set()
    metric_rows = 0
    for line, row in iter_rows(metrics_path, METRICS_COLUMNS):
        ref = row["product_id"].strip()
        require(ref in products, f"metrics.csv:{line}: référence inconnue {ref}")
        metric_products.add(ref)
        metric_rows += 1

    return {
        "categories": len(categories),
        "fournisseurs": len(suppliers),
        "produits": len(products),
        "mouvements": sum(movement_counts.values()),
        "mouvements_par_type": dict(sorted(movement_counts.items())),
        "stock_total": str(sum(products.values(), ZERO)),
        "date_debut": first_date.isoformat(sep=" ") if first_date else None,
        "date_fin": last_date.isoformat(sep=" ") if last_date else None,
        "produits_demande_nettoyee": len(training_products),
        "demandes_positives": training_positive,
        "previsions": forecast_rows,
        "produits_previsions": len(forecast_products),
        "metriques": metric_rows,
        "produits_metriques": len(metric_products),
        "validation": "OK",
    }


STAGING = """
CREATE TEMP TABLE m2_categories (
    source_id INTEGER PRIMARY KEY,
    nom VARCHAR(100) UNIQUE NOT NULL
) ON COMMIT DROP;
CREATE TEMP TABLE m2_fournisseurs (
    source_id INTEGER PRIMARY KEY,
    nom VARCHAR(150) UNIQUE NOT NULL,
    contact VARCHAR(150),
    delai_moyen INTEGER NOT NULL
) ON COMMIT DROP;
CREATE TEMP TABLE m2_produits (
    reference VARCHAR(50) PRIMARY KEY,
    designation VARCHAR(200) NOT NULL,
    categorie VARCHAR(100) NOT NULL,
    source_categorie INTEGER NOT NULL,
    source_fournisseur INTEGER NOT NULL,
    prix_unitaire NUMERIC(12,2) NOT NULL,
    unite VARCHAR(20) NOT NULL,
    delai_livraison INTEGER NOT NULL,
    stock_attendu NUMERIC(12,2) NOT NULL
) ON COMMIT DROP;
CREATE TEMP TABLE m2_mouvements (
    ligne BIGSERIAL PRIMARY KEY,
    reference VARCHAR(50) NOT NULL,
    type VARCHAR(20) NOT NULL,
    quantite NUMERIC(12,2) NOT NULL,
    date_mouvement TIMESTAMP NOT NULL,
    commentaire TEXT
) ON COMMIT DROP;
CREATE TEMP TABLE m2_demandes (
    reference VARCHAR(50) NOT NULL,
    date_demande DATE NOT NULL,
    quantite NUMERIC(12,2) NOT NULL
) ON COMMIT DROP;
CREATE TEMP TABLE m2_previsions (
    reference VARCHAR(50) NOT NULL,
    date_prevue DATE NOT NULL,
    quantite_prevue NUMERIC(12,2) NOT NULL,
    borne_inf NUMERIC(12,2),
    borne_sup NUMERIC(12,2),
    modele VARCHAR(50) NOT NULL,
    date_calcul TIMESTAMP NOT NULL
) ON COMMIT DROP;
CREATE TEMP TABLE m2_metrics (
    reference VARCHAR(50) NOT NULL,
    modele VARCHAR(50) NOT NULL,
    status VARCHAR(30),
    selection_strategy VARCHAR(50),
    n_train VARCHAR(20),
    n_test VARCHAR(20),
    test_mae VARCHAR(40),
    test_rmse VARCHAR(40),
    test_mape VARCHAR(40),
    test_wape VARCHAR(40),
    zero_ratio VARCHAR(40),
    primary_metric_used VARCHAR(30),
    mlflow_run_id VARCHAR(100),
    mlflow_model_version VARCHAR(30)
) ON COMMIT DROP;
"""

COPY_TARGETS = {
    "categories.csv": "m2_categories (source_id, nom)",
    "fournisseurs.csv": "m2_fournisseurs (source_id, nom, contact, delai_moyen)",
    "produits.csv": (
        "m2_produits (reference, designation, categorie, source_categorie, "
        "source_fournisseur, prix_unitaire, unite, delai_livraison, stock_attendu)"
    ),
    "mouvements.csv": "m2_mouvements (reference, type, quantite, date_mouvement, commentaire)",
}


def _copy_csv(cur, statement: str, path: Path) -> None:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        cur.copy_expert(
            f"COPY {statement} FROM STDIN WITH (FORMAT CSV, HEADER TRUE)",
            stream,
        )


def _insert_movements(cur, report: dict) -> None:
    """Insertion en masse des mouvements et reconstruction des stocks."""
    cur.execute("ALTER TABLE mouvements DISABLE TRIGGER trg_maj_stock")
    cur.execute(
        """
        INSERT INTO mouvements (id_produit, type, quantite, date_mouvement, commentaire)
        SELECT p.id, m.type, m.quantite, m.date_mouvement, m.commentaire
        FROM m2_mouvements m
        JOIN produits p ON p.reference = m.reference
        ORDER BY m.ligne
        """
    )
    require(cur.rowcount == report["mouvements"], "Mouvement non mappé : import annulé.")

    cur.execute(
        """
        SELECT COUNT(*) FROM (
            SELECT SUM(CASE WHEN m.type = 'sortie' THEN -m.quantite ELSE m.quantite END)
                   OVER (PARTITION BY m.id_produit ORDER BY m.id) AS solde
            FROM mouvements m
            JOIN produits p ON p.id = m.id_produit
            JOIN m2_produits s ON s.reference = p.reference
        ) soldes
        WHERE solde < 0
        """
    )
    negatives = cur.fetchone()[0]
    require(negatives == 0, f"{negatives} solde(s) intermédiaire(s) négatif(s) : import annulé.")

    cur.execute(
        """
        UPDATE produits p
           SET stock_actuel = agg.delta
          FROM (
              SELECT m.id_produit,
                     SUM(CASE WHEN m.type = 'sortie' THEN -m.quantite ELSE m.quantite END) AS delta
              FROM mouvements m
              JOIN produits pr ON pr.id = m.id_produit
              JOIN m2_produits s ON s.reference = pr.reference
              GROUP BY m.id_produit
          ) agg
         WHERE p.id = agg.id_produit
        """
    )
    cur.execute("ALTER TABLE mouvements ENABLE TRIGGER trg_maj_stock")
    cur.execute(
        """
        SELECT COUNT(*), COALESCE(SUM(p.stock_actuel), 0),
               COUNT(*) FILTER (WHERE p.stock_actuel <> s.stock_attendu)
        FROM m2_produits s
        JOIN produits p USING (reference)
        """
    )
    count, total, differences = cur.fetchone()
    require(
        count == report["produits"] and differences == 0
        and total == Decimal(report["stock_total"]),
        f"Contrôle des stocks échoué ({differences} écart(s)) : import annulé.",
    )


def import_data(cur, dataset_dir: Path, results_dir: Path, report: dict) -> None:
    stock_dir = dataset_dir / "M2_donnees_stock"
    cur.execute(STAGING)
    for filename, target in COPY_TARGETS.items():
        _copy_csv(cur, target, stock_dir / filename)
    _copy_csv(
        cur,
        "m2_demandes (reference, date_demande, quantite)",
        dataset_dir / "M2_donnees_entrainement" / "training_data.csv",
    )
    _copy_csv(
        cur,
        "m2_previsions (reference, date_prevue, quantite_prevue, borne_inf, borne_sup, modele, date_calcul)",
        results_dir / "previsions_m4.csv",
    )
    _copy_csv(
        cur,
        "m2_metrics (reference, modele, status, selection_strategy, n_train, n_test, "
        "test_mae, test_rmse, test_mape, test_wape, zero_ratio, primary_metric_used, "
        "mlflow_run_id, mlflow_model_version)",
        results_dir / "metrics.csv",
    )

    cur.execute("LOCK TABLE categories, fournisseurs, produits, mouvements IN SHARE ROW EXCLUSIVE MODE")
    cur.execute("INSERT INTO categories (id, nom) SELECT source_id, nom FROM m2_categories ORDER BY source_id")
    cur.execute("SELECT setval(pg_get_serial_sequence('categories', 'id'), (SELECT COALESCE(MAX(id), 1) FROM categories))")
    cur.execute(
        """
        INSERT INTO fournisseurs (id, nom, contact, email, delai_moyen)
        SELECT source_id, nom, contact,
               CASE WHEN contact LIKE '%@%' THEN contact ELSE NULL END,
               delai_moyen
        FROM m2_fournisseurs
        ORDER BY source_id
        """
    )
    cur.execute("SELECT setval(pg_get_serial_sequence('fournisseurs', 'id'), (SELECT COALESCE(MAX(id), 1) FROM fournisseurs))")
    cur.execute(
        """
        INSERT INTO produits (reference, designation, id_categorie, id_fournisseur,
                              prix_unitaire, unite, delai_livraison, stock_actuel)
        SELECT p.reference, p.designation, p.source_categorie, p.source_fournisseur,
               p.prix_unitaire, p.unite, p.delai_livraison, 0
        FROM m2_produits p
        ORDER BY p.reference
        """
    )
    require(cur.rowcount == report["produits"], "Tous les produits n'ont pas été insérés.")

    _insert_movements(cur, report)

    # Demande journalière nettoyée M2 : uniquement les jours à demande positive.
    cur.execute(
        """
        INSERT INTO produits_demande_nettoyee (id_produit)
        SELECT DISTINCT p.id
        FROM m2_demandes d
        JOIN produits p ON p.reference = d.reference
        """
    )
    cur.execute(
        """
        INSERT INTO demandes_journalieres (id_produit, date_demande, quantite)
        SELECT p.id, d.date_demande, d.quantite
        FROM m2_demandes d
        JOIN produits p ON p.reference = d.reference
        WHERE d.quantite > 0
        ON CONFLICT (id_produit, date_demande) DO NOTHING
        """
    )
    require(
        cur.rowcount == report["demandes_positives"],
        f"Demandes insérées ({cur.rowcount}) différentes du rapport ({report['demandes_positives']}).",
    )

    cur.execute(
        """
        INSERT INTO previsions (id_produit, date_prevue, quantite_prevue, borne_inf,
                                borne_sup, modele, date_calcul)
        SELECT p.id, f.date_prevue, f.quantite_prevue, f.borne_inf, f.borne_sup,
               f.modele, f.date_calcul
        FROM m2_previsions f
        JOIN produits p ON p.reference = f.reference
        ON CONFLICT (id_produit, date_prevue, date_calcul) DO NOTHING
        """
    )
    require(
        cur.rowcount == report["previsions"],
        f"Prévisions insérées ({cur.rowcount}) différentes du rapport ({report['previsions']}).",
    )

    cur.execute(
        """
        INSERT INTO evaluations_modeles (id_produit, modele, mae, rmse, wape, mape,
                                         selectionne, date_calcul)
        SELECT p.id,
               m.modele,
               NULLIF(m.test_mae, '')::NUMERIC(12,4),
               NULLIF(m.test_rmse, '')::NUMERIC(12,4),
               NULLIF(m.test_wape, '')::NUMERIC(14,4),
               NULLIF(m.test_mape, '')::NUMERIC(14,4),
               TRUE,
               NOW()
        FROM m2_metrics m
        JOIN produits p ON p.reference = m.reference
        """
    )
    require(
        cur.rowcount == report["metriques"],
        f"Métriques insérées ({cur.rowcount}) différentes du rapport ({report['metriques']}).",
    )


def ensure_admin(cur) -> None:
    """Crée le premier administrateur si aucun utilisateur n'existe."""
    import bcrypt

    cur.execute("SELECT COUNT(*) FROM utilisateurs")
    if cur.fetchone()[0] > 0:
        return
    email = (os.getenv("ADMIN_EMAIL") or "admin@stock.local").strip().lower()
    name = (os.getenv("ADMIN_NAME") or "Administrateur").strip()
    password = os.getenv("ADMIN_PASSWORD") or ""
    generated = not bool(password)
    if generated:
        password = secrets.token_urlsafe(16)
    password_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    cur.execute(
        """
        INSERT INTO utilisateurs (nom, email, mot_de_passe_hache, role, actif)
        VALUES (%s, %s, %s, 'admin', TRUE)
        """,
        (name, email, password_hash),
    )
    if generated:
        print(
            f"[admin] Compte administrateur créé : {email} / mot de passe initial généré : {password}",
            flush=True,
        )
    else:
        print(f"[admin] Compte administrateur créé : {email} (mot de passe issu de ADMIN_PASSWORD).", flush=True)


def apply_import(
    dataset_dir: Path,
    results_dir: Path,
    report: dict,
    *,
    if_empty: bool,
    reset: bool,
) -> None:
    try:
        import psycopg2
        from dotenv import load_dotenv
    except ImportError as exc:  # pragma: no cover
        raise ImportErrorM2(
            "Installe les dépendances : pip install psycopg2-binary python-dotenv bcrypt"
        ) from exc
    load_dotenv(ROOT / ".env")
    url = os.getenv("DATABASE_URL")
    require(bool(url), "DATABASE_URL absent. Configure le fichier .env du projet.")
    url = url.replace("postgresql+psycopg2://", "postgresql://", 1)

    conn = psycopg2.connect(url, connect_timeout=10)
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM produits")
                existing = cur.fetchone()[0]
                if existing and not reset:
                    if if_empty:
                        print(
                            f"Import ignoré : {existing} produit(s) déjà présents dans PostgreSQL.",
                            flush=True,
                        )
                        ensure_admin(cur)
                        return
                    raise ImportErrorM2(
                        "Des produits existent déjà dans PostgreSQL. "
                        "Utilisez --if-empty pour conserver les données existantes "
                        "ou --reset-data pour réimporter le dataset réel."
                    )
                if reset:
                    cur.execute(
                        """
                        TRUNCATE alertes, recommandations, parametres_m4, previsions,
                                 evaluations_modeles, demandes_journalieres,
                                 produits_demande_nettoyee, mouvements, produits,
                                 categories, fournisseurs
                        RESTART IDENTITY CASCADE
                        """
                    )
                    print("Tables de données réinitialisées (utilisateurs et journal conservés).", flush=True)
                import_data(cur, dataset_dir, results_dir, report)
                ensure_admin(cur)
        print(
            f"IMPORT TERMINÉ : {report['produits']} produits, {report['mouvements']} mouvements, "
            f"{report['demandes_positives']} demandes nettoyées, {report['previsions']} prévisions, "
            f"{report['metriques']} métriques.",
            flush=True,
        )
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-dir", type=Path, default=ROOT / "dataset")
    parser.add_argument("--results-dir", type=Path, default=ROOT / "results")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-only", action="store_true", help="Validation seule (par défaut)")
    mode.add_argument("--apply", action="store_true", help="Import réel dans PostgreSQL")
    parser.add_argument("--if-empty", action="store_true", help="Ne rien faire si des produits existent déjà")
    parser.add_argument("--reset-data", action="store_true", help="Vider les tables de données avant import")
    parser.add_argument("--report", type=Path, help="Écrire le rapport de validation en JSON")
    args = parser.parse_args(argv)
    if args.if_empty and not args.apply:
        parser.error("--if-empty nécessite --apply")
    if args.reset_data and not args.apply:
        parser.error("--reset-data nécessite --apply")
    try:
        report = validate_dataset(args.dataset_dir, args.results_dir)
        print(json.dumps(report, indent=2, ensure_ascii=False), flush=True)
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(
                json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
        if args.apply:
            apply_import(
                args.dataset_dir,
                args.results_dir,
                report,
                if_empty=args.if_empty,
                reset=args.reset_data,
            )
        else:
            print("Validation seule : aucune écriture PostgreSQL.")
    except Exception as exc:
        print(f"ERREUR : {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
