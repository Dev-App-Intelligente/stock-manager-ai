import csv
import json
import math
from pathlib import Path
from statistics import mean

source = Path("results/metrics.csv")
validation = Path("reports/validation_ml.json")
output = Path("reports/forecast_metrics.json")

# Chargement des resultats
with source.open(encoding="utf-8") as f:
    rows = list(csv.DictReader(f))

successful = [row for row in rows if row["status"] == "ok"]

if not successful:
    raise ValueError("Aucun entrainement valide.")

data = json.loads(validation.read_text(encoding="utf-8"))
total = int(data.get("produits_forecasting") or 0) if isinstance(data, dict) else 0
if total <= 0:
    raise ValueError(
        "reports/validation_ml.json ne contient pas 'produits_forecasting' "
        "(nombre de produits à prévoir)."
    )

metrics = {
    "produits_disponibles": total,
    "produits_evalues": len(rows),
    "entrainements_reussis": len(successful),
    "entrainements_echoues": len(rows) - len(successful),
    "couverture_pct": round(100 * len(successful) / total, 4),
}

# Calcul des moyennes en excluant les valeurs NaN
for metric in ["mae", "rmse", "mape", "wape"]:
    values = []

    for row in successful:
        try:
            value = float(row[f"test_{metric}"])
            if math.isfinite(value):
                values.append(value)
        except (ValueError, TypeError):
            pass

    metrics[f"{metric}_produits_valides"] = len(values)

    if values:
        metrics[f"{metric}_moyenne"] = round(mean(values), 6)

output.parent.mkdir(parents=True, exist_ok=True)

output.write_text(
    json.dumps(metrics, indent=2, allow_nan=False),
    encoding="utf-8",
)

print(json.dumps(metrics, indent=2))