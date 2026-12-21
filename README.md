# Stock Manager AI - Assistant intelligent de gestion des stocks

Application intelligente de gestion des stocks combinant PostgreSQL, FastAPI,
prévision de la demande (M3), intelligence des stocks (M4), interface Streamlit
(M5) et pipeline MLOps DVC.

Branche d'intégration : backend commun FastAPI (M1 + M3 + M4), interface
Streamlit (M5) et PostgreSQL. Le détail des services, des endpoints et des
limites est documenté dans `docs/integration_matrix.md`.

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
etc.) : l'import M2 dans PostgreSQL reste à exécuter pour un parcours complet,
voir `docs/IMPORT_M2.md`.

## Démarrage local

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
cd backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

Puis, dans un autre terminal :

```powershell
.\.venv\Scripts\python.exe -m streamlit run frontend/Home.py
```

Un fichier `requirements-lock.txt` (environnement Windows testé par M1/MLOps)
est également disponible pour reproduire l'environnement exact de Rania.

## Pipeline DVC

Les cinq stages du pipeline sont :

1. `validation_stock`
2. `validation_ml`
3. `preparation_training`
4. `entrainement_modeles`
5. `evaluation_modeles`

```cmd
dvc repro
dvc dag
dvc status
dvc metrics show
```

Les datasets et les modèles sont versionnés avec DVC. Les fichiers volumineux
ne sont pas publiés dans GitHub. Voir `docs/MLOPS_DVC.md`.

## Résultats obtenus (M1/MLOps)

| Indicateur | Résultat |
|---|---:|
| Produits importés | 4877 |
| Mouvements importés | 1101311 |
| Observations ML validées | 1189624 |
| Écarts de stock | 0 |
| Stocks négatifs | 0 |
| Tests réussis lors de la validation | 54 |
| Stages DVC | 5 |
| Produits entraînés pour la démonstration DVC | 5 |

## Limites connues

- M4 calcule alertes et recommandations depuis PostgreSQL, mais les décisions
  (statuts, validations, rejets) restent en mémoire dans le processus API.
- Les métriques M3 sont lues dans `results/metrics.csv` (certaines lignes
  réelles sont partielles : `mape`/`wape` optionnels).
- Le pipeline DVC a été validé sur cinq produits réels ; l'entraînement du
  catalogue complet reste à réaliser.
- Le remote DVC est local : la récupération depuis un autre ordinateur
  nécessite un accès aux objets DVC.
- MLflow est désactivé dans le pipeline DVC actuel.

## Tests

Depuis la racine, avec PostgreSQL démarré :

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Les tests unitaires seuls (sans base ni services) :

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit
```

## Documentation

- [Matrice d'intégration M5](docs/integration_matrix.md)
- [Documentation API FastAPI](backend/README.md)
- [Intégration PostgreSQL](docs/IMPORT_M2.md)
- [Documentation MLOps DVC](docs/MLOPS_DVC.md)
- [Scripts PostgreSQL](database/init/)

## Collaboration

- M1, intégration PostgreSQL et orchestration DVC : Oulmidi Rania.
- Datasets M2 : Anas.
- Modèles M3 : Alae.
- Moteur M4 Stock Intelligence : Naoufal.
- Interface Streamlit M5 et intégration backend : Taha.
