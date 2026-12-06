# dev-project-M3 — Demand Forecasting

Implémentation du module **M3 — Demand Forecasting & Predictive Analytics** du
projet 09 « Assistant intelligent de gestion des stocks ».

- **Membre 3** : MOUSSA LAACHIRI Alae
- **Périmètre** : séries temporelles, Machine Learning, évaluation, prévisions
- **Branche de travail** : `feature/forecasting`

## Contenu

```text
forecasting/
├── config.py         # TrainingConfig
├── utils.py          # fréquence, index futur, extraction de série
├── evaluation.py     # MAE, RMSE, MAPE, WAPE, splits chronologiques
├── baseline.py       # Naïve, Seasonal Naïve, SMA, EMA
├── models/
│   ├── base.py       # ForecastOutput + interface ForecastModel
│   ├── statistical.py# Exponential Smoothing, SARIMA
│   └── ml.py         # Random Forest, Gradient Boosting
├── train.py          # entraînement, comparaison, sélection, persistance
└── predict.py        # ForecastService (format table `prévisions`)
backend/app/          # schémas Pydantic + router FastAPI (contrat)
scripts/demo.py       # jeu de données synthétique de démonstration
tests/unit/           # tests unitaires (métriques, splits)
docs/                 # plan S1
```

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Tests

```bash
pytest
```

## Démonstration de bout en bout

```bash
python scripts/demo.py
```

Le script :

1. génère 400 jours de demande synthétique pour 1 produit ;
2. entraîne et compare tous les modèles candidats ;
3. sélectionne le meilleur (WAPE puis MAE) ;
4. sauvegarde le modèle dans `artifacts/forecasting/<product_id>/` ;
5. génère une prévision à 7 jours au format de la table `prévisions`.

## Contrat de données

Entrée (M2 → M3) :

| Colonne | Type | Requis |
|---|---|---|
| `product_id` | str | ✅ |
| `date` | datetime | ✅ |
| `demand` | float ≥ 0 | ✅ |
| `promo`, `is_holiday`, `stockout_flag` | 0/1 | ❌ |

Sortie (table `prévisions`) :

`id_produit`, `date_prevue`, `quantite_prevue`, `borne_inf`, `borne_sup`,
`modele`, `date_calcul`.

## Contrat API

| Méthode | Endpoint | Statut |
|---|---|---|
| POST | `/api/forecasts/generate` | contrat défini, implémentation M5 |
| GET | `/api/forecasts/metrics` | contrat défini, implémentation M5 |
| GET | `/api/forecasts/{product_id}` | contrat défini, implémentation M5 |

> ⚠️ `/metrics` doit être déclaré **avant** `/{product_id}` dans FastAPI.

## Notes

- Le split est **toujours chronologique** (jamais aléatoire).
- `MAPE` est ignoré quand la demande est nulle → `WAPE` est la métrique principale.
- Les prévisions sont générées **par lots** pour tout le catalogue.
