# Stock Manager AI - Assistant intelligent de gestion des stocks

Branche d'intégration : backend commun FastAPI (M1 + M3 + M4), interface
Streamlit (M5) et PostgreSQL.

Le détail des services et des endpoints est documenté dans
`docs/integration_matrix.md`.

## Démarrage rapide avec Docker

```powershell
Copy-Item .env.example .env
docker compose up --build
```

- Interface : http://localhost:8501
- API commune : http://localhost:8000/docs
- PostgreSQL : localhost:5433

## Démarrage local

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
cd backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

Puis, dans un autre terminal :

```powershell
.\.venv\Scripts\python.exe -m streamlit run frontend/Home.py
```

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit
```
