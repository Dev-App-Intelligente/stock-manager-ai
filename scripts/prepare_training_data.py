import hashlib
import json
import shutil
from pathlib import Path
from zipfile import ZipFile

archive = Path("data/M2_donnees_entrainement.zip")
report = Path("reports/validation_ml.json")
output = Path("data/prepared/training_data.csv")

# Verification du rapport de validation
validation = json.loads(report.read_text(encoding="utf-8"))

if validation["validation"] != "OK":
    raise ValueError("Les donnees ML ne sont pas validees.")

# Verification de l'integrite de l'archive
sha256 = hashlib.sha256(archive.read_bytes()).hexdigest()

if sha256 != validation["training_sha256"]:
    raise ValueError("Archive differente de la version validee.")

# Extraction du dataset d'entrainement
output.parent.mkdir(parents=True, exist_ok=True)

with ZipFile(archive) as z:
    with z.open("training_data.csv") as source:
        with output.open("wb") as destination:
            shutil.copyfileobj(source, destination)

print(f"Dataset prepare : {output}")
print("Preparation terminee avec succes.")