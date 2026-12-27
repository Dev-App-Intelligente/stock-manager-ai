"""Contrôles reproductibles des entrées ML M2 (sans modification des CSV)."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from collections import Counter
from datetime import date
from itertools import zip_longest
from pathlib import Path
from zipfile import ZipFile


def require(condition, message):
    if not condition:
        raise ValueError(message)


def reader(archive, filename, required):
    stream = io.TextIOWrapper(archive.open(filename), encoding="utf-8-sig", newline="")
    result = csv.DictReader(stream)
    require(result.fieldnames is not None and set(required).issubset(result.fieldnames),
            f"Colonnes manquantes dans {filename}")
    return stream, result


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate(stock, features, training, stock_report):
    stock_validation = json.loads(stock_report.read_text(encoding="utf-8"))
    require(stock_validation.get("validation") == "OK", "La validation du stock doit réussir avant les contrôles ML.")
    require(stock_validation["archive_sha256"] == sha256(stock), "Le rapport stock ne correspond pas à l'archive.")
    with ZipFile(stock) as z:
        stream, rows = reader(z, "produits.csv", ["reference"])
        with stream:
            product_refs = {r["reference"] for r in rows}
    require(len(product_refs) == stock_validation["produits"], "Nombre de produits incohérent.")

    n = 0
    refs = set()
    previous = first = last = None
    clipped_days = Counter()
    clipped_units = Counter()
    with ZipFile(features) as zf, ZipFile(training) as zt:
        a, frows = reader(zf, "features_journalieres.csv", ["reference_produit", "date", "quantite_vendue"])
        b, trows = reader(zt, "training_data.csv", ["product_id", "date", "demand"])
        c, rrows = reader(zt, "training_data_raw.csv", ["product_id", "date", "demand"])
        with a, b, c:
            for f, t, raw in zip_longest(frows, trows, rrows):
                n += 1
                require(f is not None and t is not None and raw is not None, "Volumes différents entre les trois fichiers.")
                key = (t["product_id"], t["date"])
                require(key == (f["reference_produit"], f["date"]) == (raw["product_id"], raw["date"]),
                        f"Clés produit/date différentes à la ligne {n}.")
                require(previous is None or key > previous, f"Clé dupliquée ou ordre incorrect : {key}.")
                previous = key
                require(key[0] in product_refs, f"Référence inconnue dans le stock : {key[0]}")
                current = date.fromisoformat(key[1])
                first = current if first is None else min(first, current)
                last = current if last is None else max(last, current)
                clean, original, sold = int(t["demand"]), int(raw["demand"]), int(f["quantite_vendue"])
                require(0 <= clean <= original and original == sold, f"Demande incohérente : {key}.")
                if clean != original:
                    clipped_days[key[0]] += 1
                    clipped_units[key[0]] += original - clean
                refs.add(key[0])
        d, report_rows = reader(zt, "outliers_report.csv", ["product_id", "jours_ecretes", "unites_retirees"])
        declared = {}
        with d:
            for row in report_rows:
                ref = row["product_id"]
                require(ref not in declared, f"Référence répétée dans le rapport anomalies : {ref}")
                declared[ref] = (int(row["jours_ecretes"]), int(row["unites_retirees"]))
        expected = {ref: (clipped_days[ref], clipped_units[ref]) for ref in clipped_days}
        require(declared == expected, "Rapport d'anomalies incompatible avec les demandes corrigées.")

    require(n > 0, "Données d'entraînement vides.")
    return {
        "validation": "OK",
        "features_sha256": sha256(features),
        "training_sha256": sha256(training),
        "stock_sha256": stock_validation["archive_sha256"],
        "produits_stock": len(product_refs),
        "produits_forecasting": len(refs),
        "produits_sans_forecasting": len(product_refs - refs),
        "lignes_features": n,
        "lignes_entrainement": n,
        "lignes_entrainement_brut": n,
        "date_debut": first.isoformat(),
        "date_fin": last.isoformat(),
        "cles_produit_date_dupliquees": 0,
        "references_inconnues": 0,
        "demandes_negatives": 0,
        "jours_ecretes": sum(clipped_days.values()),
        "produits_avec_ecretage": len(clipped_days),
        "unites_retirees": sum(clipped_units.values()),
        "rapport_anomalies_coherent": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock", type=Path, default=Path("data/M2_donnees_stock.zip"))
    parser.add_argument("--features", type=Path, default=Path("data/M2_features.zip"))
    parser.add_argument("--training", type=Path, default=Path("data/M2_donnees_entrainement.zip"))
    parser.add_argument("--stock-report", type=Path, default=Path("reports/validation_stock.json"))
    parser.add_argument("--report", type=Path, default=Path("reports/validation_ml.json"))
    args = parser.parse_args()
    try:
        report = validate(args.stock, args.features, args.training, args.stock_report)
        args.report.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        args.report.write_text(payload, encoding="utf-8")
        print(payload, end="")
        return 0
    except Exception as exc:
        print(f"ERREUR : {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
