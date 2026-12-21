# dev-project-M3 — Demand Forecasting (M3) — README v2

Documentation **courante** du module **M3 — Demand Forecasting & Predictive
Analytics** du projet 09 « Assistant intelligent de gestion des stocks ».

- **Membre 3** : MOUSSA LAACHIRI Alae
- **Périmètre** : séries temporelles, Machine Learning, évaluation, prévisions
- **Branche de travail** : `feature/forecasting`
- **Version précédente** : `README-v1.md` (état initial, conservé comme historique)

Le module transforme un historique de ventes en prévisions de demande par
produit, avec intervalles de confiance, et sélectionne automatiquement le
meilleur modèle pour chaque produit.

---

## 1. Ce qui change en v2

La v1 contenait le squelette et un pipeline fonctionnel sur données
synthétiques. La v2 complète les briques M3 qui manquaient :

| Ajout v2 | Détail |
|---|---|
| **Walk-forward branché** | validation glissante de 3 fenêtres (30 jours) utilisée pour comparer et sélectionner les modèles |
| **Croston** | modèle dédié aux demandes intermittentes (9ᵉ candidat) |
| **Auto-SARIMA** | grid search AIC optionnel sur `(p, d, q)` |
| **Variables externes** | `promo` et `is_holiday` exploitées par les modèles ML |
| **Demande censurée** | les jours de rupture (`stockout_flag=1`) peuvent être exclus de l'entraînement |
| **Sélection adaptée** | métrique MAE imposée quand la demande est très intermittente (> 50 % de zéros) |
| **Intervalles partout** | toutes les baselines et Croston produisent désormais `borne_inf` / `borne_sup` |
| **Dataset multi-produits** | `data/sample/demand_demo.csv` : 3 profils de demande sur 2 ans |
| **CLI d'entraînement** | `python -m forecasting.train --input ...` |
| **Notebook exécuté** | `notebooks/03_model_comparison.ipynb` (EDA + comparaison + prévisions) |
| **EDA scriptable** | `scripts/eda.py` : statistiques, ADF, ACF/PACF, décomposition |
| **Tests du pipeline** | entraînement de bout en bout, multi-produits, Croston |
| **MLflow** | suivi des runs, empreinte dataset, Model Registry et versions des modèles |
| **CI + lint** | GitHub Actions : `ruff check .` puis `pytest` |

---

## 2. Arborescence

```text
dev-project-M3/
├── forecasting/                  # cœur du module M3
│   ├── data.py                   # contrat M2 → M3, séries, variables externes
│   ├── evaluation.py             # MAE, RMSE, MAPE, WAPE, splits, sélection
│   ├── baseline.py               # Naïve, Seasonal Naïve, SMA, EMA, Croston
│   ├── models/
│   │   ├── base.py               # ForecastOutput + interface ForecastModel
│   │   ├── statistical.py        # Holt-Winters + SARIMA (auto optionnel)
│   │   └── ml.py                 # Random Forest + Gradient Boosting
│   ├── train.py                  # entraînement, walk-forward, sélection, CLI
│   ├── mlflow_tracking.py        # suivi MLflow + Model Registry
│   ├── mlflow_model.py           # wrapper pyfunc pour servir les modèles
│   └── predict.py                # ForecastService (format table `prévisions`)
├── backend/
│   └── app/
│       ├── schemas/forecast.py   # contrats Pydantic
│       └── api/forecasts.py      # 3 routes FastAPI (implémentation M5)
├── data/sample/
│   └── demand_demo.csv           # dataset multi-produits de démonstration
├── notebooks/
│   └── 03_model_comparison.ipynb # notebook exécuté (EDA + comparaison)
├── scripts/
│   ├── load_dataset.py           # génération démo ou normalisation CSV
│   ├── eda.py                    # analyse exploratoire + figures
│   ├── run_notebook.py           # exécute le notebook avec nbclient
│   └── demo.py                   # démonstration mono-produit historique
├── results/
│   ├── metrics.csv               # synthèse par produit
│   ├── model_comparison.csv      # détail par produit et par modèle
│   └── figures/                  # courbes, décompositions, ACF/PACF
├── tests/unit/
│   ├── test_data.py
│   ├── test_evaluation.py
│   ├── test_service.py
│   ├── test_tracking.py          # MLflow + Model Registry
│   └── test_train.py
├── .github/workflows/ci.yml
├── requirements.txt
├── requirements-dev.txt
├── pyproject.toml
└── README-v2.md
```

Cette structure respecte la section 12.4 du cahier des charges :
`forecasting/` avec `models/`, `baseline.py`, `train.py`, `evaluation.py`,
`predict.py`, plus `backend/app/api/` et `backend/app/schemas/`.

---

## 3. Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
```

`requirements-dev.txt` ajoute `pytest`, `ruff`, `nbformat`, `nbclient` et
`ipykernel` (utiles au notebook et à la CI uniquement).

---

## 4. Contrat de données

> Le contrat détaillé à transmettre au prétraitement M2 est dans
> [`dataset/expected_data.md`](dataset/expected_data.md).

### 4.1 Entrée (M2 → M3)

Une ligne par **produit** et par **date** :

| Colonne | Type | Requis | Usage M3 |
|---|---|---|---|
| `product_id` | str | ✅ | clé produit |
| `date` | datetime | ✅ | axe temporel |
| `demand` | float ≥ 0 | ✅ | cible à prévoir |
| `promo` | 0/1 | ❌ | variable externe (ML) |
| `is_holiday` | 0/1 | ❌ | variable externe (ML) |
| `stockout_flag` | 0/1 | ❌ | 1 = rupture, demande censurée |

Les colonnes optionnelles sont détectées automatiquement. Si elles sont
absentes, le pipeline fonctionne normalement : les modèles ML n'ajoutent
simplement pas ces variables.

### 4.2 Sortie (table `prévisions`)

`id_produit`, `date_prevue`, `quantite_prevue`, `borne_inf`, `borne_sup`,
`modele`, `date_calcul`.

Les quantités et les bornes sont bornées à 0. Toutes les prévisions sont
générées par lots pour le catalogue.

---

## 5. Modèles candidats

| Famille | Modèles | Rôle |
|---|---|---|
| Baselines | Naïve, Seasonal Naïve, SMA, EMA | référence simple, détection de surapprentissage |
| Lissage | Holt-Winters (tendance + saisonnalité) | séries régulières |
| Statistique | SARIMA (auto-ARIMA optionnel) | autocorrélation, saisonnalité |
| Intermittent | Croston | demandes sporadiques |
| ML | Random Forest (200 arbres, `min_samples_leaf=3`), Gradient Boosting | non-linéarité, variables externes ; régularisation contre le surapprentissage |

Chaque modèle implémente l'interface `ForecastModel` :

```python
class ForecastModel(ABC):
    @classmethod
    def supports(cls, y: pd.Series) -> bool: ...
    def fit(self, y, exog=None) -> ForecastModel: ...
    def predict(self, horizon, alpha=0.05, future_exog=None) -> ForecastOutput: ...
```

`supports` permet d'écarter automatiquement un modèle inadapté (série trop
courte, Croston sur demande régulière, etc.). Ajouter un modèle ne demande
aucune modification du pipeline.

---

## 6. Pipeline d'entraînement

Pour chaque produit :

1. **Nettoyage** : tri, dédoublonnage, réindexation sur la fréquence,
   exclusion optionnelle des jours de rupture.
2. **Test final** : les `test_size` derniers jours (par défaut 30) sont mis
   de côté et ne servent jamais à la sélection.
3. **Validation walk-forward** : 3 fenêtres glissantes de 30 jours sur
   l'historique restant. Chaque candidat est réentraîné à chaque fenêtre ;
   les métriques sont moyennées.
4. **Repli holdout** : si l'historique est trop court pour le walk-forward,
   un unique découpage train/validation est utilisé.
5. **Sélection** : plus petit WAPE (puis MAE en cas d'égalité). Si la série
   est très intermittente (`zero_ratio > 0.5`), la sélection utilise la MAE,
   car MAPE/WAPE y sont instables. Le `zero_ratio` et l'éligibilité des
   modèles sont calculés uniquement sur l'historique hors test (aucune fuite).
6. **Test final** : le modèle retenu est évalué sur le test mis de côté ;
   `validation_*` et `test_*` sont journalisés pour contrôler le
   surapprentissage/sous-apprentissage.
7. **Réentraînement** : le modèle est réentraîné sur tout l'historique.
8. **Persistance** : `model.joblib` compressé + `metadata.json` dans
   `artifacts/forecasting/<product_id>/`, métriques dans `results/`.

Aucun découpage aléatoire n'est utilisé : l'ordre du temps est toujours
respecté. Les features ML (lags, moyennes/écarts glissants) sont décalées
d'au moins un jour pour que la cible ne soit jamais dans les variables
explicatives.

### Intervalles de confiance

| Modèle | Méthode |
|---|---|
| Naïve, Seasonal Naïve, SMA, EMA, Croston | quantiles empiriques des résidus |
| Holt-Winters | écart-type des résidus × z × √h (approximation) |
| SARIMA | intervalle natif `statsmodels` |
| Random Forest, Gradient Boosting | quantiles empiriques des résidus |

L'intervalle Holt-Winters est une approximation documentée : `statsmodels`
n'expose pas d'intervalle natif pour ce modèle.

---

## 7. Utilisation

### 7.1 Générer le dataset de démonstration

```bash
python scripts/load_dataset.py --demo
```

Écrit `data/sample/demand_demo.csv` : 3 produits sur 730 jours.

- `P001` : demande régulière, saisonnalité hebdomadaire, tendance ;
- `P002` : demande promotionnelle, ruptures ;
- `P003` : demande intermittente.

### 7.2 Normaliser un dataset existant

```bash
python scripts/load_dataset.py --input mon_fichier.csv
```

Le script reconnaît quelques synonymes de colonnes (`id_produit`, `ds`,
`quantity`, `ventes`, etc.), vérifie le contrat et écrit
`data/processed/demand.csv`.

### 7.3 Analyse exploratoire

```bash
python scripts/eda.py --input data/sample/demand_demo.csv
```

Affiche les statistiques par produit, le test ADF, et écrit dans
`results/figures/` : courbes de demande, décompositions, ACF/PACF.

### 7.4 Entraînement en ligne de commande

```bash
python -m forecasting.train \
  --input data/sample/demand_demo.csv \
  --folds 3 \
  --drop-stockouts
```

Options principales :

| Option | Défaut | Rôle |
|---|---|---|
| `--freq` | `D` | fréquence (`D`, `W`, `MS`) |
| `--test-size` | `30` | jours de test final |
| `--folds` | `3` | fenêtres walk-forward (`1` = holdout) |
| `--fold-horizon` | `30` | horizon de chaque fenêtre |
| `--sarima-auto` | désactivé | grid search AIC (plus lent) |
| `--drop-stockouts` | désactivé | exclure les jours de rupture |
| `--artifacts` | `artifacts/forecasting` | dossier des modèles |
| `--results` | `results` | dossier des métriques |
| `--mlflow` / `--no-mlflow` | activé | active/désactive le suivi MLflow |
| `--mlflow-tracking-uri` | `$MLFLOW_TRACKING_URI` ou `sqlite:///mlflow.db` | backend MLflow |
| `--mlflow-experiment` | `m3-demand-forecasting` | expérience MLflow |
| `--mlflow-register-models` / `--no-mlflow-register-models` | activé | enregistre le modèle dans le Model Registry |
| `--mlflow-model-prefix` | `m3_forecast` | préfixe des modèles enregistrés |
| `--mlflow-run-name` | `train_all-<horodatage>` | nom du run parent |
| `--n-jobs` | `1` | produits entraînés en parallèle (`8` conseillé sur 8 cœurs) |

### 7.5 Suivi et versionnage MLflow

Chaque entraînement est journalisé dans MLflow (activé par défaut en CLI) :

- un **run parent** `train_all-<horodatage>` par lot, avec l'empreinte SHA-256 du dataset, les paramètres et les CSV de résultats en artefacts ;
- un **run enfant** `product_<product_id>` par produit, avec les métriques `validation_*` / `test_*`, la comparaison des modèles et l'état du modèle (`model.joblib` + `metadata.json`) ;
- un **modèle pyfunc** enregistré dans le Model Registry sous `m3_forecast_<product_id>` ; chaque réentraînement crée une nouvelle version (`1`, `2`, …) ;
- les colonnes `mlflow_run_id` et `mlflow_model_version` dans `results/metrics.csv`.

Le backend local par défaut utilise SQLite et le dossier `mlartifacts/` (ignorés par Git) :

```bash
python -m forecasting.train \
  --input data/dataset/M2_donnees_entrainement/training_data.csv \
  --folds 3 \
  --n-jobs 8 \
  --mlflow-experiment m3-demand-forecasting
```

> Le catalogue complet contient 1 855 produits : l'entraînement complet est long.
> Pour valider la chaîne MLflow, filtrer d'abord un ou quelques produits.
> `--n-jobs` parallélise l'entraînement par produit dans des processus séparés ;
> les runs MLflow sont journalisés par le processus principal dans le run parent.

Consulter l'interface MLflow :

```bash
mlflow ui \
  --backend-store-uri sqlite:///mlflow.db \
  --default-artifact-root ./mlartifacts \
  --port 5000
```

Pour un serveur MLflow distant, passer `--mlflow-tracking-uri http://...` ou définir `MLFLOW_TRACKING_URI` (et éventuellement `MLFLOW_REGISTRY_URI`).

Recharger un modèle versionné depuis le registry :

```python
import mlflow
import pandas as pd

model = mlflow.pyfunc.load_model("models:/m3_forecast_10002/1")
forecast = model.predict(pd.DataFrame({"horizon": [30]}))
```

Le script `scripts/demo.py` et les appels programmatiques gardent MLflow désactivé par défaut ; ils peuvent l'activer via `TrainConfig(mlflow_enabled=True, ...)`.

### 7.6 Notebook de comparaison

```bash
python -m ipykernel install --user --name dev-project-m3
python scripts/run_notebook.py
```

Le notebook `notebooks/03_model_comparison.ipynb` contient l'EDA, la
décomposition, ADF/ACF/PACF, la comparaison des 9 modèles, la sélection et
les graphiques de prévision. Il est déjà exécuté dans le dépôt.

### 7.7 Utilisation programmatique

```python
from forecasting.predict import ForecastService
from forecasting.train import TrainConfig, train_all

config = TrainConfig(test_size=30, walk_forward_folds=3)
report = train_all(demand_df, config)

print(report.summary)      # une ligne par produit
print(report.comparison)   # une ligne par (produit, modèle)

service = ForecastService(config.artifacts_dir)
forecast = service.generate("P001", horizon=30)
cumul = service.cumulative_demand("P001", lead_time=7)  # aide M4
```

Pour fournir les variables externes futures :

```python
forecast = service.generate(
    "P001",
    horizon=30,
    future_exog=future_promo_and_holidays,  # DataFrame indexé par date
)
```

À défaut, les valeurs futures de `promo` / `is_holiday` sont neutralisées à
0 par les modèles ML.

### 7.8 API (contrats M5)

| Méthode | Endpoint | État |
|---|---|---|
| POST | `/api/forecasts/generate` | contrat défini, implémentation M5 |
| GET | `/api/forecasts/metrics` | contrat défini, implémentation M5 |
| GET | `/api/forecasts/{product_id}` | contrat défini, implémentation M5 |

Les routes retournent `501` tant que M5 n'a pas branché `ForecastService` et
la base PostgreSQL. `/metrics` est déclaré avant `/{product_id}` pour éviter
un conflit de route.

---

## 8. Résultats sur le dataset de démonstration

Commande :

```bash
python -m forecasting.train --input data/sample/demand_demo.csv --folds 3 --drop-stockouts
```

| Produit | Modèle retenu | MAE | RMSE | MAPE | WAPE | Lecture |
|---|---|---:|---:|---:|---:|---|
| P001 | `random_forest` | 3.00 | 3.51 | **7.43 %** | 7.51 % | régulier : objectif < 20 % respecté |
| P002 | `random_forest` | 1.78 | 2.40 | **6.07 %** | 6.20 % | promos + ruptures : nette amélioration grâce à l'exclusion des ruptures |
| P003 | `naive` | 2.30 | 2.50 | 27.73 % | 160.47 % | intermittent : erreurs relatives non pertinentes, sélection sur MAE |

Observations :

- sur les deux produits à demande régulière ou promotionnelle, le MAPE de
  test est **sous l'objectif de 20 %** du cahier des charges ;
- `P002` passe de 15.5 % à 6.2 % de WAPE lorsque `--drop-stockouts` est
  activé : les jours de rupture ne sont plus appris comme des ventes nulles ;
- `P003` illustre la limite des erreurs relatives sur une demande
  intermittente (77 % de zéros). Croston reste disponible et la sélection
  bascule sur la MAE, conformément à la règle implémentée.

Les détails par modèle sont dans `results/model_comparison.csv` (colonnes
`strategy`, `mae`, `rmse`, `mape`, `wape`, `selected`).

---

## 9. Tests et qualité

```bash
pytest
ruff check .
```

Couverture : **25 tests**.

- métriques MAE / RMSE / MAPE / WAPE (cas zéros inclus) ;
- split chronologique et absence de fuite dans le walk-forward ;
- sélection du meilleur modèle ;
- préparation des séries (trous, doublons, colonnes, produit inconnu) ;
- variables externes et demande censurée ;
- service de prévision (format de sortie, bornes, demande cumulée) ;
- entraînement de bout en bout (`train_product`) ;
- entraînement multi-produits et écriture des résultats (`train_all`) ;
- Croston (candidat uniquement sur demande intermittente).

La CI GitHub Actions exécute `ruff check .` puis `pytest` sur Python 3.12.

---

## 10. Limites connues

- **Dataset réel non intégré** : le dépôt valide le module sur un dataset
  synthétique multi-produits. Le chargeur `scripts/load_dataset.py` est prêt
  à normaliser un CSV réel au contrat M3.
- **Variables externes futures** : `promo` et `is_holiday` ne sont connues
  qu'à l'historique. En production, M5 devra fournir le calendrier
  promotionnel via `future_exog`, sinon les modèles ML supposent 0.
- **Croston** : implémentation classique (taille / intervalle). Les variantes
  SBA/TSB ne sont pas incluses.
- **Auto-SARIMA** : grid search volontairement réduit (`p,q ≤ 2`, `d ≤ 1`)
  et désactivé par défaut pour maîtriser le temps d'entraînement.
- **Intervalle Holt-Winters** : approximation résiduelle, pas un intervalle
  natif `statsmodels`.
- **Endpoint API** : les 3 routes sont des contrats ; l'implémentation réelle
  (service + PostgreSQL) appartient à M5.
- **Temps d'entraînement** : environ 30 s pour 3 produits × 9 modèles × 3
  fenêtres walk-forward sur une machine de développement.

---

## 11. Prochaines étapes

1. **Brancher un dataset réel** (Kaggle, UCI, données de l'entreprise) via
   `scripts/load_dataset.py`, puis valider le MAPE sur 3 à 5 produits.
2. **Intégration M4** : exposer `cumulative_demand` et les bornes hautes pour
   le stock de sécurité / point de commande.
3. **Intégration M5** : implémenter les 3 endpoints, persister les
   prévisions dans PostgreSQL, planifier le réentraînement.
4. **Surveillance** : suivre la dérive des métriques et déclencher un
   réentraînement automatique.
5. **Extensions modélisation** : SBA/TSB pour l'intermittent, variables
   externes supplémentaires (prix, météo), backtesting par catégorie.

---

## 12. Historique documentaire

| Fichier | Statut |
|---|---|
| `README-v2.md` | **documentation courante** |
| `README-v1.md` | état initial, conservé comme historique |
| `docs/S1-M3-Forecasting-Plan.md` | plan initial S1, conservé comme historique |
