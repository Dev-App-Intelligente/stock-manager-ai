# README v1 — dev-project-M3

> ⚠️ **Document historique (v1).** Le dépôt a été simplifié depuis :
> `config.py` et `utils.py` ont été supprimés, `results/` a été ajouté et
> l'arborescence a été allégée. **Les exemples de code ci-dessous ne sont
> plus à jour** ; voir **`README.md`** pour l'état courant.

> **Projet 09 — Assistant intelligent de gestion des stocks**
> **Module M3 — Demand Forecasting & Predictive Analytics**
> Membre 3 : **MOUSSA LAACHIRI Alae**
> Version : **v1 (S1 — contrats + implémentation initiale)**
> Branche active : `feature/forecasting`

---

## 1. Objet de cette version

Cette v1 est l'implémentation concrète du plan `docs/S1-M3-Forecasting-Plan.md`.
Elle couvre le **cœur du module de prévision** : de la série temporelle brute
jusqu'à un modèle entraîné, évalué, sélectionné et capable de produire des
prévisions au format de la table `prévisions` du cahier des charges.

Ce qui fonctionne **réellement** aujourd'hui (vérifié par exécution) :

- 8 modèles candidats (baselines, statistiques, ML) entraînables ;
- split chronologique `train / validation / test` ;
- calcul des métriques **MAE, RMSE, MAPE, WAPE** ;
- sélection automatique du meilleur modèle **par produit** (WAPE puis MAE) ;
- persistance du modèle retenu (`joblib` + `metadata.json`) ;
- réentraînement complet sur l'historique ;
- génération de prévisions avec **intervalle de confiance** ;
- sortie au **format exact de la table `prévisions`** ;
- traitement par lots de tout le catalogue ;
- contrats Pydantic + routes FastAPI (squelette, implémentation M5 à venir) ;
- 8 tests unitaires qui passent.

Ce qui n'est **pas** encore implémenté est listé honnêtement en
[section 10](#10-ce-qui-nest-pas-implémenté-dans-la-v1).

---

## 2. Arborescence réelle du dépôt

```text
dev-project-M3/
├── README.md                          # README initial (installation rapide)
├── README-v1.md                       # ce document
├── requirements.txt
├── pyproject.toml                     # config pytest (pythonpath = ["."])
├── .gitignore
├── docs/
│   └── S1-M3-Forecasting-Plan.md      # plan S1 complet (1146 lignes)
├── forecasting/
│   ├── __init__.py
│   ├── config.py
│   ├── utils.py
│   ├── evaluation.py
│   ├── baseline.py
│   ├── models/
│   │   ├── __init__.py
│   │   ├── base.py
│   │   ├── statistical.py
│   │   └── ml.py
│   ├── train.py
│   └── predict.py
├── backend/
│   └── app/
│       ├── schemas/
│       │   ├── __init__.py
│       │   └── forecast.py
│       └── api/
│           ├── __init__.py
│           └── forecasts.py
├── tests/
│   └── unit/
│       ├── test_evaluation.py
│       └── test_service.py
├── scripts/
│   └── demo.py
└── artifacts/                         # généré, ignoré par Git
    └── forecasting/
        └── <product_id>/
            ├── model.joblib
            └── metadata.json
```

---

## 3. Description fichier par fichier

### 3.1 `forecasting/config.py`

Définit `TrainingConfig`, la configuration unique utilisée par l'entraînement.

| Paramètre | Défaut | Rôle |
|---|---|---|
| `freq` | `"D"` | fréquence de la série (`D`, `W`, `MS`) |
| `horizon` | `30` | horizon de prévision par défaut |
| `season_length` | `7` | période saisonnière (7 = semaine) |
| `validation_size` | `30` | taille du jeu de validation |
| `test_size` | `30` | taille du jeu de test |
| `ma_window` | `7` | fenêtre des moyennes mobiles |
| `alpha` | `0.05` | risque de l'intervalle de confiance (IC 95 %) |
| `random_state` | `42` | reproductibilité des modèles ML |
| `primary_metric` | `"wape"` | métrique de sélection principale |
| `tie_breaker` | `"mae"` | métrique de départage |
| `artifacts_dir` | `artifacts/forecasting` | répertoire de sauvegarde des modèles |

### 3.2 `forecasting/utils.py`

Fonctions utilitaires de manipulation temporelle.

| Fonction | Rôle |
|---|---|
| `infer_frequency(index, default="D")` | déduit la fréquence d'un `DatetimeIndex` (compatible pandas 3/4) |
| `future_index(last_date, horizon, freq="D")` | construit les `horizon` dates futures |
| `as_series(df, product_id, ...)` | extrait une série propre pour un produit, déduplique, trie, réindexe et comble les trous avec `0` |
| `clip_non_negative(series)` | borne les valeurs à ≥ 0 |

Le contrat d'entrée attendu est : `product_id`, `date`, `demand`.

### 3.3 `forecasting/evaluation.py`

Cœur de l'évaluation (M3.6). Toutes les fonctions sont pures et testées.

| Fonction | Détail |
|---|---|
| `mae(y_true, y_pred)` | moyenne des erreurs absolues |
| `rmse(y_true, y_pred)` | racine de la moyenne des erreurs au carré |
| `mape(y_true, y_pred, epsilon=1e-9)` | MAPE en %, **ignore les cibles nulles**, retourne `NaN` si tout est nul |
| `wape(y_true, y_pred)` | erreur absolue pondérée en %, **robuste aux zéros** |
| `evaluate_forecast(y_true, y_pred)` | retourne les 4 métriques dans un dict |
| `chronological_split(series, validation_size, test_size)` | split strict `train / validation / test`, sans mélange |
| `walk_forward_splits(series, n_splits, horizon, gap=0)` | validation glissante, avec `gap` anti-fuite |
| `select_best_model(results, primary="wape", tie_breaker="mae")` | trie les modèles et retourne le meilleur |

> `walk_forward_splits` est **implémenté et testé**, mais pas encore utilisé
> dans `train.py` (voir section 10).

### 3.4 `forecasting/models/base.py`

Définit le contrat commun à tous les modèles.

- `ForecastOutput` (dataclass) : `mean`, `lower`, `upper`, `model_name`.
  Les index sont normalisés en `DatetimeIndex`.
- `ForecastModel` (ABC) : `supports(y)`, `fit(y)`, `predict(horizon, alpha=0.05)`.

C'est ce qui rend le module **extensible** : ajouter un modèle = implémenter
cette interface, sans toucher à `train.py` ni à `predict.py`.

### 3.5 `forecasting/baseline.py`

Trois baselines (M3.2), toutes avec prévision constante ou saisonnière :

| Classe | Nom interne | Principe |
|---|---|---|
| `NaiveModel` | `naive` | répète la dernière valeur observée |
| `SeasonalNaiveModel(season_length)` | `seasonal_naive` | répète la dernière saison complète |
| `MovingAverageModel(window, kind)` | `sma_7` / `ema_7` | moyenne simple (SMA) ou exponentielle (EMA) |

### 3.6 `forecasting/models/statistical.py`

| Classe | Nom | Détail |
|---|---|---|
| `ExponentialSmoothingModel` | `exp_smoothing` | Holt-Winters via `statsmodels` (tendance + saisonnalité, IC natif) |
| `SarimaModel` | `sarima` | `SARIMAX` avec ordre `(1,1,1)` et saisonnier `(0,1,1,7)` par défaut, IC natif |

Conditions d'application : ≥ 21 points pour le lissage exponentiel, ≥ 30 pour SARIMA.

### 3.7 `forecasting/models/ml.py`

Prévision ML multi-pas **récursive** avec `scikit-learn`.

- `build_supervised(y, lags, rolling, add_calendar)` :
  - lags `1, 2, 3, 7, 14, 28` ;
  - moyennes et écarts-types glissants `7` et `14` (décalés pour éviter la fuite) ;
  - features calendaires : jour de semaine, jour, mois, semaine ISO, week-end.
- `_RecursiveSklearnModel` : entraîne un régresseur, puis prédit pas à pas en
  réinjectant chaque valeur prédite dans l'historique.
- Intervalles de confiance approximés par les **quantiles des résidus**.
- `RandomForestModel` : 300 arbres.
- `GradientBoostingModel` : 300 estimateurs, learning rate 0.05, profondeur 3.
- Condition d'application : ≥ 48 points (max lag + max fenêtre + 10).

### 3.8 `forecasting/train.py` (M3.3 → M3.8)

| Fonction | Rôle |
|---|---|
| `build_candidates(y, cfg)` | construit les 8 modèles candidats applicables à la série |
| `_fit_predict_metrics(model, train, truth, alpha)` | entraîne, prédit et calcule les métriques |
| `train_product(series, cfg)` | pipeline complet pour **un produit** |
| `save_model(model, metadata, out_dir)` | sauvegarde `model.joblib` + `metadata.json` |
| `train_all(demand_df, cfg)` | boucle sur tout le catalogue et retourne un résumé |

Déroulé exact de `train_product` :

1. split chronologique `train / validation / test` (30 / 30 par défaut) ;
2. entraînement de chaque candidat sur `train` ;
3. prédiction sur `validation` et calcul MAE/RMSE/MAPE/WAPE ;
4. sélection du meilleur via `select_best_model` (WAPE puis MAE) ;
5. réentraînement du modèle retenu sur `train + validation` ;
6. évaluation finale sur `test` (métriques de test) ;
7. réentraînement final sur **tout** l'historique ;
8. sauvegarde dans `artifacts/forecasting/<product_id>/`.

`metadata.json` contient : produit, modèle retenu, fréquence, saisonnalité,
alpha, date d'entraînement, nombre d'observations, métriques de validation de
**tous** les modèles, métriques de test, et la config complète.

`train_all` est tolérant aux erreurs : un produit en échec est marqué
`status = "error"` sans interrompre le reste du catalogue (traitement par lots).

### 3.9 `forecasting/predict.py` (M3.9 — service de prévision)

Classe `ForecastService(registry_dir)` :

| Méthode | Rôle |
|---|---|
| `list_products()` | liste les produits ayant un modèle sauvegardé |
| `_load(product_id)` | charge le modèle + ses métadonnées |
| `generate(product_id, horizon=30, alpha=None)` | retourne un `DataFrame` au format table `prévisions` |
| `generate_batch(product_ids=None, ...)` | génère tout le catalogue, retourne `(data, erreurs)` |
| `cumulative_demand(product_id, lead_time)` | somme des prévisions sur le délai de livraison (aide M4 / F13) |

Colonnes produites par `generate` (ordre exact) :

```text
id_produit, date_prevue, quantite_prevue, borne_inf, borne_sup, modele, date_calcul
```

Les valeurs sont bornées à ≥ 0 et les dates au pas de la fréquence du modèle.

### 3.10 `backend/app/schemas/forecast.py` (contrat Pydantic)

| Modèle | Champs |
|---|---|
| `ForecastGenerateRequest` | `product_ids` (None = tout), `horizon` 1–365, `freq` ∈ {D, W, MS}, `alpha` ∈ ]0,1[, `force_retrain` |
| `ForecastPoint` | `date_prevue`, `quantite_prevue` ≥ 0, `borne_inf`, `borne_sup` |
| `ProductForecast` | `id_produit`, `modele`, `date_calcul`, `points` |
| `ForecastGenerateResponse` | `generated_at`, `horizon`, `forecasts`, `errors` |
| `ForecastMetrics` | `id_produit`, `modele`, `mae`, `rmse`, `mape`, `wape`, `n_train`, `n_test`, `trained_at` |

### 3.11 `backend/app/api/forecasts.py` (contrat API)

| Méthode | Route | État v1 |
|---|---|---|
| POST | `/api/forecasts/generate` | contrat défini, retourne `501` |
| GET | `/api/forecasts/metrics` | contrat défini, retourne `501` |
| GET | `/api/forecasts/{product_id}` | contrat défini, retourne `501` |

> `/metrics` est déclaré **avant** `/{product_id}` pour éviter que `metrics`
> soit interprété comme un identifiant produit.

Le câblage réel (injection de `ForecastService`, persistance PostgreSQL) relève
de **M5**.

### 3.12 `tests/unit/`

`test_evaluation.py` (7 tests) :

1. MAE et RMSE ;
2. WAPE robuste aux zéros ;
3. MAPE ignore les cibles nulles ;
4. MAPE retourne `NaN` si tout est nul ;
5. ordre du split chronologique ;
6. absence de fuite dans le walk-forward ;
7. `select_best_model` choisit le plus faible WAPE.

`test_service.py` (1 test) : sauvegarde un modèle naïf, le recharge via
`ForecastService`, vérifie les 7 colonnes de sortie, le décalage des dates,
la positivité et la demande cumulée.

### 3.13 `scripts/demo.py`

Démonstration exécutable : génère 400 jours de demande synthétique
(tendance + saisonnalité hebdomadaire + bruit, `seed=42`), entraîne tous les
candidats, affiche le résumé et une prévision à 7 jours.

### 3.14 `docs/S1-M3-Forecasting-Plan.md`

Le plan S1 complet (contrats, arborescence, signatures, squelettes, checklist).

---

## 4. Flux de fonctionnement

```text
DataFrame (product_id, date, demand)
        │
        ▼
as_series()                    # nettoyage + réindexation
        │
        ▼
chronological_split()          # train | validation | test
        │
        ▼
build_candidates()             # 8 modèles
        │
        ├── fit(train) ──► predict(len(val)) ──► MAE/RMSE/MAPE/WAPE
        │
        ▼
select_best_model()            # WAPE puis MAE
        │
        ├── fit(train+val) ──► évaluation test
        │
        ▼
fit(tout l'historique)
        │
        ▼
save_model() ──► artifacts/forecasting/<id>/model.joblib + metadata.json
        │
        ▼
ForecastService.generate() ──► DataFrame format `prévisions`
        │
        ▼
POST /api/forecasts/generate   # à brancher en M5
```

---

## 5. Contrats de données

### 5.1 Entrée (M2 → M3)

| Colonne | Type | Requis | Remarque |
|---|---|---|---|
| `product_id` | str | ✅ | identifiant stable |
| `date` | datetime | ✅ | triée, sans doublon |
| `demand` | float ≥ 0 | ✅ | `0` = aucune vente |
| `promo` | 0/1 | ❌ | prévu au contrat, **non exploité** en v1 |
| `is_holiday` | 0/1 | ❌ | prévu au contrat, **non exploité** en v1 |
| `stockout_flag` | 0/1 | ❌ | prévu au contrat, **non exploité** en v1 |

### 5.2 Sortie (table `prévisions`)

| Colonne | Produit par |
|---|---|
| `id_produit` | `ForecastService.generate` |
| `date_prevue` | index futur du modèle |
| `quantite_prevue` | moyenne prévue, bornée ≥ 0 |
| `borne_inf` / `borne_sup` | IC 95 % (statsmodels ou quantiles de résidus) |
| `modele` | nom interne du modèle |
| `date_calcul` | horodatage UTC naïf |

---

## 6. Installation et exécution

```bash
cd ~/Projects/dev-project-M3
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Tests

```bash
pytest
```

Résultat obtenu :

```text
........                                                                 [100%]
8 passed
```

### Démonstration

```bash
python scripts/demo.py
```

Résultat obtenu sur le jeu synthétique :

```text
Dataset : 400 jours de demande pour 1 produit(s)

=== Comparaison / sélection ===
product_id  model status  test_mae  test_rmse  test_mape  test_wape
      P001 sarima     ok  1.668238   2.162666   6.194311   5.650764

=== Prévision à 7 jours (format table `prévisions`) ===
id_produit date_prevue  quantite_prevue  borne_inf  borne_sup modele  date_calcul
      P001  2025-02-04        34.172018  30.409071  37.934964 sarima  ...
      P001  2025-02-05        35.139198  31.363847  38.914549 sarima  ...
      P001  2025-02-06        32.665587  28.890012  36.441162 sarima  ...
      P001  2025-02-07        27.409663  23.634075  31.185251 sarima  ...
      P001  2025-02-08        25.219642  21.444053  28.995231 sarima  ...
      P001  2025-02-09        26.337288  22.561699  30.112877 sarima  ...
      P001  2025-02-10        30.440441  26.664852  34.216030 sarima  ...
```

Interprétation : sur ce jeu, SARIMA obtient un **WAPE de 5,65 %** et un
**MAPE de 6,19 %**, en dessous de l'objectif du cahier des charges
(MAPE < 20 % sur les produits à demande régulière).

### Utilisation programmatique

```python
from forecasting.config import TrainingConfig
from forecasting.train import train_all
from forecasting.predict import ForecastService

config = TrainingConfig(validation_size=30, test_size=30)
summary = train_all(demand_df, config)       # demand_df : product_id, date, demand

service = ForecastService(config.artifacts_dir)
forecast = service.generate("P001", horizon=30)
cumul = service.cumulative_demand("P001", lead_time=7)
```

---

## 7. Environnement validé

| Élément | Version |
|---|---|
| Python | 3.13.15 |
| pandas | 3.1.2 |
| numpy | 2.5.5 |
| scikit-learn | 1.9.1 |
| statsmodels | 0.15.0 |
| FastAPI | 0.165.2 |
| pydantic | 2.14.4 |
| pytest | 9.2.0 |

---

## 8. Git

| Branche | Commit | Contenu |
|---|---|---|
| `main` | `59a5e7c` | initialisation, plan S1, docs |
| `develop` | `59a5e7c` | même base, branche d'intégration |
| `feature/forecasting` | `8358920` | implémentation M3 complète (code + tests) |

Flux prévu : `feature/forecasting` → Pull Request → `develop` → `main`.

---

## 9. Choix techniques et justifications

| Choix | Raison |
|---|---|
| Split **chronologique** uniquement | interdit par nature en séries temporelles ; un split aléatoire crée de la fuite |
| **WAPE** comme métrique principale | la demande contient des zéros ; MAPE y est inexploitable |
| MAPE ignoré quand la cible est nulle | évite les divisions par zéro et les valeurs infinies |
| Baselines obligatoires | exigence du CDC : comparer à une méthode de référence simple |
| Interface `ForecastModel` | ajout de modèles sans modifier le pipeline (évolutivité) |
| Sélection **par produit** | un modèle global n'est pas optimal pour tous les produits (F8) |
| IC via résidus pour le ML | les arbres ne fournissent pas d'IC natif |
| `joblib` + `metadata.json` | modèle rechargeable et métriques auditables (F11) |
| Prévisions bornées à 0 | une demande négative n'a pas de sens métier |
| Traitement par lots | contrainte de performance du CDC (tout le catalogue) |
| Bornes `alpha=0.05` | IC 95 % par défaut, paramétrable par l'API |

---

## 10. Ce qui n'est PAS implémenté dans la v1

Cette section est importante : la v1 est un socle fonctionnel, pas le module
complet du cahier des charges.

| Élément | État | Prévu |
|---|---|---|
| Dataset réel | ❌ | S2 (M2) |
| Nettoyage avancé (doublons, aberrants, demande censurée) | partiel (`as_series` seulement) | S2 (M2) |
| Notebook `03_model_comparison.ipynb` | ❌ | S3 |
| Walk-forward utilisé dans `train.py` | fonction prête, non branchée | S3 |
| Auto-ARIMA / grid search d'ordres | ❌ (ordres fixes) | S3 |
| Variables externes `promo` / `is_holiday` | colonnes du contrat, non consommées | S3 |
| Gestion de la demande intermittente (Croston) | ❌ | S3/S4 |
| Réentraînement périodique automatisé (F11) | ❌ (relancer `train_all` à la main) | S4 |
| Persistance PostgreSQL de la table `prévisions` | ❌ | M5 |
| Implémentation réelle des endpoints FastAPI | ❌ (retournent `501`) | M5 |
| `backend/app/main.py` (application FastAPI) | ❌ | M5 |
| Intégration Streamlit / dashboard | ❌ | M5 |
| Tests d'intégration et de bout en bout | ❌ | S5/S6 |
| Docker | ❌ | M5 |

---

## 11. Prochaines étapes (S2 / S3)

1. **Brancher le dataset réel** fourni par M2 et valider le contrat
   `product_id, date, demand`.
2. **Nettoyage / agrégation** : gérer les trous, les doublons, les valeurs
   aberrantes et les jours de rupture (`stockout_flag`).
3. **Notebook `03_model_comparison.ipynb`** : EDA temporelle, décomposition,
   ACF/PACF, stationnarité, comparaison visuelle des modèles.
4. **Walk-forward** dans `train.py` pour une évaluation plus robuste.
5. **Grid search SARIMA** (ordres `p,d,q` et saisonniers) et éventuellement
   `pmdarima`/`auto_arima` si la stack le permet.
6. **Features externes** (promotions, jours fériés) et **Croston** pour les
   produits intermittents.
7. **Réentraînement** planifié et suivi de la dérive des métriques.
8. **Câblage API** avec M5 : `ForecastService` → endpoints → PostgreSQL.

---

## 12. Commandes utiles

```bash
# état du dépôt
git status
git log --oneline --all --graph

# tests
pytest
pytest tests/unit/test_evaluation.py -v

# démo
python scripts/demo.py

# inspection d'un modèle sauvegardé
cat artifacts/forecasting/P001/metadata.json
```

---

*Document généré pour la v1 du module M3. Il décrit uniquement ce qui est
effectivement présent et exécutable dans le dépôt à ce stade.*
