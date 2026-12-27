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
docker-compose.yml          # Pile complète : db, importer, api, m4, ui, pgadmin
tests/unit/                 # Tests client API et pages (sans service démarré)
docs/integration_matrix.md  # Contrats et état d'intégration
```

## Couverture fonctionnelle

- **F1–F5** : catalogue produits, mouvements, référentiels, état des stocks.
- **F6–F11** : prévisions M3 pré-calculées (`/api/forecasts/*`) lues depuis
  `results/metrics.csv` et `results/previsions_m4.csv` (consultation, aucun
  réentraînement à la volée).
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

Le service ponctuel `importer` attend PostgreSQL et importe une seule fois
`./dataset` et `./results` dans la base (`--apply --if-empty`), puis crée le
premier administrateur. `api` et `m4` ne démarrent qu'après sa réussite et
partagent la même base PostgreSQL : M4 y lit produits, mouvements, demande et
prévisions, et y persiste alertes, recommandations, paramètres et journal.
Aucun jeu de démonstration n'est utilisé. `api` embarque `results/` pour les
routes M3.

## Démarrer sans Docker

```bash
docker compose up -d db
cd backend && uvicorn app.main:app --reload            # port 8000
python -m uvicorn inventory_intelligence.api.app:app --port 8001  # M4
streamlit run frontend/Home.py                          # port 8501
```

Variables principales : `STOCK_API_URL`, `M4_API_URL`, `DATABASE_URL`,
`STOCK_REQUIRE_AUTH`, `SECRET_KEY`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`,
`FORECAST_RESULTS_DIR`, `M4_DEMAND_SOURCE`. Ne jamais committer `.env`.

## Authentification

`STOCK_REQUIRE_AUTH=true` par défaut : la connexion est obligatoire et les
permissions par rôle sont appliquées dans l'interface et dans les API M1/M4.
Le jeton M1 est accepté par M4 (même `SECRET_KEY`). Aucun compte ni mot de
passe par défaut n'est fourni : le premier administrateur est créé par
l'import (`ADMIN_EMAIL` / `ADMIN_PASSWORD`, ou mot de passe généré affiché
une fois dans les logs du service `importer`). La suite de tests désactive
l'authentification via `tests/conftest.py`.

## Tests

```bash
python -m pytest -o addopts='' tests -q
```

Les tests frontend simulent les réponses HTTP ; aucun service ni base de
données n'est requis. Les tests d'intégration M1 utilisent PostgreSQL
(`docker compose up -d db` et import via `scripts/import_dataset.py`) et
annulent leurs modifications.
