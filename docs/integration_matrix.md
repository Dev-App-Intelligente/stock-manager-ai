# Matrice d'intégration M5

État des contrats réellement observés sur la branche d'intégration `integration/backend`
(backend commun M1 + M3 + M4, PostgreSQL et interface Streamlit) au 21/12/2026.
Cette matrice sert de référence pour le raccordement de l'interface Streamlit ; elle ne remplace pas les contrats de chaque module.

## 1. Services et endpoints

Toutes les routes sont exposées par l'API commune FastAPI (`backend/app/main.py`) sur `http://localhost:8000`.

| Module | Endpoint | Usage M5 | État |
|---|---|---|---|
| M1 | `GET /health` | Vérification de disponibilité (API + base) | Vérifié (Docker) |
| M1 | `GET /produits` | Liste et recherche produits (`recherche`) | Vérifié (Docker) |
| M1 | `GET /stock/resume` | Indicateurs du tableau de bord | Vérifié (Docker) |
| M1 | `GET /stock/etat` | État du stock (`categorie`, `fournisseur`) | Vérifié (Docker) |
| M1 | `GET /mouvements` | Derniers mouvements (`limit`) | Vérifié (Docker) |
| M3 | `POST /api/forecasts/generate` | Génération des prévisions et persistance dans `previsions` | Vérifié (Docker, modèle `10002`) |
| M3 | `GET /api/forecasts/{product_id}` | Prévision stockée, sinon générée à la demande (`horizon`) | Vérifié (Docker) |
| M3 | `GET /api/forecasts/metrics` | Métriques de prévision lues dans `results/metrics.csv` (`product_id`) | Vérifié (Docker) |
| M4 | `GET /api/v1/stock-intelligence/kpis` | KPI Stock Intelligence | Vérifié (Docker) |
| M4 | `GET /api/v1/alerts` | Alertes (`level`, `status`) | Vérifié (Docker) |
| M4 | `PATCH /api/v1/alerts/{id}/status` | Mise à jour d'une alerte | Vérifié (Docker) |
| M4 | `GET /api/v1/recommendations` | Recommandations (`status`) | Vérifié (Docker) |
| M4 | `GET /api/v1/recommendations/export.csv` | Export CSV | Vérifié (Docker) |
| M4 | `POST /api/v1/recommendations/{id}/validate` | Validation | Vérifié (Docker) |
| M4 | `POST /api/v1/recommendations/{id}/reject` | Rejet (`motif`) | Vérifié (Docker) |

Précisions sur les routes M3 :

- `POST /api/forecasts/generate` accepte `product_ids` (liste ou `null` = tout le catalogue modélisé), `horizon`, `freq` (`D`, `W`, `MS`) et `alpha`. `force_retrain=true` renvoie `400` : le réentraînement passe par le pipeline M3/DVC.
- Un produit inconnu de M1 ou sans modèle entraîné est signalé dans `errors` sans bloquer les autres produits.
- `GET /api/forecasts/metrics` saute les lignes sans MAE/RMSE ; `mape` et `wape` sont optionnels car certaines lignes réelles sont incomplètes.
- Les routes M3 répondent `404` si le produit est absent du référentiel M1 et `503` si aucun modèle entraîné n'est disponible. Elles ne renvoient jamais de valeurs simulées.

## 2. Données M2 disponibles

| Archive | Fichier | Colonnes clés | Consommateur |
|---|---|---|---|
| `M2_donnees_stock.zip` | `produits.csv` | `reference`, `designation`, `id_categorie`, `id_fournisseur`, `prix_unitaire`, `stock_actuel` | M1 |
| `M2_donnees_stock.zip` | `mouvements.csv` | `reference_produit`, `type`, `quantite`, `date` | M1 |
| `M2_donnees_entrainement.zip` | `training_data.csv` | `product_id`, `date`, `demand` | M3 |
| `M2_features.zip` | `features_journalieres.csv` | `reference_produit`, `date`, `quantite_vendue`, features | M3 |

Les références observées dans les archives M2 sont de la forme `10002`, `10002R`, etc. (codes produit du dataset source). Les types de mouvement présents sont `entree`, `sortie` et `retour`, à quantité positive.

## 3. Référence produit unifiée

Convention retenue dans la branche M5 : **`produits.reference` (M1/M2, ex. `10002`) est l'unique référence produit**. Les autres champs (`reference_produit`, `product_id`, `product_reference`, `id_produit`) doivent transporter la même valeur.

| Source | Champ | Règle M5 |
|---|---|---|
| M2 / M1 | `reference`, `reference_produit` | Valeur de référence, ex. `10002` |
| M3 | `product_id`, `id_produit` | Même valeur que `reference`, ex. `10002` |
| M4 | `product_reference` | Même valeur que `reference`, ex. `10002` |
| Frontend M5 | Affichage, recherche, prévisions | Utilise uniquement cette référence ; aucune référence fictive (`ALI-001`, `P001`, `P-003`) n'est codée en dur |

L'adaptateur PostgreSQL M4 (`backend/app/services/m4_repository.py`) applique cette convention : l'identifiant produit M4 est `produits.reference`. Les mouvements M1 (`entree`, `sortie`, `retour`, `ajustement`) sont convertis vers les types M4 et seules les sorties comptent comme demande.

## 4. Limites connues

- Les modèles M3 ne sont pas versionnés dans Git : sans entraînement préalable, les routes de prévision répondent explicitement par une erreur (`503` ou entrée dans `errors`). Les artefacts sont lus depuis `./artifacts/forecasting` monté dans le conteneur API.
- Le jeu de démonstration M1 (`ALI-001`, etc.) et les références du dataset M2 (`10002`, etc.) ne sont pas encore alignés : l'import M2 dans PostgreSQL reste à exécuter pour un parcours complet sur le vrai catalogue.
- M4 calcule ses alertes et recommandations à partir de PostgreSQL, mais les décisions (statuts, validations, rejets) restent en mémoire dans le processus API ; leur persistance dans les tables `alertes` et `recommandations` n'est pas encore branchée.
- Les pages Alertes et Recommandations signalent ces limites.
- Aucune donnée n'est inventée côté interface : chaque écran n'affiche que la réponse réelle des API.

## 5. Tests

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest tests/unit
```

Les tests unitaires du client API, des pages Streamlit, de M3 et de M4 simulent les réponses HTTP ou utilisent des données locales : ils ne nécessitent ni PostgreSQL ni les services démarrés. Les tests d'intégration M1 (`tests/unit/test_*.py` PostgreSQL) utilisent la base configurée par `DATABASE_URL` lorsqu'elle est disponible.

## 6. Conteneurisation

| Élément | État |
|---|---|
| `backend/Dockerfile` + `backend/requirements-api.txt` | Image API commune (M1 + M3 + M4) sur le port 8000, healthcheck `/health` |
| `frontend/Dockerfile` | Image Streamlit sur le port 8501, healthcheck `/_stcore/health` |
| `docker-compose.yml` | Projet `stock-manager-ai-integration` : services `db` (PostgreSQL, port hôte 5433), `api` (8000), `ui` (8501) |
| `db` | Scripts `database/init/*.sql` exécutés au premier démarrage ; volume `pgdata` |
| `api` | Variables `DATABASE_URL`, `FORECAST_ARTIFACTS_DIR`, `FORECAST_RESULTS_DIR`, `FORECAST_METRICS_FILE` ; montages `./artifacts` et `./results` en lecture seule |
| `ui` | `STOCK_API_URL=http://api:8000`, `M4_API_URL=http://api:8000` (API interne du réseau Compose) |
| Ports surchargeables | `POSTGRES_PORT` (défaut 5433), `API_PORT` (défaut 8000), `UI_PORT` (défaut 8501) |
