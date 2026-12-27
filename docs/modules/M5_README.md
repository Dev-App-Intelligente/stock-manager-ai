# Stock Manager AI — Application & intégration (M5)

Interface Streamlit multipage, client d'API complet et conteneurisation de
bout en bout reliant les modules M1 (PostgreSQL/FastAPI), M3 (prévisions) et
M4 (Stock Intelligence).

## Structure

```text
frontend/
├── Dockerfile              # Image de l'interface Streamlit
├── Home.py                 # Tableau de bord
├── pages/                  # 9 écrans : Produits, Stocks, Prévisions, Alertes,
│                           # Recommandations, Mouvements, Référentiels,
│                           # Paramètres, Administration
├── services/api_client.py  # Communication avec les API M1/M3 (~8000) et M4 (~8001)
├── services/ui.py          # Thème, formatage, auth/rôles, flash, journalisation
└── assets/style.css        # Thème partagé

backend/                    # API M1 : produits, mouvements, stock, référentiels,
                            # prévisions M3, auth/utilisateurs/journal
inventory_intelligence/     # API M4 : KPI, alertes, recommandations, seuils
docker-compose.yml          # Pile complète : db, api, m4, ui, pgadmin
tests/unit/                 # Tests client API et pages (sans service démarré)
docs/integration_matrix.md  # Contrats et état d'intégration
```

## Couverture fonctionnelle

- **F1–F5** : catalogue produits, mouvements, référentiels, état des stocks.
- **F6–F11** : prévisions M3 réelles (`/api/forecasts/*`) lues depuis
  `results/metrics.csv` et `results/previsions_m4.csv`.
- **F12–F21** : alertes, recommandations, regroupement fournisseur, export
  CSV, validation/rejet, seuils d'alerte M4 (`GET/PUT /settings`).
- **F22–F26** : tableau de bord M1/M4, priorités, paramètres et recalcul.
- **F27–F28** : authentification par jeton, permissions par rôle, gestion des
  utilisateurs et journal d'activité.

## Démarrer la pile complète avec Docker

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

Le conteneur `m4` monte `./dataset` en lecture seule et charge les prévisions
`results/previsions_m4.csv` ; s'il est absent, il bascule sur son jeu de
démonstration. Le conteneur `api` embarque `results/`.

## Démarrer sans Docker

```bash
docker compose up -d db
cd backend && uvicorn app.main:app --reload            # port 8000
python -m uvicorn inventory_intelligence.api.app:app --port 8001  # M4
streamlit run frontend/Home.py                          # port 8501
```

Variables principales : `STOCK_API_URL`, `M4_API_URL`, `STOCK_REQUIRE_AUTH`,
`SECRET_KEY`, `M4_DATASET_DIR`, `M4_FORECASTS_FILE`, `FORECAST_RESULTS_DIR`.
Ne jamais committer `.env`.

## Authentification

`STOCK_REQUIRE_AUTH=false` par défaut (accès local sans connexion, utilisé par
les tests). Avec `STOCK_REQUIRE_AUTH=true`, la connexion est obligatoire et les
permissions par rôle sont appliquées dans l'interface. Comptes de démonstration
(`admin123`) : `admin@stock.local`, `gestionnaire@stock.local`,
`achats@stock.local`, `direction@stock.local`.

## Tests

```bash
python -m pytest -o addopts='' tests -q
```

Les tests frontend simulent les réponses HTTP ; aucun service ni base de
données n'est requis. Les tests d'intégration M1 utilisent PostgreSQL
(`docker compose up -d db`).
