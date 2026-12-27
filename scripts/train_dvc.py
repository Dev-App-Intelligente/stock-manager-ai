import os
from pathlib import Path

import pandas as pd
import yaml

from forecasting import mlflow_tracking
from forecasting.mlflow_tracking import dataset_fingerprint
from forecasting.train import TrainConfig, train_all

# Chargement des parametres DVC
params = yaml.safe_load(
    Path("params.yaml").read_text(encoding="utf-8")
)["training"]

# Chargement du dataset valide
dataset = Path("data/prepared/training_data.csv")

df = pd.read_csv(dataset, dtype={"product_id": str})

# Selection reproductible des produits
limit = params["max_products"]

if limit is not None:
    counts = df.groupby("product_id").size()
    products = counts[counts >= 180].sort_index().head(limit).index
    df = df[df["product_id"].isin(products)].copy()

expected_products = df["product_id"].nunique()

if expected_products == 0:
    raise ValueError("Aucun produit disponible pour l'entrainement.")

print(f"Produits a entrainer : {expected_products}")

# Configuration du module forecasting existant
config = TrainConfig(
    test_size=params["test_size"],
    validation_size=params["validation_size"],
    walk_forward_folds=params["folds"],
    walk_forward_horizon=params["fold_horizon"],
    random_state=params["random_state"],
    artifacts_dir=Path("artifacts/forecasting"),
    results_dir=Path("results"),
    mlflow_enabled=os.getenv("MLFLOW_ENABLED", "true").strip().lower()
    not in {"0", "false", "no", "off"},
    mlflow_tracking_uri=os.getenv("MLFLOW_TRACKING_URI"),
    mlflow_experiment=os.getenv(
        "MLFLOW_EXPERIMENT", mlflow_tracking.DEFAULT_EXPERIMENT
    ),
    mlflow_model_alias=os.getenv("MLFLOW_MODEL_ALIAS", "champion") or None,
    mlflow_run_name=os.getenv("MLFLOW_RUN_NAME") or None,
    n_jobs=max(1, int(os.getenv("TRAIN_N_JOBS", "1"))),
    **dataset_fingerprint(dataset),
)

# Entrainement et evaluation
report = train_all(df, config)

print(report.summary.to_string(index=False))

# Verification du resultat
if (
    len(report.summary) != expected_products
    or not report.summary["status"].eq("ok").all()
):
    raise RuntimeError("Certains entrainements ont echoue.")

print("Entrainement termine avec succes.")