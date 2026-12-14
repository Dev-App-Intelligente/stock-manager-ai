# Interface Streamlit

## Installation

Depuis la racine du dépôt, crée et active un environnement virtuel, puis installe les dépendances :

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r frontend/requirements.txt
```

## Lancement

L'API FastAPI doit être disponible. Par défaut, l'interface la cherche à `http://localhost:8000`.

```powershell
streamlit run frontend/Home.py
```

Pour utiliser une autre adresse de l'API sous PowerShell :

```powershell
$env:STOCK_API_URL = "http://localhost:8000"
streamlit run frontend/Home.py
```

Le tableau de bord utilise `GET /health`, `GET /stock/resume` et `GET /stock/etat`.
