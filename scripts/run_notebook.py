"""Exécute le notebook de comparaison et enregistre ses sorties.

    python -m ipykernel install --user --name dev-project-m3
    python scripts/run_notebook.py

Le notebook est exécuté depuis la racine du dépôt pour que les imports
``forecasting`` et les chemins ``data/...`` fonctionnent.
"""

from __future__ import annotations

import os
from pathlib import Path

import nbformat
from nbclient import NotebookClient

NOTEBOOK = Path("notebooks/03_model_comparison.ipynb")


def main() -> None:
    notebook = nbformat.read(NOTEBOOK, as_version=4)
    kernel_name = os.environ.get("JUPYTER_KERNEL", "dev-project-m3")
    client = NotebookClient(
        notebook,
        timeout=900,
        kernel_name=kernel_name,
        resources={"metadata": {"path": "."}},
    )
    client.execute()
    nbformat.write(notebook, NOTEBOOK)
    print(f"Notebook exécuté et enregistré : {NOTEBOOK}")


if __name__ == "__main__":
    main()
