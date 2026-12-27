# Assistant intelligent de gestion des stocks — Projet 09

Application complète de gestion et d'analyse intelligente des stocks :
base PostgreSQL et API métier (M1), pipeline de données M2, prévision de la
demande (M3), moteur de décision Stock Intelligence (M4) et interface
Streamlit (M5).

La branche `testing` regroupe l'ensemble des modules développés par l'équipe.

## 1. Modules et contributions

| Module | Périmètre | Membre | Code principal | Documentation |
|---|---|---|---|---|
| **M1 — Inventory Management** | PostgreSQL, API FastAPI CRUD (produits, catégories, fournisseurs, mouvements, stock), import M2, pipeline DVC | Oulmidi Rania | `backend/`, `database/`, `scripts/import_anas.py`, `dvc.yaml` | [docs/modules/M1_README.md](docs/modules/M1_README.md), [backend/README.md](backend/README.md), [docs/MLOPS_DVC.md](docs/MLOPS_DVC.md) |
| **M2 — Data Engineering** | Ingestion, nettoyage, agrégation, simulation, features et validation des données | Anas | `data_pipeline/`, `run_m2.py` | [docs/data/DATASET.md](docs/data/DATASET.md), [docs/data/DATA_CONTRACT.md](docs/data/DATA_CONTRACT.md) |
| **M3 — Demand Forecasting** | Séries temporelles, modèles statistiques/ML, walk-forward, intervalles de confiance, MLflow, export prévisions | Alae | `forecasting/`, `scripts/generate_forecasts.py`, `results/` | [docs/modules/M3_README.md](docs/modules/M3_README.md) |
| **M4 — Stock Intelligence & Decision Support** | Analyse des stocks, alertes, recommandations de réapprovisionnement, API REST, export CSV | Naoufal | `inventory_intelligence/` | [inventory_intelligence/README.md](inventory_intelligence/README.md), [docs/api/stock_intelligence.md](docs/api/stock_intelligence.md) |
| **M5 — Interface & intégration** | Interface Streamlit, client API, auth/rôles/journal, Docker | Taha | `frontend/` | [frontend/README.md](frontend/README.md), [docs/integration_matrix.md](docs/integration_matrix.md), [docs/modules/M5_README.md](docs/modules/M5_README.md) |

### URLs publiques (déploiement Dokploy)

| Service | URL |
|---|---|
| Application (Streamlit) | https://stock.naoufalelouahabi.com |
| MLflow (runs, artefacts, Model Registry) | https://mlflow.naoufalelouahabi.com |
| Présentation de l'équipe | https://presentation.naoufalelouahabi.com |

## 2. Architecture et arborescence

```text
stock-manager-ai/
├── backend/                    # M1 : API FastAPI + SQLAlchemy + routes M3, auth, journal (port 8000)
├── database/init/              # M1 : schéma SQL PostgreSQL (sans jeu de démonstration)
├── data_pipeline/              # M2 : pipeline de préparation des données
├── run_m2.py                   # M2 : point d'entrée du pipeline
├── forecasting/                # M3 : modèles et service de prévision
├── scripts/                    # import dataset M2/M3 vers PostgreSQL, validation, entraînement et export M3
├── results/                    # M3 : métriques, comparaisons et prévisions pour M4
├── inventory_intelligence/     # M4 : moteur Stock Intelligence + API (port 8001)
├── frontend/                   # M5 : application Streamlit multipage (port 8501)
├── tests/                      # tests unitaires et d'intégration de tous les modules
├── docs/                       # documentation par module et contrats d'API
├── dataset/                    # dataset réel M2 local (ignoré par Git, ~230 Mo)
├── training/                   # image Docker du pipeline ML (profil training)
├── presentation/               # présentation statique de l'équipe (nginx)
├── dvc.yaml / dvc.lock         # pipeline MLOps reproductible
├── docker-compose.yml          # pile : db, importer, api, m4, ui, pgadmin, mlflow, presentation, trainer (profil)
└── requirements*.txt           # dépendances par module
```

## 3. Installation

Prérequis : Python 3.11+ (testé avec Python 3.12), Docker optionnel pour
PostgreSQL et l'interface.

```bash
python -m venv .venv
# Windows : .venv\Scripts\activate
# Linux/macOS :
source .venv/bin/activate

pip install -r requirements.txt
pip install -r frontend/requirements.txt
pip install -r backend/requirements.txt
pip install -r requirements-dev.txt
```

`requirements-lock.txt` correspond à l'environnement Windows verrouillé pour
le pipeline MLOps.

Copier la configuration locale :

```bash
cp .env.example .env
```

Variables principales : `DATABASE_URL`, `STOCK_API_URL`, `M4_API_URL`,
`SECRET_KEY`, `STOCK_REQUIRE_AUTH` (`true` par défaut), `ADMIN_EMAIL`,
`ADMIN_PASSWORD`, `FORECAST_RESULTS_DIR` et `M4_DEMAND_SOURCE`.
Ne jamais committer le fichier `.env`.

## 4. Données M2

Le dataset réel M2 n'est pas versionné (fichiers volumineux, dont un CSV de
plus de 100 Mo). Il se place dans `dataset/` avec la structure attendue par
M4 et les scripts :

```text
dataset/
├── M2_donnees_stock/           # produits.csv, mouvements.csv, fournisseurs.csv
├── M2_donnees_entrainement/    # training_data.csv
└── M2_features/                # features_journalieres.csv
```

Pour générer les données préparées M2 à partir du dataset brut :

```bash
python run_m2.py
```

## 5. Lancement des services

### 5.0 Pile complète avec Docker (recommandé)

```bash
cp .env.example .env
# Éditer .env : définir SECRET_KEY (openssl rand -hex 32), les mots de passe,
# et éventuellement ADMIN_PASSWORD pour le premier compte administrateur.
docker compose up -d --build
```

| Service | URL |
|---|---|
| Interface Streamlit | http://localhost:8501 |
| API M1 + routes M3 | http://localhost:8000/docs |
| API M4 | http://localhost:8001/docs |
| MLflow | http://localhost:5000 |
| Présentation | http://localhost:8080 |
| pgAdmin | http://localhost:5050 |
| PostgreSQL | `localhost:5433` |

Au démarrage, le service ponctuel `importer` attend PostgreSQL puis importe
une seule fois le dataset réel `./dataset` et les résultats M3 `./results`
dans les tables M1/M2/M3/M4 (`scripts/import_dataset.py --apply --if-empty`).
Il crée aussi le premier administrateur (`ADMIN_EMAIL`) : si
`ADMIN_PASSWORD` est vide, un mot de passe aléatoire est généré et affiché
une seule fois dans `docker compose logs importer`.

Les services `api` et `m4` attendent la fin réussie de l'import et partagent
la même base PostgreSQL : M4 lit produits, mouvements, demande nettoyée et
prévisions depuis la base et persiste alertes, recommandations, paramètres et
journal dans PostgreSQL. Aucun volume `dataset/` n'est monté dans `m4` et
aucun jeu de démonstration n'est utilisé. `./dataset` (~230 Mo) reste ignoré
par Git et doit être présent localement pour l'import.

L'authentification est obligatoire par défaut (`STOCK_REQUIRE_AUTH=true`) :
les API M1 et M4 et l'interface exigent un jeton Bearer (le jeton M1 est
accepté par M4, même `SECRET_KEY`). Seuls `GET /health` et
`POST /auth/login` restent publics.

### 5.1 PostgreSQL et pgAdmin

```bash
docker compose up -d db pgadmin
```

PostgreSQL est exposé sur `localhost:5433` (le schéma
`database/init/01_schema.sql` est exécuté au premier démarrage) et pgAdmin sur
`http://localhost:5050`. Pour injecter les données réelles :
`python scripts/import_dataset.py --dataset-dir dataset --results-dir results --apply --if-empty`
(avec `DATABASE_URL` pointant vers la base).

### 5.2 API M1 + routes M3 (port 8000)

```bash
cd backend
python -m uvicorn app.main:app --reload
```

Documentation Swagger : `http://localhost:8000/docs`. Les routes M3
`/api/forecasts/*` sont implémentées et lisent les résultats M3
(`results/metrics.csv`, `results/previsions_m4.csv`, répertoire surchargeable
via `FORECAST_RESULTS_DIR`). Les routes M1, d'authentification
(`/auth/*`), utilisateurs (`/utilisateurs`) et journal (`/journal`) sont
décrites dans [backend/README.md](backend/README.md).

### 5.3 API autonome M4 (port 8001)

```bash
python -m uvicorn inventory_intelligence.api.app:app --reload --port 8001
```

Documentation : `http://localhost:8001/docs`.

L'API M4 et le CLI lisent et écrivent dans la même base PostgreSQL que M1
(`DATABASE_URL`) : produits, mouvements, demande nettoyée M2, prévisions M3
importées par `scripts/import_dataset.py`, alertes, recommandations et
paramètres M4. Aucun chargement de dataset ni repli de démonstration n'est
fait à l'exécution.

```bash
# Dashboard console branché sur PostgreSQL
python -m inventory_intelligence.cli

# Analyse d'un produit réel et export CSV
python -m inventory_intelligence.cli --product 10002 --json
python -m inventory_intelligence.cli --export-csv /tmp/commandes.csv
```

Options principales : `M4_DEMAND_SOURCE=auto` (demande nettoyée M2 si
disponible, sinon sorties des mouvements), `raw` ou `training` pour forcer un
mode. Le CLI conserve `--dataset-m2` uniquement comme outil de diagnostic
hors base. Détails dans
[inventory_intelligence/README.md](inventory_intelligence/README.md).

### 5.4 Interface Streamlit M5 (port 8501)

```bash
streamlit run frontend/Home.py
```

Ou en conteneur :

```bash
docker compose up --build ui
```

Variables utiles : `STOCK_API_URL=http://localhost:8000`,
`M4_API_URL=http://localhost:8001` et `STOCK_REQUIRE_AUTH=true` (valeur par
défaut). Se connecter avec le compte administrateur créé par l'import.
L'application couvre le tableau de bord, les produits, les stocks, les
prévisions, les alertes, les recommandations, les mouvements, les
référentiels, les paramètres M4 et l'administration (utilisateurs, rôles,
journal). Voir [frontend/README.md](frontend/README.md) et
[docs/integration_matrix.md](docs/integration_matrix.md).

## 6. Pipeline MLOps et prévisions M3

```bash
# Pipeline complet : archives -> validations -> préparation -> entraînement
# (MLflow + Model Registry + alias champion) -> évaluation -> prévisions
python -m scripts.run_ml_pipeline --dataset-dir dataset --no-mlflow

# En Docker, avec le MLflow de la pile (profil ponctuel "training")
docker compose --profile training run --rm trainer

# Générer les prévisions pour M4 (artefacts locaux ou registry MLflow)
python scripts/generate_forecasts.py
python scripts/generate_forecasts.py --from-registry --alias champion --product-id 10002

# Promouvoir explicitement une version de modèle
python scripts/promote_model.py --product-id 10002 --version 1 --alias champion

# Pipeline DVC reproductible (équivalent)
dvc repro
dvc dag
```

Chaque entraînement crée un run parent, un run par produit, des artefacts et
des versions de modèles dans le Model Registry MLflow (`m3_forecast_<produit>`)
automatiquement promues avec l'alias `champion`. La CI GitHub Actions exécute
`ruff` et `pytest` ; le push sur `testing` déclenche le déploiement Dokploy.

Voir [docs/modules/M3_README.md](docs/modules/M3_README.md) et
[docs/MLOPS_DVC.md](docs/MLOPS_DVC.md).

## 7. Tests

Depuis la racine :

```bash
python -m pytest
```

Les tests M2, M3, M4 et M5 s'exécutent sans service démarré (réponses HTTP
simulées côté client/pages). `tests/conftest.py` désactive l'authentification
obligatoire pour la suite (`STOCK_REQUIRE_AUTH=false`) et fournit une
`SECRET_KEY` de test. Les tests d'intégration M1 nécessitent PostgreSQL
démarré et importé (`docker compose up -d db`, puis
`scripts/import_dataset.py`) ; s'il est indisponible, ils sont automatiquement
ignorés au profit des autres modules.

## 8. Points d'intégration

- **M2/M3 → PostgreSQL** : `scripts/import_dataset.py` valide puis importe
  `dataset/` (produits, mouvements, demande nettoyée) et `results/`
  (`previsions_m4.csv`, `metrics.csv`) ; c'est la source unique de vérité de
  M1 et M4.
- **M3 → M4** : les prévisions M3 persistées dans `previsions` alimentent
  directement le moteur M4.
- **M3 → M1** : les routes `/api/forecasts/*` servent les prévisions et
  métriques pré-calculées depuis `results/` (`forecast_service.py`) ; l'API
  ne réentraîne pas les modèles à la volée.
- **M4 → M5** : le tableau de bord, les pages Alertes, Recommandations et
  Paramètres consomment l'API M4 authentifiée ; alertes, recommandations et
  seuils sont persistés dans PostgreSQL et les décisions survivent aux
  redémarrages.
- **M1 → M5** : toutes les opérations métier (produits, référentiels,
  mouvements, utilisateurs, journal) passent par l'API M1.
- **Auth** : obligatoire par défaut (`STOCK_REQUIRE_AUTH=true`) ; connexion
  par jeton Bearer et permissions par rôle appliquées dans les API M1/M4 et
  l'interface.
