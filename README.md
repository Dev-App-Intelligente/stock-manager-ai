# Stock Manager AI - Assistant intelligent de gestion des stocks

Branche d'intégration : backend commun FastAPI (M1 + M3 + M4), interface
Streamlit (M5) et PostgreSQL.

Le détail des services, des endpoints et des limites est documenté dans
`docs/integration_matrix.md`.

## Démarrage rapide avec Docker

Prérequis :

- Docker Desktop démarré.
- Un `.env` local copié depuis `.env.example`.
- Pour les prévisions M3 : des modèles entraînés dans `artifacts/forecasting/`
  (non versionnés, donc gitignorés ; voir ci-dessous).

```powershell
Copy-Item .env.example .env
docker compose up -d --build
```

- Interface : http://localhost:8501
- API commune : http://localhost:8000/docs
- PostgreSQL : localhost:5433 (base `stock_db`)

Le projet Compose s'appelle `stock-manager-ai-integration` et utilise les ports
hôtes `5433` (PostgreSQL), `8000` (API) et `8501` (UI). En cas de conflit, les
surcharger via les variables `POSTGRES_PORT`, `API_PORT` et `UI_PORT` du `.env`.
Sous PowerShell, les scripts `database/init/*.sql` sont exécutés uniquement à la
création initiale du volume `pgdata` (supprimer le volume pour réinitialiser).

### Modèles M3 (prévisions)

Les modèles ne sont pas versionnés dans Git. Avant de générer des prévisions via
l'API, entraîner au moins un produit avec le pipeline M3/DVC (voir
`README-v2.md` et `scripts/train_dvc.py`), puis placer les artefacts dans
`./artifacts/forecasting/<reference_produit>/model.joblib`. L'API monte ce
dossier en lecture seule. La route `POST /api/forecasts/generate` ne déclenche
jamais de réentraînement (`force_retrain=true` renvoie `400`).

Pour un jeu de démonstration, le dataset M2 d'entraînement contient les produits
`10002`, etc. Le référentiel de démo M1 utilise d'autres références (`ALI-001`,
etc.) : l'import M2 dans PostgreSQL reste à exécuter pour un parcours complet.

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

## Limites connues

- M4 calcule alertes et recommandations depuis PostgreSQL, mais les décisions
  (statuts, validations, rejets) restent en mémoire dans le processus API.
- Les métriques M3 sont lues dans `results/metrics.csv` (certaines lignes
  réelles sont partielles : `mape`/`wape` optionnels).

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit
```
