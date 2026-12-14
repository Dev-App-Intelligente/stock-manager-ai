# dev-project-M3 — Demand Forecasting (M3)

> **Documentation courante : [README-v2.md](README-v2.md).**
> Ce fichier décrit l'état initial (v1) et reste conservé comme historique.

Module **M3 — Demand Forecasting & Predictive Analytics** du projet 09
« Assistant intelligent de gestion des stocks ».

- **Membre 3** : MOUSSA LAACHIRI Alae
- **Périmètre** : séries temporelles, Machine Learning, évaluation, prévisions
- **Branche** : `feature/forecasting`

Le module transforme un historique de ventes en prévisions de demande par
produit, avec intervalles de confiance, et sélectionne automatiquement le
meilleur modèle pour chaque produit.

---

## 1. Arborescence

```text
dev-project-M3/
├── forecasting/                  # cœur du module M3
│   ├── __init__.py
│   ├── data.py                   # préparation des séries (contrat M2 → M3)
│   ├── evaluation.py             # MAE, RMSE, MAPE, WAPE + splits + sélection
│   ├── baseline.py               # Naïve, Seasonal Naïve, SMA, EMA
│   ├── models/
│   │   ├── __init__.py
│   │   ├── base.py               # ForecastOutput + interface ForecastModel
│   │   ├── statistical.py        # Holt-Winters + SARIMA
│   │   └── ml.py                 # Random Forest + Gradient Boosting
│   ├── train.py                  # entraînement, comparaison, sélection, résultats
│   └── predict.py                # ForecastService (format table `prévisions`)
├── backend/
│   └── app/
│       ├── schemas/forecast.py   # contrats Pydantic
│       └── api/forecasts.py      # 3 routes FastAPI (implémentation M5)
├── results/                      # généré par train_all
│   ├── metrics.csv               # synthèse par produit
│   └── model_comparison.csv      # détail par produit et par modèle
├── artifacts/                    # généré à l'entraînement (ignoré par Git)
│   └── forecasting/<product_id>/model.joblib + metadata.json
├── tests/unit/
│   ├── test_data.py
│   ├── test_evaluation.py
│   └── test_service.py
├── scripts/demo.py
├── docs/S1-M3-Forecasting-Plan.md
├── requirements.txt
├── pyproject.toml
└── .gitignore
```

Cette structure respecte le cahier des charges (section 12.4) :
`forecasting/` avec `models/`, `baseline.py`, `train.py`, `evaluation.py`,
`predict.py`, plus `backend/app/api/` et `backend/app/schemas/`.

---

## 2. Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

---

## 3. Utilisation

### Démonstration complète

```bash
python scripts/demo.py
```

Le script génère 400 jours de demande synthétique, entraîne et compare tous
les modèles, écrit les résultats dans `results/`, puis produit une prévision
à 7 jours.

### Utilisation programmatique

```python
from forecasting.predict import ForecastService
from forecasting.train import TrainConfig, train_all

# demand_df contient : product_id, date, demand
config = TrainConfig(validation_size=30, test_size=30)
report = train_all(demand_df, config)

print(report.summary)      # une ligne par produit
print(report.comparison)   # une ligne par (produit, modèle)

service = ForecastService(config.artifacts_dir)
forecast = service.generate("P001", horizon=30)
cumul = service.cumulative_demand("P001", lead_time=7)  # aide M4
```

---

## 4. Contrats

### Entrée (M2 → M3)

| Colonne | Type | Requis |
|---|---|---|
| `product_id` | str | ✅ |
| `date` | datetime | ✅ |
| `demand` | float ≥ 0 | ✅ |
| `promo`, `is_holiday`, `stockout_flag` | 0/1 | ❌ (prévus, non exploités) |

### Sortie (table `prévisions`)

`id_produit`, `date_prevue`, `quantite_prevue`, `borne_inf`, `borne_sup`,
`modele`, `date_calcul`.

### API

| Méthode | Endpoint | État |
|---|---|---|
| POST | `/api/forecasts/generate` | contrat défini, implémentation M5 |
| GET | `/api/forecasts/metrics` | contrat défini, implémentation M5 |
| GET | `/api/forecasts/{product_id}` | contrat défini, implémentation M5 |

> `/metrics` est déclaré avant `/{product_id}` pour éviter un conflit de route.

---

## 5. Tests

```bash
pytest
```

Couverture actuelle :

- métriques MAE / RMSE / MAPE / WAPE (cas zéros inclus) ;
- split chronologique et absence de fuite dans le walk-forward ;
- sélection du meilleur modèle ;
- préparation des séries (trous, doublons, colonnes, produit inconnu) ;
- service de prévision (format de sortie, bornes, demande cumulée).

---

## 6. Résultats produits

`train_all` écrit deux fichiers :

| Fichier | Contenu |
|---|---|
| `results/metrics.csv` | une ligne par produit : modèle retenu + métriques de test |
| `results/model_comparison.csv` | une ligne par (produit, modèle) : métriques de validation + flag `selected` |

Chaque modèle retenu est sauvegardé dans
`artifacts/forecasting/<product_id>/` avec `model.joblib` et `metadata.json`
(métriques de tous les modèles, configuration, date d'entraînement).

---

## 7. État d'avancement

| Élément | Statut |
|---|---|
| Contrats de données et API | ✅ |
| Pipeline d'entraînement et sélection | ✅ |
| 8 modèles (baselines, statistiques, ML) | ✅ |
| Métriques et tests unitaires | ✅ |
| Prévisions avec intervalles de confiance | ✅ |
| Persistance des modèles et des résultats | ✅ |
| Dataset réel | ❌ (S2) |
| Notebook de comparaison | ❌ (S3) |
| Walk-forward branché dans l'entraînement | ⚠️ fonction prête |
| Auto-ARIMA, Croston, variables externes | ❌ (S3/S4) |
| Endpoints réels, PostgreSQL, UI, Docker | ❌ (M5) |

---

## 8. Notes techniques

- **Split chronologique uniquement** : jamais de `train_test_split` aléatoire.
- **WAPE** est la métrique principale : MAPE devient invalide quand la
  demande contient des zéros.
- Les prévisions sont bornées à 0 et générées **par lots** pour tout le
  catalogue.
- Chaque modèle implémente `fit` / `predict` / `supports`, ce qui permet
  d'en ajouter un sans modifier `train.py`.
