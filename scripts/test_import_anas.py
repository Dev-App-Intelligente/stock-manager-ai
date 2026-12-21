"""Tests hors BDD : python scripts/test_import_anas.py."""
import csv
import io
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from import_anas import FILES, ImportErrorM2, validate_archive


class TestStockValidation(unittest.TestCase):
    def fixture(self, path, *, expected=9, movements=None, supplier=1):
        if movements is None:
            movements = [
                ["001A", "entree", 10, "2009-12-01 00:00:00", "Stock initial"],
                ["001A", "sortie", 3, "2009-12-02 00:00:00", "Vente"],
                ["001A", "retour", 2, "2009-12-03 00:00:00", "Retour"],
            ]
        contents = {
            "categories.csv": [[1, "Papeterie"]],
            "fournisseurs.csv": [[1, "Fournisseur A", "a@example.test", 7]],
            "produits.csv": [["001A", "Stylo", "Papeterie", 1, supplier, "1.25", "piece", 7, expected]],
            "mouvements.csv": movements,
        }
        with ZipFile(path, "w") as archive:
            for name, values in contents.items():
                s = io.StringIO(newline="")
                writer = csv.writer(s)
                writer.writerow(FILES[name])
                writer.writerows(values)
                archive.writestr(name, s.getvalue())

    def test_valid_and_return_adds_stock(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "data.zip"
            self.fixture(path)
            r = validate_archive(path)
            self.assertEqual(r["stock_total"], "9")
            self.assertEqual(r["mouvements"], 3)
            self.assertEqual(r["ecarts_stock"], 0)

    def test_final_mismatch(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "data.zip"
            self.fixture(path, expected=8)
            with self.assertRaisesRegex(ImportErrorM2, "Stock final incohérent"):
                validate_archive(path)

    def test_negative_intermediate_stock_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "data.zip"
            self.fixture(path, expected=2, movements=[
                ["001A", "sortie", 3, "2009-12-01 00:00:00", "Vente"],
                ["001A", "entree", 5, "2009-12-02 00:00:00", "Réception"],
            ])
            with self.assertRaisesRegex(ImportErrorM2, "stock hors limites"):
                validate_archive(path)

    def test_unknown_supplier_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "data.zip"
            self.fixture(path, supplier=2)
            with self.assertRaisesRegex(ImportErrorM2, "fournisseur inconnu"):
                validate_archive(path)


if __name__ == "__main__":
    unittest.main(verbosity=2)
