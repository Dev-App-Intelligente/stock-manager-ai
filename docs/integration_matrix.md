# Matrice d'intégration M5

État des contrats réellement observés et branchés dans l'application au
27/12/2026. Cette matrice sert de référence pour l'interface Streamlit ; elle
ne remplace pas les contrats détaillés de chaque module.

## 1. Services et endpoints

| Module | Base locale | Endpoint | Usage M5 | État |
|---|---|---|---|---|
| M1 | `http://localhost:8000` | `GET /health` | Vérification de disponibilité | Branché |
| M1 | `http://localhost:8000` | `GET/POST/PUT /produits`, `POST /produits/{id}/archiver|restaurer` | Catalogue produits (CRUD, archivage) | Branché |
| M1 | `http://localhost:8000` | `GET/POST/PUT/DELETE /categories`, `/fournisseurs` | Référentiels | Branché |
| M1 | `http://localhost:8000` | `GET/POST /mouvements` | Historique filtré et saisie des mouvements | Branché |
| M1 | `http://localhost:8000` | `GET /stock/resume`, `GET /stock/etat` | Tableau de bord et état des stocks | Branché |
| M1 | `http://localhost:8000` | `POST /auth/login`, `GET /auth/me` | Authentification Bearer | Branché (optionnel via `STOCK_REQUIRE_AUTH`) |
| M1 | `http://localhost:8000` | `GET/POST/PUT /utilisateurs` | Administration des comptes et rôles | Branché |
| M1 | `http://localhost:8000` | `GET/POST /journal` | Journal d'activité | Branché |
| M3 | `http://localhost:8000` | `POST /api/forecasts/generate` | Génération des prévisions | Branché (lit `results/`) |
| M3 | `http://localhost:8000` | `GET /api/forecasts/{product_id}` | Prévision d'un produit (`horizon`) | Branché |
| M3 | `http://localhost:8000` | `GET /api/forecasts/metrics` | Métriques de prévision (`product_id`) | Branché |
| M4 | `http://localhost:8001` | `GET /health` | Source de données M4 | Branché (`dataset_m2` ou `sample`) |
| M4 | `http://localhost:8001` | `GET /api/v1/stock-intelligence/kpis` | KPI Stock Intelligence | Branché |
| M4 | `http://localhost:8001` | `GET/PUT /api/v1/stock-intelligence/settings` | Seuils d'alerte et recalcul (F26) | Branché |
| M4 | `http://localhost:8001` | `POST /api/v1/stock-intelligence/run` | Recalcul manuel du moteur | Branché |
| M4 | `http://localhost:8001` | `GET /api/v1/alerts` | Alertes (`level`, `status`, `type`, `include_resolved`) | Branché |
| M4 | `http://localhost:8001` | `PATCH /api/v1/alerts/{id}/status` | Mise à jour d'une alerte (VUE/TRAITEE/IGNOREE) | Branché |
| M4 | `http://localhost:8001` | `GET /api/v1/recommendations` | Recommandations (`status`) | Branché |
| M4 | `http://localhost:8001` | `GET /api/v1/recommendations/grouped-by-supplier` | Regroupement par fournisseur | Branché |
| M4 | `http://localhost:8001` | `GET /api/v1/recommendations/export.csv` | Export CSV | Branché |
| M4 | `http://localhost:8001` | `POST /api/v1/recommendations/{id}/validate` | Validation / ajustement | Branché |
| M4 | `http://localhost:8001` | `POST /api/v1/recommendations/{id}/reject` | Rejet (`motif`) | Branché |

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

## 4. État des limites connues

- M4 fonctionne en mémoire (`InMemoryRepository`) : les statuts d'alertes et
  de recommandations survivent aux recalculs du moteur, mais pas au
  redémarrage du service. Le repository PostgreSQL/SQLAlchemy pourra être
  branché ultérieurement.
- Sans dataset M2 monté, M4 bascule sur son jeu de démonstration ; la page
  Alertes affiche alors la source réellement renvoyée par `/health`.
- L'authentification est optionnelle (`STOCK_REQUIRE_AUTH=false` par défaut) ;
  activée, elle applique les permissions par rôle dans l'interface.
- Les mises à jour de seuils M4 (`PUT /settings`) sont en mémoire et
  déclenchent un recalcul immédiat.
- Aucune donnée n'est inventée côté interface : chaque écran n'affiche que la
  réponse réelle des API.

## 5. Tests

```bash
python -m pytest -o addopts='' tests -q
```

Les tests du client API et des pages Streamlit simulent les réponses HTTP :
ils ne nécessitent ni PostgreSQL ni les services M1/M3/M4 démarrés. Avec
PostgreSQL lancé (`docker compose up -d db`), les tests d'intégration M1
s'exécutent également.

## 6. Conteneurisation

| Élément | État |
|---|---|
| `backend/Dockerfile` | Défini (API M1/M3 sur le port 8000, healthcheck, `results/` embarqué) |
| `inventory_intelligence/Dockerfile` | Défini (API M4 sur le port 8001, healthcheck, `results/` embarqué) |
| `frontend/Dockerfile` | Défini (Streamlit sur le port 8501, healthcheck) |
| `docker-compose.yml` | Pile complète validée : `db`, `api`, `m4`, `ui`, `pgadmin` |

`docker compose up -d --build` démarre l'ensemble ; le dataset réel est monté
en lecture seule dans `m4` depuis `./dataset`.
