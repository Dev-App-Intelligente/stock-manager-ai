# dev-project-M3 — Demand Forecasting (M3)

Module **M3 — Demand Forecasting & Predictive Analytics** du projet 09
« Assistant intelligent de gestion des stocks ».

- **Membre 3** : MOUSSA LAACHIRI Alae
- **Périmètre** : séries temporelles, Machine Learning, évaluation, prévisions
- **Branche de travail** : `feature/forecasting` → `origin/alae`
- **Statut** : responsabilité M3 terminée selon le cahier des charges (M3.1 → M3.9)

Le module transforme un historique de ventes en prévisions de demande par
produit, avec intervalles de confiance, et sélectionne automatiquement le
meilleur modèle pour chaque produit.

---

## 1. Statut du module

| Élément | État |
|---|---|
| Contrats de données M2 → M3 et M3 → M5 | ✅ |
| 9 modèles candidats (baselines, statistiques, intermittent, ML) | ✅ |
| Validation chronologique walk-forward / holdout | ✅ |
| Métriques MAE, RMSE, MAPE, WAPE | ✅ |
| Sélection adaptée par produit | ✅ |
| Intervalles de confiance | ✅ |
| Entraînement parallèle `--n-jobs` | ✅ |
| Suivi MLflow + Model Registry + versionnage | ✅ |
| Entraînement complet : 1 855 produits, 0 erreur | ✅ |
| Prévisions exportées pour M4 | ✅ `results/previsions_m4.csv` |
| Tests unitaires et lint | ✅ 25 tests, `ruff` propre |
| Routes FastAPI réelles + PostgreSQL + dashboard | ⏳ M5 |
| Mapping `id_produit` M2/M3 → `produits.id` M1 | ⏳ à trancher |

Le cœur du module M3 est complet. L’intégration applicative finale relève de M5.

---

## 2. Arborescence

```text
dev-project-M3/
├── forecasting/                  # cœur du module M3
│   ├── __init__.py
│   ├── data.py                   # contrat M2 → M3, séries et variables externes
│   ├── evaluation.py             # MAE, RMSE, MAPE, WAPE, splits, sélection
│   ├── baseline.py               # Naïve, Seasonal Naïve, SMA, EMA, Croston
│   ├── models/
│   │   ├── base.py               # ForecastOutput + interface ForecastModel
│   │   ├── statistical.py        # Holt-Winters + SARIMA
│   │   └── ml.py                 # Random Forest + Gradient Boosting
│   ├── train.py                  # entraînement, comparaison, sélection, CLI
│   ├── mlflow_tracking.py        # runs MLflow + Model Registry
│   ├── mlflow_model.py           # wrapper pyfunc pour le serving
│   └── predict.py                # ForecastService (format table `prévisions`)
├── backend/
│   └── app/
│       ├── schemas/forecast.py   # contrats Pydantic M3 → M5
│       └── api/forecasts.py      # routes FastAPI (implémentation M5)
├── scripts/
│   ├── load_dataset.py           # génération démo / normalisation CSV
│   ├── eda.py                    # analyse exploratoire
│   ├── demo.py                   # démonstration mono-produit
│   ├── run_notebook.py           # exécution du notebook local
│   └── generate_forecasts.py     # export des prévisions pour M4
├── results/
│   ├── metrics.csv               # synthèse par produit (run complet)
│   ├── model_comparison.csv      # comparaison par produit × modèle
│   └── previsions_m4.csv         # prévisions générées pour M4
├── tests/unit/                   # tests unitaires
├── data/                         # données locales (ignoré par Git)
├── artifacts/forecasting/        # modèles locaux (ignoré par Git)
├── mlflow.db                     # backend MLflow SQLite local (ignoré)
├── mlartifacts/                  # artefacts MLflow locaux (ignoré)
├── requirements.txt
├── requirements-dev.txt
├── pyproject.toml
├── .github/workflows/ci.yml
└── README.md
```

Éléments locaux ignorés par Git : `data/`, `artifacts/`, `mlflow.db`,
`mlartifacts/`, `results/figures/`, les anciens README/notebooks/docs et les
caches (`__pycache__`, `.pytest_cache`, `.ruff_cache`, `.venv`).

---

## 3. Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
```

### Dataset d’entraînement

Le dataset réel fourni par M2 est attendu ici :

```text
data/dataset/M2_donnees_entrainement/training_data.csv
```

Il est ignoré par Git et doit être présent localement ou fourni par M2/M5.
Caractéristiques du dataset complet intégré :

| Indicateur | Valeur |
|---|---:|
| Lignes | 1 189 624 |
| Produits avec historique | 1 855 |
| Période | 2009-12-01 → 2011-12-09 |
| Colonnes disponibles | `product_id`, `date`, `demand` |
| Colonnes exogènes | absentes du dataset réel actuel |

---

## 4. Contrats de données

### 4.1 Entrée M2 → M3

Une ligne par produit et par date :

| Colonne | Type | Requis | Usage M3 |
|---|---|---|---|
| `product_id` | texte | ✅ | clé produit |
| `date` | date ISO | ✅ | axe temporel |
| `demand` | nombre ≥ 0 | ✅ | cible à prévoir |
| `promo` | 0/1 | ❌ | variable externe (modèles ML) |
| `is_holiday` | 0/1 | ❌ | variable externe (modèles ML) |
| `stockout_flag` | 0/1 | ❌ | 1 = rupture, exclusion avec `--drop-stockouts` |

Les colonnes optionnelles sont exploitées automatiquement si elles sont
présentes. Le pipeline fonctionne avec le contrat minimal à trois colonnes.

### 4.2 Sortie M3 → table `prévisions`

`ForecastService.generate()` et `results/previsions_m4.csv` respectent les
colonnes suivantes :

| Colonne | Signification |
|---|---|
| `id_produit` | référence texte du produit |
| `date_prevue` | date future prévue |
| `quantite_prevue` | demande prévue, bornée à 0 |
| `borne_inf` | borne inférieure de l’intervalle de confiance |
| `borne_sup` | borne supérieure de l’intervalle de confiance |
| `modele` | modèle retenu |
| `date_calcul` | date/heure de calcul |

---

## 5. Pipeline d’entraînement

Pour chaque produit :

1. préparation de la série (tri, dédoublonnage, réindexation, jours manquants à 0) ;
2. séparation des **30 derniers jours** comme test final ;
3. calcul de `zero_ratio` **uniquement sur l’historique hors test** ;
4. construction des modèles candidats applicables ;
5. validation chronologique **walk-forward 3 × 30 jours** (repli holdout si historique trop court) ;
6. calcul MAE / RMSE / MAPE / WAPE et moyenne sur les folds ;
7. sélection automatique du meilleur modèle ;
8. évaluation du modèle retenu sur le test final ;
9. réentraînement du modèle sur tout l’historique disponible ;
10. sauvegarde du modèle + métadonnées et journalisation MLflow.

Pour un produit de 739 jours :

```text
Historique total : 739 jours
├── historique de sélection : 709 jours
│   ├── fold 1 : train 619 j → validation 30 j
│   ├── fold 2 : train 649 j → validation 30 j
│   ├── fold 3 : train 679 j → validation 30 j
│   └── test final : train 709 j → test 30 j
└── modèle final de production : réentraîné sur 739 j
```

### Absence de fuite de données

- découpage strictement chronologique, jamais aléatoire ;
- test final jamais utilisé pour la sélection ;
- `zero_ratio` et éligibilité des modèles calculés sur l’historique hors test ;
- features ML décalées d’au moins un jour ;
- réentraînement final séparé de l’évaluation.

---

## 6. Modèles candidats

| Modèle | Code | Famille | Rôle |
|---|---|---|---|
| Naïve | `naive` | Baseline | Répète la dernière observation |
| Seasonal Naïve | `seasonal_naive` | Baseline | Répète les 7 derniers jours |
| SMA 7 | `sma_7` | Lissage | Moyenne simple sur 7 jours |
| EMA 7 | `ema_7` | Lissage | Moyenne exponentielle sur 7 jours |
| Holt-Winters | `exp_smoothing` | Statistique | Tendance + saisonnalité additive |
| SARIMA | `sarima` | Statistique | Autocorrélation + saisonnalité |
| Croston | `croston` | Intermittent | Taille / intervalle des demandes non nulles |
| Random Forest | `random_forest` | ML | 200 arbres, `min_samples_leaf=3` |
| Gradient Boosting | `gradient_boosting` | ML | 300 arbres, learning rate 0,05, profondeur 3 |

Conditions d’éligibilité principales :

- Croston : série d’au moins 20 jours, au moins 2 demandes non nulles, moins de 50 % de jours non nuls ;
- Holt-Winters : au moins 21 observations ;
- SARIMA : au moins 30 observations ;
- Random Forest / Gradient Boosting : au moins 52 observations ;
- Naïve, Seasonal Naïve, SMA, EMA : au moins 7 observations pour les fenêtres/saisons.

Chaque modèle implémente l’interface `ForecastModel` (`fit`, `predict`,
`supports`). Ajouter un modèle ne nécessite aucune modification du pipeline.

---

## 7. Évaluation et sélection

Métriques calculées :

```text
MAE  = moyenne(|y - ŷ|)
RMSE = racine(moyenne((y - ŷ)²))
MAPE = moyenne(|y - ŷ| / |y|) × 100
WAPE = somme(|y - ŷ|) / somme(|y|) × 100
```

Règle de sélection :

```text
si zero_ratio > 0,5 :
    sélection sur la MAE
sinon :
    sélection sur le WAPE
    égalité départagée par la MAE
```

Les produits très intermittents sont sélectionnés sur la MAE car MAPE/WAPE y
sont instables. Le test final sert uniquement à mesurer la généralisation.

### Résultats du run complet

Commande exécutée :

```bash
python -m forecasting.train \
  --input data/dataset/M2_donnees_entrainement/training_data.csv \
  --folds 3 \
  --n-jobs 8 \
  --mlflow-experiment m3-demand-forecasting \
  --mlflow-run-name full-retrain-20261219
```

| Indicateur | Valeur |
|---|---:|
| Produits traités | 1 855 / 1 855 |
| Erreurs | 0 |
| Durée | 5 484 s (~91 min) |
| Lignes `results/metrics.csv` | 1 855 |
| Lignes `results/model_comparison.csv` | 16 230 |
| Produits réguliers (WAPE) | 465 |
| Produits intermittents (MAE) | 1 390 |

Répartition des modèles sélectionnés :

| Modèle | Produits |
|---|---:|
| Naïve | 885 |
| Holt-Winters | 236 |
| SARIMA | 161 |
| SMA 7 | 158 |
| Croston | 141 |
| Seasonal Naïve | 140 |
| EMA 7 | 74 |
| Random Forest | 35 |
| Gradient Boosting | 25 |

Contrôle validation/test :

- segment régulier : ratio test/validation WAPE médian `0,905`, 90ᵉ percentile `1,552` ;
- segment intermittent : ratio MAE médian `1,414`, 90ᵉ percentile `5,255` ;
- la dégradation sur les séries intermittentes touche aussi Naïve et Seasonal Naïve : elle reflète surtout l’instabilité et les changements de régime, pas uniquement un surapprentissage ;
- 251 produits ont une demande nulle sur les 30 jours de test : MAPE/WAPE non définis pour eux, MAE/RMSE restent valides.

---

## 8. Utilisation

### 8.1 Entraînement sur le dataset réel

```bash
python -m forecasting.train \
  --input data/dataset/M2_donnees_entrainement/training_data.csv \
  --folds 3 \
  --n-jobs 8 \
  --mlflow-experiment m3-demand-forecasting
```

Options principales :

| Option | Défaut | Rôle |
|---|---|---|
| `--freq` | `D` | fréquence (`D`, `W`, `MS`) |
| `--test-size` | `30` | jours de test final |
| `--folds` | `3` | fenêtres walk-forward (`1` = holdout) |
| `--fold-horizon` | `30` | horizon par fenêtre |
| `--sarima-auto` | désactivé | grid search AIC (plus lent) |
| `--drop-stockouts` | désactivé | exclure les jours de rupture |
| `--artifacts` | `artifacts/forecasting` | dossier des modèles |
| `--results` | `results` | dossier des résultats |
| `--mlflow` / `--no-mlflow` | activé | active/désactive MLflow |
| `--mlflow-tracking-uri` | `$MLFLOW_TRACKING_URI` ou `sqlite:///mlflow.db` | backend MLflow |
| `--mlflow-experiment` | `m3-demand-forecasting` | expérience MLflow |
| `--mlflow-register-models` | activé | enregistrement dans le registry |
| `--mlflow-model-alias` | `champion` | alias attribué à chaque nouvelle version (vide pour désactiver) |
| `--mlflow-run-name` | `train_all-<horodatage>` | nom du run parent |
| `--n-jobs` | `1` | produits traités en parallèle |

### 8.2 Démonstration

```bash
python -m forecasting.train \
  --input data/sample/demand_demo.csv \
  --folds 3 \
  --drop-stockouts
```

Le fichier de démonstration est ignoré par Git ; il peut être régénéré avec :

```bash
python scripts/load_dataset.py --demo
```

### 8.3 Générer les prévisions pour M4

```bash
python scripts/generate_forecasts.py
```

Par défaut :

- produits issus de `results/metrics.csv` (hors `P001`–`P003`) ;
- horizon de 30 jours ;
- intervalle de confiance à 95 % ;
- sortie : `results/previsions_m4.csv`.

Options :

```bash
python scripts/generate_forecasts.py --horizon 7
python scripts/generate_forecasts.py --product-id 85099B --horizon 30
python scripts/generate_forecasts.py --output /tmp/previsions.csv

# Servir depuis le Model Registry MLflow (alias champion)
python scripts/generate_forecasts.py \
  --from-registry --alias champion \
  --product-id 10002 --output /tmp/previsions_champion.csv
```

Le fichier `results/previsions_m4.csv` contient **55 650 lignes**
(1 855 produits × 30 jours) au format `prévisions`.

> Le mode `--from-registry` charge le modèle pyfunc enregistré sous
> `m3_forecast_<product_id>@<alias>` : il ne dépend pas du dossier local
> `artifacts/forecasting/`. L'intervalle de confiance utilise l'alpha
> enregistré dans les métadonnées du modèle (`0.05` par défaut).

### 8.4 Utilisation programmatique

```python
from pathlib import Path

from forecasting.predict import ForecastService
from forecasting.train import TrainConfig, train_all

# demand_df contient : product_id, date, demand
config = TrainConfig(
    test_size=30,
    walk_forward_folds=3,
    mlflow_enabled=False,
)
report = train_all(demand_df, config)

# Prévisions d'un produit
service = ForecastService(Path("artifacts/forecasting"))
forecast = service.generate("85099B", horizon=30)

# Prévisions de tout le catalogue
forecasts, errors = service.generate_batch(horizon=30)

# Aide M4 : demande cumulée sur le délai de livraison
cumul = service.cumulative_demand("85099B", lead_time=7)
```

---

## 9. MLflow

Chaque entraînement journalise :

- un **run parent** par lot `train_all` (nom explicite, empreinte SHA-256 du dataset, métriques moyennes `mean_test_*` et CSV de résultats) ;
- un **run enfant** par produit avec métriques `validation_*` / `test_*`, tags et artefacts ;
- un modèle pyfunc dans le **Model Registry** sous `m3_forecast_<product_id>` ; chaque réentraînement crée une nouvelle version et la promeut automatiquement avec l'alias `champion`.

En production, MLflow tourne dans la pile Docker sur
`https://mlflow.naoufalelouahabi.com` (backend SQLite persistant
`sqlite:////mlflow/mlflow.db`, artefacts dans `/mlflow/artifacts`, volume
Docker `mlflow_data`) :

```text
Expérience    : m3-demand-forecasting
Modèles       : m3_forecast_<product_id> (pyfunc ForecastPyFunc)
Run parent    : production-run-20261227
Run ID        : 0e20a6e8828a4bbdbfe55a5f4c5d08c6
Enfants       : 5 runs FINISHED (10002, 10125, 10133, 10135, 11001)
Registry      : 5 modèles, version 1, alias champion
Artefacts     : metrics.csv, model_comparison.csv, metadata.json, modèle pyfunc
```

Le run complet historique (1 855 produits, 19/12/2026) reste documenté
ci-dessus dans la section 7 ; il a été réalisé dans un MLflow local
(`sqlite:///mlflow.db`) et ses artefacts ne sont pas versionnés dans Git.

Recharger un modèle enregistré par version ou par alias :

```python
import mlflow
import pandas as pd

mlflow.set_tracking_uri("http://stock_mlflow:5000")

model = mlflow.pyfunc.load_model("models:/m3_forecast_10002@champion")
forecast = model.predict(pd.DataFrame({"horizon": [30]}))
```

Promouvoir une version explicitement :

```bash
python scripts/promote_model.py --product-id 10002 --alias champion
python scripts/promote_model.py --product-id 10002 --version 1 --alias champion
```

Servir les prévisions depuis le registry :

```bash
MLFLOW_TRACKING_URI=http://stock_mlflow:5000 \
python scripts/generate_forecasts.py --from-registry --alias champion \
  --product-id 10002 --output /tmp/previsions_champion.csv
```

Les alias et versions sont consultables dans l'interface MLflow
(`Models` → `m3_forecast_<product_id>`).

---

## 10. Intégration M4 / M5

### 10.1 M4

M4 consomme les prévisions de `ForecastService` ou `results/previsions_m4.csv` :

```text
id_produit, date_prevue, quantite_prevue, borne_inf, borne_sup, modele, date_calcul
```

Il utilise notamment :

- `quantite_prevue` pour la projection de stock ;
- `borne_sup` pour le stock de sécurité ;
- `cumulative_demand(product_id, lead_time)` pour le point de commande.

### 10.2 M5

Contrats définis dans `backend/app/schemas/forecast.py` :

```text
POST /api/forecasts/generate
GET  /api/forecasts/metrics
GET  /api/forecasts/{product_id}
```

Les routes de `backend/app/api/forecasts.py` sont implémentées et lisent
directement les résultats M3 persistés dans `results/` (`FORECAST_RESULTS_DIR`,
par défaut `/app/results` dans l'image API) :

- `GET /api/forecasts/metrics` → métriques par produit ;
- `GET /api/forecasts/{product_id}` → prévisions d'un produit ;
- `POST /api/forecasts/generate` → prévisions persistées (aucun réentraînement à la volée).

Les prévisions sont importées dans PostgreSQL (table `prévisions`) par
`scripts/import_dataset.py` et consommées par M4. Le réentraînement reste
explicite via le pipeline M3 / Docker (`trainer`) ou DVC.

---

## 11. Tests et qualité

```bash
pytest
ruff check .
```

Couverture : **25 tests**.

- métriques MAE / RMSE / MAPE / WAPE (cas zéros inclus) ;
- splits chronologiques et absence de fuite dans le walk-forward ;
- sélection du meilleur modèle ;
- préparation des séries (trous, doublons, colonnes, produit inconnu) ;
- variables externes et demande censurée ;
- service de prévision (format de sortie, bornes, demande cumulée) ;
- entraînement de bout en bout et multi-produits ;
- Croston sur demande intermittente ;
- journalisation MLflow, runs parent/enfant et Model Registry.

La CI GitHub Actions exécute `ruff check .` puis `pytest`.

---

## 12. Limites connues

- **Variables exogènes absentes du dataset réel** : `promo`, `is_holiday` et `stockout_flag` sont supportées par le code mais pas fournies par M2 actuellement.
- **Endpoints FastAPI, PostgreSQL et Streamlit** : intégrés dans la pile complète (M1/M4/M5) ; l'API lit les CSV M3 et M4 lit la table `prévisions`.
- **Mapping des identifiants** : assuré à l'import par `scripts/import_dataset.py` (référence texte → `produits.id`).
- **Produits sans historique** : aucun modèle *cold start* global ou par catégorie n’est implémenté ; M3 nécessite un historique suffisant.
- **Réentraînement périodique** : la capacité et le versionnage MLflow existent, la planification reste à brancher côté M5/exploitation.
- **Surveillance de dérive** : les écarts validation/test sont mesurables, mais aucune alerte automatique n’est encore configurée.
- **Garde-fou de parcimonie** : un modèle complexe peut être retenu avec un gain marginal en validation puis se dégrader sur le test ; un repli Naïve automatique pourrait être ajouté.
- **Taille des artefacts** : les modèles locaux et MLflow représentent plusieurs Go et ne sont pas versionnés dans Git ; le registry MLflow de production contient les versions entraînées côté serveur (5 produits via `params.yaml`).
