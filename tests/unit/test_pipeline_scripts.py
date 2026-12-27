"""Tests des scripts d'orchestration MLOps (archives, pipeline, promotion)."""

from __future__ import annotations

import json
from pathlib import Path
from zipfile import ZipFile

from scripts.prepare_dvc_archives import ARCHIVES, build_archives
from scripts.run_ml_pipeline import _enabled, parse_args


def _make_dataset(root: Path) -> Path:
    files = {
        "M2_donnees_stock/categories.csv": "id_categorie,categorie\n1,Cat\n",
        "M2_donnees_stock/fournisseurs.csv": "id,nom,contact,delai_moyen\n1,Four,contact@test,3\n",
        "M2_donnees_stock/produits.csv": (
            "reference,designation,categorie,id_categorie,id_fournisseur,"
            "prix_unitaire,unite,delai_livraison,stock_actuel\n"
            "P1,Produit,Cat,1,1,10.00,unite,5,10\n"
        ),
        "M2_donnees_stock/mouvements.csv": (
            "reference_produit,type,quantite,date,commentaire\n"
            "P1,entree,10,2024-01-01,ok\n"
        ),
        "M2_features/features_journalieres.csv": "reference_produit,date\nP1,2024-01-01\n",
        "M2_donnees_entrainement/training_data.csv": "product_id,date,demand\nP1,2024-01-01,1\n",
        "M2_donnees_entrainement/training_data_raw.csv": "product_id,date,demand\nP1,2024-01-01,1\n",
        "M2_donnees_entrainement/outliers_report.csv": (
            "product_id,jours_ecretes,unites_retirees\nP1,0,0\n"
        ),
    }
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return root


def test_build_archives_places_csv_at_root_and_is_deterministic(tmp_path):
    dataset = _make_dataset(tmp_path / "dataset")
    output = tmp_path / "data"

    first = build_archives(dataset, output)
    second = build_archives(dataset, output)

    assert set(first) == set(ARCHIVES)
    assert first == second
    assert first["M2_donnees_stock.zip"]["members"] == [
        "categories.csv",
        "fournisseurs.csv",
        "produits.csv",
        "mouvements.csv",
    ]
    assert first["M2_donnees_entrainement.zip"]["members"] == [
        "training_data.csv",
        "training_data_raw.csv",
        "outliers_report.csv",
    ]
    with ZipFile(output / "M2_donnees_stock.zip") as archive:
        assert sorted(archive.namelist()) == sorted(
            first["M2_donnees_stock.zip"]["members"]
        )
        assert archive.read("produits.csv").decode("utf-8").startswith("reference,")


def test_build_archives_reports_missing_files(tmp_path):
    dataset = _make_dataset(tmp_path / "dataset")
    (dataset / "M2_features" / "features_journalieres.csv").unlink()

    try:
        build_archives(dataset, tmp_path / "data")
    except FileNotFoundError as exc:
        assert "features_journalieres.csv" in str(exc)
    else:  # pragma: no cover - le test doit échouer si aucune erreur n'est levée
        raise AssertionError("FileNotFoundError attendu")


def test_pipeline_cli_defaults_and_env_overrides(monkeypatch, tmp_path):
    monkeypatch.setenv("DATASET_DIR", str(tmp_path / "dataset"))
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "http://mlflow:5000")
    monkeypatch.delenv("ML_PIPELINE_EXPORT_DIR", raising=False)
    args = parse_args([])

    assert args.dataset_dir == tmp_path / "dataset"
    assert args.tracking_uri == "http://mlflow:5000"
    assert args.experiment == "m3-demand-forecasting"
    assert args.alias == "champion"
    assert args.export_dir is None
    assert args.mlflow is None
    assert _enabled("false", default=True) is False
    assert _enabled("1", default=False) is True
    assert _enabled(None, default=True) is True


def test_pipeline_cli_explicit_flags():
    args = parse_args(
        [
            "--dataset-dir",
            "/data/dataset",
            "--tracking-uri",
            "http://stock_mlflow:5000",
            "--export-dir",
            "/output",
            "--no-mlflow",
            "--run-name",
            "demo-ci",
        ]
    )
    assert args.dataset_dir == Path("/data/dataset")
    assert args.export_dir == Path("/output")
    assert args.mlflow is False
    assert args.run_name == "demo-ci"


def test_pipeline_reports_are_written(tmp_path, monkeypatch):
    """Vérifie le cycle complet sans réentraînement grâce à un faux train_dvc."""
    from scripts import run_ml_pipeline

    dataset = _make_dataset(tmp_path / "dataset")
    work = tmp_path / "work"
    work.mkdir()

    # Remplace chaque étape par un faux résultat déterministe.
    def fake_run(command, cwd, env, check):
        joined = " ".join(command)
        (cwd / "reports").mkdir(parents=True, exist_ok=True)
        if "import_anas.py" in joined:
            (cwd / "reports" / "validation_stock.json").write_text(
                json.dumps({"validation": "OK"}), encoding="utf-8"
            )
        if "prepare_training_data.py" in joined:
            target = cwd / "data" / "prepared" / "training_data.csv"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("product_id,date,demand\nP1,2024-01-01,1\n", encoding="utf-8")
        if "scripts.train_dvc" in joined:
            results = cwd / "results"
            results.mkdir(parents=True, exist_ok=True)
            (results / "metrics.csv").write_text(
                "product_id,model,status,selection_strategy,n_train,n_test,"
                "test_mae,test_rmse,test_mape,test_wape,zero_ratio,"
                "primary_metric_used,mlflow_run_id,mlflow_model_version\n"
                "P1,naive,ok,holdout,10,3,1.0,1.2,5.0,5.0,0.0,wape,r1,1\n",
                encoding="utf-8",
            )
            (results / "model_comparison.csv").write_text(
                "product_id,model,strategy,mae,rmse,mape,wape,selected\n"
                "P1,naive,holdout,1.0,1.2,5.0,5.0,True\n",
                encoding="utf-8",
            )
        if "generate_forecasts.py" in joined:
            output = Path(command[command.index("--output") + 1])
            target = cwd / output
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                "id_produit,date_prevue,quantite_prevue,borne_inf,borne_sup,"
                "modele,date_calcul\nP1,2024-01-02,1.0,0.0,2.0,naive,2024-01-01 00:00:00\n",
                encoding="utf-8",
            )
        if "validate_ml_data.py" in joined:
            (cwd / "reports" / "validation_ml.json").write_text(
                json.dumps({"validation": "OK", "produits_forecasting": 1}),
                encoding="utf-8",
            )
        if "evaluate_dvc.py" in joined:
            (cwd / "reports" / "forecast_metrics.json").write_text(
                json.dumps({"produits_evalues": 1}), encoding="utf-8"
            )

    monkeypatch.setattr(run_ml_pipeline.subprocess, "run", fake_run)
    export = tmp_path / "output"
    summary = run_ml_pipeline.run_pipeline(
        dataset_dir=dataset,
        work_dir=work,
        mlflow_enabled=False,
        tracking_uri=None,
        experiment="test",
        alias="champion",
        run_name="ci",
        export_dir=export,
    )

    assert summary["mlflow_enabled"] is False
    assert (work / "reports" / "pipeline_run.json").exists()
    assert (export / "results" / "metrics.csv").exists()
    assert (export / "results" / "previsions_m4.csv").exists()
    assert (export / "reports" / "forecast_metrics.json").exists()
