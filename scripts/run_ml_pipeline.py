"""Exécute le pipeline ML complet de bout en bout (DVC + MLflow).

Étapes enchaînées, identiques à ``dvc.yaml`` :

1. reconstruction des archives ZIP depuis le dataset extrait ;
2. validation du stock M2 ;
3. validation croisée des données ML M2 ;
4. préparation du dataset d'entraînement ;
5. entraînement M3 avec suivi MLflow + Model Registry + alias champion ;
6. évaluation agrégée ;
7. génération des prévisions M4 à partir des artefacts entraînés ;
8. vérification du cycle de vie MLflow (runs, versions, alias, chargement
   du modèle champion via le Model Registry).

Exemple ::

    python -m scripts.run_ml_pipeline \\
        --dataset-dir /data/dataset \\
        --tracking-uri http://stock_mlflow:5000 \\
        --export-dir /output
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from scripts.prepare_dvc_archives import build_archives

ROOT = Path(__file__).resolve().parents[1]
EXPORT_FILES = [
    "results/metrics.csv",
    "results/model_comparison.csv",
    "results/previsions_m4.csv",
    "reports/validation_stock.json",
    "reports/validation_ml.json",
    "reports/forecast_metrics.json",
    "reports/mlflow_lifecycle.json",
]


def _enabled(value: str | None, default: bool) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() not in {"0", "false", "no", "off"}


def _run_command(
    label: str, command: list[str], *, cwd: Path, env: dict[str, str]
) -> None:
    print(f"\n=== [{label}] {' '.join(command)}", flush=True)
    started = time.monotonic()
    subprocess.run(command, cwd=cwd, env=env, check=True)
    elapsed = time.monotonic() - started
    print(f"=== [{label}] terminé en {elapsed:.1f}s", flush=True)


def verify_lifecycle(
    work_dir: Path,
    *,
    tracking_uri: str,
    experiment: str,
    alias: str,
) -> dict:
    """Vérifie les runs, versions, alias et le chargement des champions."""
    import mlflow
    import pandas as pd

    from forecasting.mlflow_tracking import (
        load_registered_model,
        registered_model_name,
    )

    metrics_path = work_dir / "results" / "metrics.csv"
    metrics = pd.read_csv(metrics_path, dtype={"product_id": str})
    mlflow.set_tracking_uri(tracking_uri)
    client = mlflow.MlflowClient()
    found = client.get_experiment_by_name(experiment)
    if found is None:
        raise RuntimeError(f"Expérience MLflow introuvable : {experiment}")

    runs = client.search_runs([found.experiment_id], max_results=1000)
    batch_runs = [r for r in runs if r.data.tags.get("run_type") == "batch"]
    product_runs = [r for r in runs if r.data.tags.get("run_type") == "product"]
    if not batch_runs or not product_runs:
        raise RuntimeError("Runs MLflow batch ou produit manquants.")

    latest_batch = max(batch_runs, key=lambda r: r.info.start_time or 0)
    models: list[dict] = []
    for row in metrics.itertuples(index=False):
        product_id = str(row.product_id)
        model_name = registered_model_name(product_id)
        versions = client.search_model_versions(f"name='{model_name}'")
        if not versions:
            raise RuntimeError(f"Aucune version MLflow pour {model_name}.")
        champion = client.get_model_version_by_alias(model_name, alias)
        loaded = load_registered_model(
            product_id, alias=alias, tracking_uri=tracking_uri
        )
        preview = loaded.predict(pd.DataFrame({"horizon": [3]}))
        models.append(
            {
                "product_id": product_id,
                "selected_model": str(row.model),
                "model_name": model_name,
                "alias": alias,
                "champion_version": str(champion.version),
                "champion_run_id": champion.run_id,
                "champion_source": champion.source,
                "registered_versions": sorted(
                    int(v.version) for v in versions
                ),
                "forecast_preview_rows": int(len(preview)),
                "forecast_preview_first_date": str(
                    preview["date_prevue"].iloc[0]
                ),
            }
        )

    report = {
        "experiment": experiment,
        "experiment_id": found.experiment_id,
        "tracking_uri": tracking_uri,
        "n_batch_runs": len(batch_runs),
        "n_product_runs": len(product_runs),
        "latest_batch_run_id": latest_batch.info.run_id,
        "latest_batch_run_name": latest_batch.info.run_name,
        "latest_batch_metrics": dict(latest_batch.data.metrics),
        "models": models,
    }
    report_path = work_dir / "reports" / "mlflow_lifecycle.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report


def run_pipeline(
    *,
    dataset_dir: Path,
    work_dir: Path,
    mlflow_enabled: bool,
    tracking_uri: str | None,
    experiment: str,
    alias: str,
    run_name: str | None,
    export_dir: Path | None,
) -> dict:
    work_dir = work_dir.resolve()
    work_dir.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    existing_pythonpath = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{ROOT}{os.pathsep}{existing_pythonpath}"
        if existing_pythonpath
        else str(ROOT)
    )
    env["MLFLOW_ENABLED"] = "true" if mlflow_enabled else "false"
    env["MLFLOW_EXPERIMENT"] = experiment
    env["MLFLOW_MODEL_ALIAS"] = alias
    if tracking_uri:
        env["MLFLOW_TRACKING_URI"] = tracking_uri
    if run_name:
        env["MLFLOW_RUN_NAME"] = run_name

    print(
        f"=== [archives] dataset={dataset_dir} -> {work_dir / 'data'}",
        flush=True,
    )
    archives = build_archives(dataset_dir, work_dir / "data")
    print(json.dumps(archives, ensure_ascii=False, indent=2), flush=True)

    python = sys.executable
    commands: list[tuple[str, list[str]]] = [
        (
            "validation_stock",
            [
                python,
                str(ROOT / "scripts" / "import_anas.py"),
                "--archive",
                "data/M2_donnees_stock.zip",
                "--check-only",
                "--report",
                "reports/validation_stock.json",
            ],
        ),
        (
            "validation_ml",
            [python, str(ROOT / "scripts" / "validate_ml_data.py")],
        ),
        (
            "preparation_training",
            [python, str(ROOT / "scripts" / "prepare_training_data.py")],
        ),
        ("entrainement_modeles", [python, "-m", "scripts.train_dvc"]),
        (
            "evaluation_modeles",
            [python, str(ROOT / "scripts" / "evaluate_dvc.py")],
        ),
        (
            "generation_previsions",
            [
                python,
                str(ROOT / "scripts" / "generate_forecasts.py"),
                "--output",
                "results/previsions_m4.csv",
            ],
        ),
    ]
    for label, command in commands:
        _run_command(label, command, cwd=work_dir, env=env)

    lifecycle: dict | None = None
    if mlflow_enabled:
        if not tracking_uri:
            raise RuntimeError(
                "MLflow activé mais aucune URI de tracking fournie."
            )
        lifecycle = verify_lifecycle(
            work_dir,
            tracking_uri=tracking_uri,
            experiment=experiment,
            alias=alias,
        )

    if export_dir is not None:
        export_dir.mkdir(parents=True, exist_ok=True)
        copied: list[str] = []
        for relative in EXPORT_FILES:
            source = work_dir / relative
            if source.exists():
                destination = export_dir / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)
                copied.append(relative)
        print(
            f"\n=== [export] {len(copied)} fichier(s) copié(s) vers {export_dir}",
            flush=True,
        )

    summary = {
        "work_dir": str(work_dir),
        "mlflow_enabled": mlflow_enabled,
        "tracking_uri": tracking_uri,
        "export_dir": str(export_dir) if export_dir else None,
        "archives": archives,
        "lifecycle": lifecycle,
    }
    report_path = work_dir / "reports" / "pipeline_run.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return summary


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset-dir",
        type=Path,
        default=Path(os.getenv("DATASET_DIR", "dataset")),
        help="Répertoire du dataset M2 extrait (défaut : $DATASET_DIR ou dataset)",
    )
    parser.add_argument(
        "--work-dir",
        type=Path,
        default=Path("."),
        help="Répertoire de travail où sont écrits data/, artifacts/, results/, reports/",
    )
    parser.add_argument(
        "--tracking-uri",
        default=os.getenv("MLFLOW_TRACKING_URI"),
        help="URI de tracking MLflow",
    )
    parser.add_argument(
        "--experiment",
        default=os.getenv("MLFLOW_EXPERIMENT", "m3-demand-forecasting"),
        help="Nom de l'expérience MLflow",
    )
    parser.add_argument(
        "--alias",
        default=os.getenv("MLFLOW_MODEL_ALIAS", "champion"),
        help="Alias attribué aux versions enregistrées",
    )
    parser.add_argument("--run-name", default=os.getenv("MLFLOW_RUN_NAME"))
    parser.add_argument(
        "--export-dir",
        type=Path,
        default=(
            Path(os.environ["ML_PIPELINE_EXPORT_DIR"])
            if os.getenv("ML_PIPELINE_EXPORT_DIR")
            else None
        ),
        help="Répertoire optionnel où exporter résultats et rapports",
    )
    mlflow_group = parser.add_mutually_exclusive_group()
    mlflow_group.add_argument(
        "--mlflow", dest="mlflow", action="store_true", default=None
    )
    mlflow_group.add_argument(
        "--no-mlflow", dest="mlflow", action="store_false"
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    tracking_uri = args.tracking_uri
    env_default = _enabled(
        os.getenv("MLFLOW_ENABLED"),
        default=bool(tracking_uri),
    )
    mlflow_enabled = env_default if args.mlflow is None else bool(args.mlflow)
    if mlflow_enabled and not tracking_uri:
        tracking_uri = "sqlite:///mlflow.db"

    run_pipeline(
        dataset_dir=args.dataset_dir,
        work_dir=args.work_dir,
        mlflow_enabled=mlflow_enabled,
        tracking_uri=tracking_uri,
        experiment=args.experiment,
        alias=args.alias,
        run_name=args.run_name,
        export_dir=args.export_dir,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
