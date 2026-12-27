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

## 2. Architecture et arborescence

```text
stock-manager-ai/
├── backend/                    # M1 : API FastAPI + SQLAlchemy + routes M3, auth, journal (port 8000)
├── database/init/              # M1 : schéma SQL et données de démonstration
├── data_pipeline/              # M2 : pipeline de préparation des données
├── run_m2.py                   # M2 : point d'entrée du pipeline
├── forecasting/                # M3 : modèles et service de prévision
├── scripts/                    # import M2, validation, entraînement et export M3
├── results/                    # M3 : métriques, comparaisons et prévisions pour M4
├── inventory_intelligence/     # M4 : moteur Stock Intelligence + API (port 8001)
├── frontend/                   # M5 : application Streamlit multipage (port 8501)
├── tests/                      # tests unitaires et d'intégration de tous les modules
├── docs/                       # documentation par module et contrats d'API
├── dataset/                    # dataset réel M2 local (ignoré par Git, ~230 Mo)
├── dvc.yaml / dvc.lock         # pipeline MLOps reproductible
├── docker-compose.yml          # pile complète : db, api, m4, ui, pgadmin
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
`SECRET_KEY`, `STOCK_REQUIRE_AUTH`, `FORECAST_RESULTS_DIR`, `M4_DATASET_DIR`
et `M4_FORECASTS_FILE`. Ne jamais committer le fichier `.env`.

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
docker compose up -d --build
```

| Service | URL |
|---|---|
| Interface Streamlit | http://localhost:8501 |
| API M1 + routes M3 | http://localhost:8000/docs |
| API M4 | http://localhost:8001/docs |
| pgAdmin | http://localhost:5050 |
| PostgreSQL | `localhost:5433` |

Le conteneur `m4` monte `./dataset` en lecture seule et consomme
`results/previsions_m4.csv` ; le conteneur `api` embarque `results/`.

### 5.1 PostgreSQL et pgAdmin

```bash
docker compose up -d db pgadmin
```

PostgreSQL est exposé sur `localhost:5433` (les scripts `database/init/` sont
exécutés au premier démarrage) et pgAdmin sur `http://localhost:5050`.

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

Avec le dataset réel M2 et les prévisions M3 :

```bash
# Dashboard console (jeu de démonstration par défaut)
python -m inventory_intelligence.cli

# Analyse du dataset réel M2 + prévisions exportées par M3
python -m inventory_intelligence.cli \
  --dataset-m2 dataset \
  --forecasts results/previsions_m4.csv
```

En mode API, définir `M4_DATASET_DIR=dataset` pour charger automatiquement le
dataset réel ; sans ce dossier, le moteur utilise son jeu de démonstration.
Le chargeur M4 accepte le format M3 (`id_produit, date_prevue,
quantite_prevue, borne_inf, borne_sup, modele`) ainsi que le format
canonique M4 (`product_id, date, quantity, lower, upper, model`). Détails dans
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
`M4_API_URL=http://localhost:8001` et `STOCK_REQUIRE_AUTH=false`.
L'application couvre le tableau de bord, les produits, les stocks, les
prévisions, les alertes, les recommandations, les mouvements, les
référentiels, les paramètres M4 et l'administration (utilisateurs, rôles,
journal). Voir [frontend/README.md](frontend/README.md) et
[docs/integration_matrix.md](docs/integration_matrix.md).

## 6. Pipeline MLOps et prévisions M3

```bash
# Générer les prévisions pour M4 à partir des modèles entraînés
python scripts/generate_forecasts.py

# Pipeline DVC reproductible (validation M2, préparation, entraînement, évaluation)
dvc repro
dvc dag
```

Voir [docs/modules/M3_README.md](docs/modules/M3_README.md) et
[docs/MLOPS_DVC.md](docs/MLOPS_DVC.md).

## 7. Tests

Depuis la racine :

```bash
python -m pytest
```

Les tests M2, M3, M4 et M5 s'exécutent sans service démarré (réponses HTTP et
données simulées). Les tests d'intégration M1 nécessitent PostgreSQL démarré
(`docker compose up -d db`) ; s'il est indisponible, ils sont automatiquement
ignorés au profit des autres modules.

## 8. Points d'intégration

- **M3 → M4** : l'export `results/previsions_m4.csv` est directement
  consommable par `--forecasts` et par l'API M4 (colonnes M3 normalisées par
  `inventory_intelligence/dataset_loader.py`).
- **M3 → M1** : les routes `/api/forecasts/*` servent les prévisions et
  métriques réelles depuis `results/` (`forecast_service.py`).
- **M4 → M5** : le tableau de bord, les pages Alertes et Recommandations
  consomment l'API M4 ; la page Paramètres expose les seuils (`GET/PUT
  /settings`) et le recalcul (`POST /run`).
- **M1 → M5** : toutes les opérations métier (produits, référentiels,
  mouvements, utilisateurs, journal) passent par l'API M1.
- **Auth** : optionnelle via `STOCK_REQUIRE_AUTH` (désactivée par défaut) ;
  activée, elle impose la connexion et applique les permissions par rôle.
