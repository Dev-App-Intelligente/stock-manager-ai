#!/usr/bin/env python3
"""Validate Anas's M2 stock ZIP and optionally import it into M1 PostgreSQL."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
FILES = {
    "categories.csv": ["id_categorie", "categorie"],
    "fournisseurs.csv": ["id", "nom", "contact", "delai_moyen"],
    "produits.csv": ["reference", "designation", "categorie", "id_categorie",
                     "id_fournisseur", "prix_unitaire", "unite", "delai_livraison", "stock_actuel"],
    "mouvements.csv": ["reference_produit", "type", "quantite", "date", "commentaire"],
}
ZERO = Decimal("0")


class ImportErrorM2(ValueError):
    pass


def rows(archive, filename):
    with io.TextIOWrapper(archive.open(filename), encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != FILES[filename]:
            raise ImportErrorM2(f"Colonnes inattendues dans {filename}: {reader.fieldnames}")
        for line, row in enumerate(reader, 2):
            if None in row or None in row.values():
                raise ImportErrorM2(f"{filename}:{line}: nombre de colonnes incorrect")
            yield line, row


def require(condition, message):
    if not condition:
        raise ImportErrorM2(message)


def integer(value, label, minimum=0):
    try:
        n = int(value)
    except (ValueError, TypeError) as error:
        raise ImportErrorM2(f"{label}: entier invalide ({value!r})") from error
    require(minimum <= n <= 2147483647, f"{label}: hors limites")
    return n


def numeric(value, label, *, positive=False):
    try:
        n = Decimal(value)
    except (InvalidOperation, TypeError) as error:
        raise ImportErrorM2(f"{label}: nombre invalide ({value!r})") from error
    require(n.is_finite() and (n > 0 if positive else n >= 0)
            and n <= Decimal("9999999999.99") and n == n.quantize(Decimal(".01")),
            f"{label}: valeur incompatible avec NUMERIC(12,2)")
    return n


def bounded(value, max_length, label, *, required=True):
    require((not required or bool(value.strip())) and len(value) <= max_length and "\x00" not in value,
            f"{label}: texte vide, trop long ou invalide")
    return value


def validate_archive(path):
    categories, suppliers, products = {}, {}, {}
    category_names, supplier_names = set(), set()
    movement_counts = Counter()
    balances = defaultdict(lambda: ZERO)
    first_date = last_date = None
    with ZipFile(path) as archive:
        for filename in FILES:
            require(archive.namelist().count(filename) == 1, f"Fichier absent ou ambigu : {filename}")

        for line, row in rows(archive, "categories.csv"):
            key = integer(row["id_categorie"], f"categories:{line}", 1)
            name = bounded(row["categorie"], 100, f"categories:{line}")
            require(key not in categories and name not in category_names, f"Catégorie dupliquée : {key}")
            categories[key] = name
            category_names.add(name)

        for line, row in rows(archive, "fournisseurs.csv"):
            key = integer(row["id"], f"fournisseurs:{line}", 1)
            name = bounded(row["nom"], 150, f"fournisseurs:{line}")
            bounded(row["contact"], 150, f"fournisseurs:{line}:contact", required=False)
            integer(row["delai_moyen"], f"fournisseurs:{line}:delai_moyen")
            require(key not in suppliers and name not in supplier_names, f"Fournisseur dupliqué : {key}")
            suppliers[key] = name
            supplier_names.add(name)

        for line, row in rows(archive, "produits.csv"):
            ref = bounded(row["reference"], 50, f"produits:{line}:reference")
            bounded(row["designation"], 200, f"produits:{line}:designation")
            bounded(row["unite"], 20, f"produits:{line}:unite")
            cat = integer(row["id_categorie"], f"produits:{line}:categorie", 1)
            supplier = integer(row["id_fournisseur"], f"produits:{line}:fournisseur", 1)
            require(cat in categories and categories[cat] == row["categorie"],
                    f"{ref}: catégorie inconnue ou incohérente")
            require(supplier in suppliers, f"{ref}: fournisseur inconnu")
            require(ref not in products, f"Référence produit dupliquée : {ref}")
            numeric(row["prix_unitaire"], f"{ref}:prix_unitaire")
            integer(row["delai_livraison"], f"{ref}:delai_livraison")
            products[ref] = numeric(row["stock_actuel"], f"{ref}:stock_actuel")

        require(bool(categories and suppliers and products), "Référentiels vides.")
        for line, row in rows(archive, "mouvements.csv"):
            ref, kind = row["reference_produit"], row["type"]
            require(ref in products, f"mouvements:{line}: référence inconnue {ref}")
            require(kind in ("entree", "sortie", "retour"), f"mouvements:{line}: type invalide {kind}")
            q = numeric(row["quantite"], f"mouvements:{line}:quantite", positive=True)
            try:
                timestamp = datetime.fromisoformat(row["date"])
            except ValueError as error:
                raise ImportErrorM2(f"mouvements:{line}: date invalide") from error
            require(timestamp.tzinfo is None, f"mouvements:{line}: date avec fuseau non prise en charge")
            require("\x00" not in row["commentaire"], f"mouvements:{line}: commentaire invalide")
            if first_date is None or timestamp < first_date:
                first_date = timestamp
            if last_date is None or timestamp > last_date:
                last_date = timestamp
            balances[ref] += -q if kind == "sortie" else q
            require(ZERO <= balances[ref] <= Decimal("9999999999.99"),
                    f"mouvements:{line}: stock hors limites pour {ref}: {balances[ref]}")
            movement_counts[kind] += 1

        differences = [ref for ref, stock in products.items() if balances[ref] != stock]
        require(not differences, f"Stock final incohérent pour {len(differences)} produits : {differences[:5]}")
        require(sum(movement_counts.values()) > 0, "Aucun mouvement.")

    with open(path, "rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return {
        "archive_sha256": digest,
        "categories": len(categories),
        "fournisseurs": len(suppliers),
        "produits": len(products),
        "mouvements": sum(movement_counts.values()),
        "mouvements_par_type": dict(sorted(movement_counts.items())),
        "stock_total": str(sum(products.values(), ZERO)),
        "date_debut": first_date.isoformat(sep=" "),
        "date_fin": last_date.isoformat(sep=" "),
        "ecarts_stock": len(differences),
        "stocks_negatifs": 0,
        "validation": "OK",
    }


STAGING = """
CREATE TEMP TABLE m2_categories (
    source_id INTEGER PRIMARY KEY, nom VARCHAR(100) UNIQUE NOT NULL
) ON COMMIT DROP;
CREATE TEMP TABLE m2_fournisseurs (
    source_id INTEGER PRIMARY KEY, nom VARCHAR(150) UNIQUE NOT NULL,
    contact VARCHAR(150), delai_moyen INTEGER NOT NULL
) ON COMMIT DROP;
CREATE TEMP TABLE m2_produits (
    reference VARCHAR(50) PRIMARY KEY, designation VARCHAR(200) NOT NULL,
    categorie VARCHAR(100) NOT NULL, source_categorie INTEGER NOT NULL,
    source_fournisseur INTEGER NOT NULL, prix_unitaire NUMERIC(12,2) NOT NULL,
    unite VARCHAR(20) NOT NULL, delai_livraison INTEGER NOT NULL,
    stock_attendu NUMERIC(12,2) NOT NULL
) ON COMMIT DROP;
CREATE TEMP TABLE m2_mouvements (
    ligne BIGSERIAL PRIMARY KEY, reference VARCHAR(50) NOT NULL,
    type VARCHAR(20) NOT NULL, quantite NUMERIC(12,2) NOT NULL,
    date_mouvement TIMESTAMP NOT NULL, commentaire TEXT
) ON COMMIT DROP;
"""

COPY_TARGETS = {
    "categories.csv": "m2_categories (source_id, nom)",
    "fournisseurs.csv": "m2_fournisseurs (source_id, nom, contact, delai_moyen)",
    "produits.csv": "m2_produits (reference, designation, categorie, source_categorie, source_fournisseur, prix_unitaire, unite, delai_livraison, stock_attendu)",
    "mouvements.csv": "m2_mouvements (reference, type, quantite, date_mouvement, commentaire)",
}


TRIGGER_ENABLED = """
    SELECT tgenabled IN ('O','A') FROM pg_trigger
    WHERE tgrelid = 'mouvements'::regclass AND tgname = 'trg_maj_stock' AND NOT tgisinternal
"""


def insert_movements_fast(cur, report):
    """Bulk import: one INSERT, then stocks rebuilt by SQL aggregation.

    The stock trigger is disabled only inside the current transaction (ALTER TABLE
    is transactional in PostgreSQL): on any error the ROLLBACK restores it, and on
    success it is re-enabled and checked before COMMIT. Concurrent writes are
    impossible because the caller already holds a SHARE ROW EXCLUSIVE lock.
    Other constraints (FK, CHECK, immutability trigger) stay active.
    """
    cur.execute("ALTER TABLE mouvements DISABLE TRIGGER trg_maj_stock")
    print("Mode rapide : trigger trg_maj_stock suspendu dans la transaction.", flush=True)

    # Single set-based insert; ORDER BY keeps ids in the CSV chronological order.
    cur.execute("""
        INSERT INTO mouvements (id_produit, type, quantite, date_mouvement, commentaire)
        SELECT p.id, m.type, m.quantite, m.date_mouvement, m.commentaire
        FROM m2_mouvements m JOIN produits p ON p.reference = m.reference
        ORDER BY m.ligne
    """)
    require(cur.rowcount == report["mouvements"], "Mouvement non mappé : import annulé.")
    print(f"Mouvements insérés en masse : {cur.rowcount:,}", flush=True)

    # Same rule as the trigger: the stock never goes negative, in insertion order.
    cur.execute("""
        SELECT COUNT(*) FROM (
            SELECT SUM(CASE WHEN m.type = 'sortie' THEN -m.quantite ELSE m.quantite END)
                   OVER (PARTITION BY m.id_produit ORDER BY m.id) AS solde
            FROM mouvements m JOIN produits p ON p.id = m.id_produit
            JOIN m2_produits s ON s.reference = p.reference
        ) soldes WHERE solde < 0
    """)
    negatives = cur.fetchone()[0]
    require(negatives == 0, f"{negatives} soldes intermédiaires négatifs : import annulé.")

    # Stocks computed from the movements actually inserted (products start at 0).
    cur.execute("""
        UPDATE produits p
           SET stock_actuel = p.stock_actuel + agg.delta
          FROM (
              SELECT m.id_produit,
                     SUM(CASE WHEN m.type = 'sortie' THEN -m.quantite ELSE m.quantite END) AS delta
              FROM mouvements m JOIN produits pr ON pr.id = m.id_produit
              JOIN m2_produits s ON s.reference = pr.reference
              GROUP BY m.id_produit
          ) agg
         WHERE p.id = agg.id_produit
    """)
    print(f"Stocks recalculés par agrégation : {cur.rowcount:,} produits", flush=True)

    cur.execute("ALTER TABLE mouvements ENABLE TRIGGER trg_maj_stock")
    cur.execute(TRIGGER_ENABLED)
    state = cur.fetchone()
    require(state is not None and state[0], "Trigger trg_maj_stock non restauré : import annulé.")
    print("Trigger trg_maj_stock réactivé avant COMMIT.", flush=True)


def apply_import(archive_path, report, mapping_path, batch_size, fast=False):
    # Imports only in apply mode: validation works with Python standard library.
    try:
        import psycopg2
        from dotenv import load_dotenv
    except ImportError as error:
        raise ImportErrorM2("Installe les dépendances : python -m pip install -r backend/requirements.txt") from error
    load_dotenv(ROOT / ".env")
    url = os.environ.get("DATABASE_URL")
    require(bool(url), "DATABASE_URL absent. Configure le fichier .env du projet.")
    url = url.replace("postgresql+psycopg2://", "postgresql://", 1)

    # Lock writes during the import; keep all changes in one transaction.
    conn = psycopg2.connect(url, connect_timeout=10)
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(STAGING)
                with ZipFile(archive_path) as archive:
                    for filename, target in COPY_TARGETS.items():
                        with archive.open(filename) as stream:
                            cur.copy_expert(
                                f"COPY {target} FROM STDIN WITH (FORMAT CSV, HEADER TRUE, ENCODING 'UTF8')",
                                stream,
                            )

                cur.execute("SELECT COUNT(*) FROM m2_mouvements")
                require(cur.fetchone()[0] == report["mouvements"], "Volume staging différent du CSV validé.")
                cur.execute("LOCK TABLE categories, fournisseurs, produits, mouvements IN SHARE ROW EXCLUSIVE MODE")
                cur.execute("""
                    SELECT tgname FROM pg_trigger
                    WHERE tgrelid = 'mouvements'::regclass AND tgname = 'trg_maj_stock'
                      AND tgenabled IN ('O','A') AND NOT tgisinternal
                """)
                require(cur.fetchone() is not None, "Trigger trg_maj_stock absent ou désactivé : import annulé.")
                cur.execute("SELECT reference FROM produits JOIN m2_produits USING (reference) LIMIT 5")
                existing = cur.fetchall()
                require(not existing,
                        f"Des produits d'Anas existent déjà ({existing}). Import arrêté pour éviter les doublons.")

                cur.execute("INSERT INTO categories (nom) SELECT nom FROM m2_categories ORDER BY source_id ON CONFLICT (nom) DO NOTHING")
                cur.execute("""
                    INSERT INTO fournisseurs (nom, contact, email, delai_moyen)
                    SELECT nom, contact, CASE WHEN contact LIKE '%@%' THEN contact ELSE NULL END, delai_moyen
                    FROM m2_fournisseurs ORDER BY source_id ON CONFLICT (nom) DO NOTHING
                """)
                cur.execute("""
                    INSERT INTO produits (reference, designation, id_categorie, id_fournisseur,
                        prix_unitaire, unite, delai_livraison, stock_actuel)
                    SELECT p.reference, p.designation, c.id, f.id, p.prix_unitaire, p.unite, p.delai_livraison, 0
                    FROM m2_produits p
                    JOIN m2_categories csrc ON csrc.source_id = p.source_categorie
                    JOIN categories c ON c.nom = csrc.nom
                    JOIN m2_fournisseurs fsrc ON fsrc.source_id = p.source_fournisseur
                    JOIN fournisseurs f ON f.nom = fsrc.nom
                    ORDER BY p.reference
                """)
                require(cur.rowcount == report["produits"], "Tous les produits n'ont pas été mappés.")

                if fast:
                    insert_movements_fast(cur, report)
                else:
                    # CSV row order is preserved; all source stock is rebuilt by the trigger.
                    for start in range(1, report["mouvements"] + 1, batch_size):
                        end = min(start + batch_size - 1, report["mouvements"])
                        cur.execute("""
                            INSERT INTO mouvements (id_produit, type, quantite, date_mouvement, commentaire)
                            SELECT p.id, m.type, m.quantite, m.date_mouvement, m.commentaire
                            FROM m2_mouvements m JOIN produits p ON p.reference = m.reference
                            WHERE m.ligne BETWEEN %s AND %s ORDER BY m.ligne
                        """, (start, end))
                        require(cur.rowcount == end - start + 1, "Mouvement non mappé : import annulé.")
                        if end == report["mouvements"] or end // 100000 != (start - 1) // 100000:
                            print(f"Mouvements traités : {end:,}/{report['mouvements']:,}", flush=True)

                cur.execute("""
                    SELECT COUNT(*), COALESCE(SUM(p.stock_actuel), 0),
                           COUNT(*) FILTER (WHERE p.stock_actuel <> s.stock_attendu)
                    FROM m2_produits s JOIN produits p USING (reference)
                """)
                count, total, differences = cur.fetchone()
                require(count == report["produits"] and differences == 0 and total == Decimal(report["stock_total"]),
                        f"Contrôle PostgreSQL échoué : {differences} stocks différents. Transaction annulée.")
                cur.execute("""
                    SELECT COUNT(*) FROM mouvements m JOIN produits p ON p.id = m.id_produit
                    JOIN m2_produits s ON s.reference = p.reference
                """)
                require(cur.fetchone()[0] == report["mouvements"], "Volume final des mouvements incorrect.")
                # Last safeguard, whatever the mode: never COMMIT with the stock trigger off.
                cur.execute(TRIGGER_ENABLED)
                state = cur.fetchone()
                require(state is not None and state[0], "Trigger trg_maj_stock inactif avant COMMIT : import annulé.")
                cur.execute("""
                    SELECT p.reference, p.id FROM produits p JOIN m2_produits s USING (reference)
                    ORDER BY p.reference
                """)
                mapping = cur.fetchall()
        # Context exits successfully only after COMMIT.
    finally:
        conn.close()

    print("IMPORT VALIDÉ ET COMMITTÉ : les stocks correspondent exactement.")
    mapping_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = mapping_path.with_suffix(mapping_path.suffix + ".tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["reference_produit", "id_produit"])
            writer.writerows(mapping)
        temporary.replace(mapping_path)
    except OSError:
        print("Import committé, mais export CSV du mapping impossible. Ne relance pas l'import.", file=sys.stderr)
        raise
    print(f"Mapping exporté : {mapping_path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ROOT / "data" / "M2_donnees_stock.zip")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-only", action="store_true", help="Validation sans connexion PostgreSQL (par défaut)")
    mode.add_argument("--apply", action="store_true", help="Exécution réelle, atomique et non destructive")
    parser.add_argument("--report", type=Path, help="Rapport JSON reproductible de la validation")
    parser.add_argument("--mapping", type=Path, default=ROOT / "data" / "mapping_produits.csv")
    parser.add_argument("--batch-size", type=int, default=10000)
    parser.add_argument("--fast", action="store_true",
                        help="Avec --apply : insertion en masse et stocks recalculés par agrégation SQL "
                             "(trigger de stock suspendu dans la transaction puis restauré avant COMMIT)")
    args = parser.parse_args()
    if args.fast and not args.apply:
        parser.error("--fast nécessite --apply")
    try:
        require(1 <= args.batch_size <= 100000, "batch-size doit être compris entre 1 et 100000")
        report = validate_archive(args.archive)
        print(json.dumps(report, indent=2, ensure_ascii=False), flush=True)
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if args.apply:
            apply_import(args.archive, report, args.mapping, args.batch_size, fast=args.fast)
        else:
            print("Validation seule : aucune connexion ni modification PostgreSQL.")
    except Exception as error:
        print(f"ERREUR : {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
