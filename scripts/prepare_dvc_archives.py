"""Reconstruit les archives DVC M2 à partir du dataset extrait.

Le dataset réel est livré sous forme de CSV extraits (``M2_donnees_stock/``,
``M2_features/``, ``M2_donnees_entrainement/``) et non sous forme de ZIP.
Ce script recrée les trois archives attendues par ``dvc.yaml`` avec les CSV à
la racine de chaque archive, de manière déterministe (horodatage fixe) :

* ``data/M2_donnees_stock.zip``
* ``data/M2_features.zip``
* ``data/M2_donnees_entrainement.zip``

Exemple ::

    python scripts/prepare_dvc_archives.py --dataset-dir dataset --output-dir data
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Sequence
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

# Horodatage fixe pour garantir des archives reproductibles (md5 stable).
FIXED_DATE_TIME = (2024, 1, 1, 0, 0, 0)

ARCHIVES: dict[str, list[str]] = {
    "M2_donnees_stock.zip": [
        "M2_donnees_stock/categories.csv",
        "M2_donnees_stock/fournisseurs.csv",
        "M2_donnees_stock/produits.csv",
        "M2_donnees_stock/mouvements.csv",
    ],
    "M2_features.zip": [
        "M2_features/features_journalieres.csv",
    ],
    "M2_donnees_entrainement.zip": [
        "M2_donnees_entrainement/training_data.csv",
        "M2_donnees_entrainement/training_data_raw.csv",
        "M2_donnees_entrainement/outliers_report.csv",
    ],
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_archive(source_root: Path, relative_files: Sequence[str], target: Path) -> dict:
    target.parent.mkdir(parents=True, exist_ok=True)
    missing = [rel for rel in relative_files if not (source_root / rel).is_file()]
    if missing:
        raise FileNotFoundError(
            "Fichiers source manquants dans "
            f"{source_root} : {', '.join(missing)}"
        )

    with ZipFile(
        target, mode="w", compression=ZIP_DEFLATED, compresslevel=6
    ) as archive:
        for rel in relative_files:
            source = source_root / rel
            info = ZipInfo(filename=source.name, date_time=FIXED_DATE_TIME)
            info.compress_type = ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, source.read_bytes(), compresslevel=6)

    return {
        "path": str(target),
        "members": [Path(rel).name for rel in relative_files],
        "size": target.stat().st_size,
        "sha256": _sha256(target),
    }


def build_archives(
    dataset_dir: Path, output_dir: Path, *, only: Sequence[str] | None = None
) -> dict[str, dict]:
    """Construit les archives demandées et retourne leurs métadonnées."""
    dataset_dir = Path(dataset_dir)
    output_dir = Path(output_dir)
    if not dataset_dir.is_dir():
        raise FileNotFoundError(f"Dossier dataset introuvable : {dataset_dir}")

    selected = list(ARCHIVES) if only is None else list(only)
    unknown = [name for name in selected if name not in ARCHIVES]
    if unknown:
        raise ValueError(f"Archive(s) inconnue(s) : {', '.join(unknown)}")

    report: dict[str, dict] = {}
    for archive_name in selected:
        report[archive_name] = _write_archive(
            dataset_dir, ARCHIVES[archive_name], output_dir / archive_name
        )
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset-dir",
        type=Path,
        default=Path("dataset"),
        help="Répertoire contenant les CSV extraits M2",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data"),
        help="Répertoire de destination des archives ZIP",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=None,
        help="Chemin optionnel d'un rapport JSON des archives générées",
    )
    args = parser.parse_args(argv)

    report = build_archives(args.dataset_dir, args.output_dir)
    payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.report is not None:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(payload, encoding="utf-8")
    print(payload, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
