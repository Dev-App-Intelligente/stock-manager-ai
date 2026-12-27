# Interface Streamlit (M5)

Application multipage de pilotage des stocks, reliée aux API réelles M1/M3
(port `8000`) et M4 (port `8001`).

## Pages

| Page | Fichier | Fonctionnalités |
|---|---|---|
| Tableau de bord | `Home.py` | KPI M1 et M4, recherche, filtres état/catégorie/fournisseur, graphiques, produits à surveiller, derniers mouvements, priorités M4 |
| Produits | `pages/1_Produits.py` | Recherche et filtres, création, modification, archivage et restauration |
| Stocks | `pages/2_Stocks.py` | État des stocks, filtres, KPI, graphiques, produits à risque |
| Prévisions | `pages/3_Previsions.py` | Génération de prévisions M3 (horizon, fréquence), graphique avec bornes de confiance, métriques des modèles |
| Alertes | `pages/4_Alertes.py` | Filtres niveau/statut/type/recherche, détail, historique, actions VUE / TRAITEE / IGNOREE |
| Recommandations | `pages/5_Recommandations.py` | Filtres statut/fournisseur, regroupement par fournisseur, export CSV, validation/ajustement et rejet |
| Mouvements | `pages/6_Mouvements.py` | Historique filtré (produit, type, période) et enregistrement entrée/sortie/retour/ajustement |
| Référentiels | `pages/7_Referentiels.py` | CRUD catégories, CRUD et activation/désactivation des fournisseurs |
| Paramètres | `pages/8_Parametres.py` | Seuils d'alerte M4 (F26), santé du moteur, recalcul manuel |
| Administration | `pages/9_Administration.py` | Utilisateurs et rôles, journal d'activité filtrable |

Les helpers partagés (thème, formatage, authentification, rôles et
journalisation) sont dans `services/ui.py`. Tous les appels HTTP passent par
`services/api_client.py`.

## Installation et lancement locaux

Depuis la racine du dépôt :

```bash
python -m venv .venv
source .venv/bin/activate        # Windows : .venv\Scripts\activate
pip install -r frontend/requirements.txt
```

Les API M1/M3 et M4 doivent être démarrées (voir le README racine), puis :

```bash
export STOCK_API_URL=http://localhost:8000
export M4_API_URL=http://localhost:8001
streamlit run frontend/Home.py
```

L'interface est disponible sur `http://localhost:8501`.

## Configuration

| Variable | Défaut | Rôle |
|---|---|---|
| `STOCK_API_URL` | `http://localhost:8000` | API M1 + routes M3 (`/api/forecasts/*`) |
| `M4_API_URL` | `http://localhost:8001` | API Stock Intelligence M4 |
| `STOCK_REQUIRE_AUTH` | `false` | `true` impose la connexion et applique les permissions par rôle |
| `API_TIMEOUT_SECONDS` | `15` | Délai maximal des requêtes HTTP |

## Authentification et rôles (F27, F28)

L'authentification est optionnelle et pilotée par `STOCK_REQUIRE_AUTH`
(`false` par défaut pour le développement et les tests). Lorsqu'elle est
activée, l'utilisateur doit se connecter via `POST /auth/login` ; les
permissions sont vérifiées dans l'interface (`can(permission)`) pour les
rôles `admin`, `gestionnaire_stock`, `responsable_achats` et `direction`.
Les actions de mutation sont journalisées via `POST /journal` (l'échec de
journalisation n'annule jamais l'action métier).

Comptes de démonstration (mot de passe `admin123`) :

- `admin@stock.local` (Administrateur)
- `gestionnaire@stock.local` (Gestionnaire de stock)
- `achats@stock.local` (Responsable achats)
- `direction@stock.local` (Direction)

## Docker

Le service `ui` est défini dans `docker-compose.yml` à la racine. Depuis la
racine :

```bash
cp .env.example .env
docker compose up -d --build
```

Le conteneur contacte `http://api:8000` et `http://m4:8001`, et expose
Streamlit sur `http://localhost:8501`. Vérification :
`curl http://localhost:8501/_stcore/health`.

## Tests

Depuis la racine :

```bash
python -m pytest tests/unit/test_api_client.py tests/unit/test_pages.py
```

Les tests simulent les réponses HTTP (aucun service ni base requis) et
utilisent `streamlit.testing.v1.AppTest` pour exécuter les pages.
