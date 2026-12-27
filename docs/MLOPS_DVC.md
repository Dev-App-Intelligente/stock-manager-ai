# Pipeline MLOps avec DVC

## 1. Présentation

Projet : Stock Manager AI
Responsable DVC : Oulmidi Rania
Module métier : M1 - Inventory Management

L'objectif est d'assurer le versioning des données,
la reproductibilité des traitements, l'automatisation
de l'entraînement et le suivi des métriques.

Les datasets sont fournis par Anas.
Les modèles de forecasting sont développés par Alae.
L'orchestration, la validation et le versioning DVC
constituent la contribution MLOps de Rania.

## 2. Environnement technique

- Python 3.12.6
- DVC 3.67.1
- Pandas 3.1.2
- NumPy 2.5.5
- Scikit-learn 1.10.0
- Statsmodels 0.15.0
- Git et GitHub
- Windows (poste de développement d'origine) + Linux/Docker pour la pile
- MLflow 3.19.0 (serveur Docker, backend SQLite persistant)
- GitHub Actions (CI) et Dokploy (déploiement continu)

Les versions des bibliothèques sont enregistrées dans
requirements-lock.txt.

## 3. Versioning des données

Les trois archives suivies avec DVC sont :

- data/M2_donnees_stock.zip
- data/M2_features.zip
- data/M2_donnees_entrainement.zip

Les fichiers volumineux ne sont pas stockés dans GitHub.
Git conserve les fichiers .dvc, le code source,
les paramètres et les métriques agrégées.

DVC conserve les données et les modèles dans son cache
et dans un espace de stockage local.

Le dataset réel étant livré sous forme de CSV extraits, les archives attendues
par `dvc.yaml` sont reconstruites de façon déterministe (horodatage fixe) avec :

```bash
python scripts/prepare_dvc_archives.py --dataset-dir dataset --output-dir data
```

Le script produit `data/M2_donnees_stock.zip`, `data/M2_features.zip` et
`data/M2_donnees_entrainement.zip` avec les CSV à la racine de chaque archive.

## 4. Architecture du pipeline

Le pipeline est défini dans dvc.yaml.

```mermaid
flowchart TD
    A[Donnees stock M2] --> B[validation_stock]
    A --> C[validation_ml]
    D[Features M2] --> C
    E[Donnees entrainement M2] --> C
    B --> C
    C --> F[preparation_training]
    E --> F
    F --> G[entrainement_modeles]
    H[params.yaml] --> G
    I[Module forecasting] --> G
    G --> J[evaluation_modeles]
    G --> K[Modeles versionnes]
    J --> L[Metriques DVC]
```

## 5. Description des stages

| Stage | Fonction | Sortie |
|---|---|---|
| validation_stock | Validation des stocks et mouvements | reports/validation_stock.json |
| validation_ml | Contrôle de qualité des datasets ML | reports/validation_ml.json |
| preparation_training | Extraction du dataset validé | data/prepared/training_data.csv |
| entrainement_modeles | Orchestration des modèles M3 | artifacts/forecasting et results/forecasting |
| evaluation_modeles | Agrégation des métriques | reports/forecast_metrics.json |

Chaque stage déclare ses dépendances et ses sorties.
DVC relance les étapes affectées par une modification.

## 6. Qualité des données

Les contrôles automatisés comprennent :

- Vérification des empreintes SHA-256.
- Cohérence des stocks.
- Absence de stocks négatifs.
- Intégrité des références produits.
- Absence de clés produit-date dupliquées.
- Vérification des quantités.
- Cohérence des features et des données ML.
- Contrôle du rapport des anomalies.

Résultats de validation :

| Indicateur | Valeur |
|---|---:|
| Produits stock | 4877 |
| Mouvements | 1101311 |
| Observations ML | 1189624 |
| Produits forecasting | 1855 |
| Références inconnues | 0 |
| Clés temporelles dupliquées | 0 |
| Stocks négatifs | 0 |
| Écarts de stock | 0 |

## 7. Paramétrage de l'entraînement

Les paramètres sont centralisés dans params.yaml.

```yaml
training:
  max_products: 5
  test_size: 30
  validation_size: 30
  folds: 3
  fold_horizon: 30
  random_state: 42
```

Le paramètre max_products limite le nombre de produits
entraînés pour la démonstration.

La valeur null permet de traiter l'ensemble des produits,
sous réserve des ressources de calcul disponibles.

## 8. Model Versioning

Les modèles générés sont conservés dans :

    artifacts/forecasting/

Chaque modèle dispose notamment des fichiers :

- model.joblib
- metadata.json

Les résultats détaillés sont conservés dans :

    results/forecasting/

Les modèles et les résultats détaillés sont suivis par DVC.

Chaque entraînement journalise aussi ses runs, métriques, artefacts et versions
de modèles dans MLflow (Model Registry) : voir la section 9.1.

## 9. Comparaison des expériences

Deux expériences ont été réalisées sur des sous-ensembles
de trois puis cinq produits réels.

| Métrique | Version 1 | Version 2 |
|---|---:|---:|
| Produits entraînés | 3 | 5 |
| Entraînements réussis | 3 | 5 |
| Entraînements échoués | 0 | 0 |
| MAE moyenne | 1.031746 | 2.908571 |
| RMSE moyenne | 3.843853 | 5.810815 |
| MAPE moyenne | 97.777778 | 105.488760 |
| WAPE moyenne | 107.973422 | 120.118125 |
| Couverture (%) | 0.1617 | 0.2695 |

Les valeurs NaN sont exclues du calcul des moyennes.

Les moyennes MAPE et WAPE ne concernent que les produits
pour lesquels ces métriques sont définies.

Les périmètres des deux expériences étant différents,
cette comparaison démontre le suivi DVC mais ne permet
pas de conclure à une amélioration des modèles.

### 9.1 Exécution serveur du 27/12/2026 (MLflow + Docker)

Le pipeline complet a été rejoué dans l'image trainer (`training/Dockerfile`)
contre le serveur MLflow de la pile (`http://stock_mlflow:5000`) :

```bash
docker build -f training/Dockerfile -t stock_trainer:local .

docker run --rm --name stock_trainer_run \
  --network compose-transmit-solid-state-driver-wg2cwf_default \
  -e MLFLOW_ENABLED=true \
  -e MLFLOW_TRACKING_URI=http://stock_mlflow:5000 \
  -e MLFLOW_EXPERIMENT=m3-demand-forecasting \
  -e MLFLOW_MODEL_ALIAS=champion \
  -e MLFLOW_RUN_NAME=production-run-20261227 \
  -v /etc/dokploy/stock-manager-ai-dataset:/data/dataset:ro \
  -v /etc/dokploy/stock-manager-ai-ml-output:/output \
  stock_trainer:local
```

Résultats de ce run (5 produits, `params.yaml` inchangé) :

| Élément | Valeur |
|---|---:|
| Archives reconstruites | 3 ZIP déterministes |
| Validations stock + ML | OK |
| Produits entraînés / réussis | 5 / 5 |
| Run parent MLflow | `production-run-20261227` (`0e20a6e8…`) |
| Runs produits MLflow | 5 (NAIVE ×3, SMA 7 ×2) |
| Modèles enregistrés | 5 × `m3_forecast_<produit>` v1 |
| Alias | `champion` sur chaque modèle |
| MAE moyenne | 2,908571 |
| RMSE moyenne | 5,810815 |
| MAPE moyenne (3 produits définis) | 105,488760 |
| WAPE moyenne (3 produits définis) | 120,118125 |
| Prévisions générées | 150 lignes (5 produits × 30 jours) |

Les métriques sont identiques à celles de la version 2 du tableau ci-dessus :
le pipeline est reproductible. MLflow est consultable publiquement sur
`https://mlflow.naoufalelouahabi.com` (expérience `m3-demand-forecasting`,
runs, artefacts, model registry et alias `champion`). Le script
`scripts/run_ml_pipeline.py` enchaîne archives → validations → préparation →
entraînement → évaluation → génération des prévisions → vérification du cycle
de vie MLflow (chargement du champion via le registry).

Le modèle champion peut aussi servir directement les prévisions :

```bash
python scripts/generate_forecasts.py --from-registry --alias champion \
  --product-id 10002 --output /tmp/previsions_champion.csv
```

## 10. Installation

Créer un environnement virtuel Windows :

```cmd
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements-lock.txt
python -m pip check
```

Le fichier requirements-lock.txt correspond à
l'environnement Windows avec Python 3.12.6.

Son installation sur Linux ou macOS nécessite
une vérification des dépendances spécifiques à Windows.

## 11. Commandes DVC principales

```cmd
dvc repro
dvc dag
dvc status
dvc params diff
dvc metrics show
dvc metrics diff
```

- dvc repro : exécution du pipeline.
- dvc dag : visualisation des dépendances.
- dvc status : vérification des modifications.
- dvc params diff : comparaison des paramètres.
- dvc metrics show : consultation des métriques.
- dvc metrics diff : comparaison des métriques.

### Exécution sans DVC local (orchestrateur + Docker)

Le même enchaînement peut être exécuté sans installer DVC :

```bash
# En local (MLflow optionnel)
python -m scripts.run_ml_pipeline --dataset-dir dataset --no-mlflow

# Avec MLflow
MLFLOW_ENABLED=true MLFLOW_TRACKING_URI=http://stock_mlflow:5000 \
python -m scripts.run_ml_pipeline --dataset-dir /data/dataset --export-dir /output
```

Dans la pile Compose, le service ponctuel `trainer` (profil `training`) est
désactivé par défaut et ne démarre donc pas lors des déploiements :

```bash
docker compose --profile training run --rm trainer
```

## 12. Stockage DVC local

Configurer un stockage local :

```cmd
mkdir "%USERPROFILE%\dvc-storage-stock-manager"
dvc remote add --local -d stockage_local "%USERPROFILE%\dvc-storage-stock-manager"
```

Synchroniser les fichiers versionnés :

```cmd
dvc push
dvc status -c
```

Restaurer les données et modèles dans un dépôt cloné :

```cmd
dvc remote add --local -d stockage_local "%USERPROFILE%\dvc-storage-stock-manager"
dvc pull
dvc status
```

La configuration locale n'est pas publiée sur GitHub.

Le transfert nécessite que le stockage local contienne
déjà les objets DVC de la version concernée.

## 13. Vérification de la reproductibilité

Une vérification a été effectuée dans une nouvelle
copie du dépôt.

Les datasets, modèles et rapports ont été restaurés
avec dvc pull.

Un problème lié notamment aux fins de ligne LF/CRLF
a été identifié lors du premier clonage.

Les corrections suivantes ont été effectuées :

- Standardisation des fins de ligne avec .gitattributes.
- Exclusion des fichiers Python temporaires avec .dvcignore.
- Actualisation des empreintes dans dvc.lock.
- Synchronisation du stockage DVC.

Après un nouveau clonage et une restauration,
la commande dvc status a retourné :

    Data and pipelines are up to date.

La restauration et la cohérence des dépendances
ont ainsi été validées sur Windows.

## 14. Limites et perspectives

- Le pipeline d'entraînement paramétré (`params.yaml`) porte sur cinq produits réels ; le run complet des 1 855 produits a été réalisé séparément (section 7) mais ses artefacts/versions MLflow historiques ne sont pas dans le registre de production.
- Le stockage DVC reste local et non partagé ; sur le serveur, les archives sont reconstruites depuis le dataset extrait et le registry MLflow persiste les modèles entraînés.
- MLflow est activé dans le pipeline serveur ; les alias `champion` sont promus automatiquement à chaque nouvelle version, avec promotion manuelle possible via `scripts/promote_model.py`.
- Les performances prédictives restent à améliorer (beaucoup de séries intermittentes, MAPE/WAPE instables).
- La planification automatique des réentraînements (cron/Dokploy schedule) et la surveillance de dérive restent à ajouter.

## 15. CI/CD et déploiement

- **CI GitHub Actions** (`.github/workflows/ci.yml`) : à chaque push sur `testing`, checkout, installation des dépendances, application du schéma PostgreSQL de test, `ruff check .` puis `pytest` (PostgreSQL réel + tests unitaires/intégration). Statut vert vérifié.
- **Déploiement continu** : push sur `testing` → webhook GitHub App Dokploy (`https://dokploy.naoufalelouahabi.com/api/deploy/github`) → déploiement Compose automatique de la pile existante (`compose-transmit-solid-state-driver-wg2cwf`).
- **Domaines publics** : application `https://stock.naoufalelouahabi.com`, MLflow `https://mlflow.naoufalelouahabi.com`, présentation `https://presentation.naoufalelouahabi.com`.
- **Service `trainer`** : profil Compose `training`, non démarré par le déploiement continu ; exécution manuelle pour rejouer le pipeline et alimenter MLflow.

### 15.1 Réentraînement depuis l'interface (admin)

L'onglet **Prévisions → Réentraînement des modèles M3** propose aux administrateurs
un bouton **« Lancer un réentraînement M3 »** et le suivi de l'état du dernier job :

- `POST /api/forecasts/retrain` (permission `manage_models`, admin uniquement) crée
  et démarre un conteneur ponctuel `stock_retrain_*` à partir de l'image
  `stock_trainer:local`, via le socket Docker monté dans `stock_api` ;
- `GET /api/forecasts/retrain/status` renvoie l'état, la durée, la fin du job et la fin
  du journal du conteneur ;
- à la fin du run, l'API applique automatiquement les artefacts : fusion des
  prévisions/métriques dans `/app/results` (volume persistant
  `/etc/dokploy/stock-manager-ai-results`), mise à jour des tables `previsions` et
  `evaluations_modeles`, puis préchauffage M4 (`/api/v1/stock-intelligence/run`) ;
- les actions `LANCEMENT_REENTRAINEMENT_M3` et `REENTRAINEMENT_M3_APPLIQUE` sont
  journalisées dans `journal_actions`.
- Le run porte sur les 5 produits de `params.yaml` (`max_products: 5`) et dure
  environ 3 minutes ; chaque nouvelle version MLflow reçoit automatiquement l'alias
  `champion`.

Variables Compose : `ML_RETRAIN_ENABLED`, `ML_RETRAIN_IMAGE`,
`ML_RETRAIN_NETWORK`, `ML_RETRAIN_DATASET_HOST`, `ML_RETRAIN_OUTPUT_HOST`.

## 16. Conclusion

Le pipeline permet le versioning des données et des modèles,
la validation automatisée des datasets, la gestion des
paramètres, l'entraînement reproductible, le suivi MLflow
des runs et le versionnage des modèles dans le Model Registry
avec alias `champion`, ainsi qu'une génération de prévisions
directement depuis le registry.

Il facilite la traçabilité des traitements et l'intégration
du module forecasting dans le cadre du projet Stock Manager AI.