# Matrice d'intégration M5

État des contrats réellement observés sur les branches et services au 20/12/2026.
Cette matrice sert de référence pour le raccordement de l'interface Streamlit ; elle ne remplace pas les contrats de chaque module.

## 1. Services et endpoints

| Module | Base locale | Endpoint | Usage M5 | État |
|---|---|---|---|---|
| M1 | `http://localhost:8000` | `GET /health` | Vérification de disponibilité | Vérifié |
| M1 | `http://localhost:8000` | `GET /produits` | Liste et recherche produits (`recherche`) | Vérifié |
| M1 | `http://localhost:8000` | `GET /stock/resume` | Indicateurs du tableau de bord | Vérifié |
| M1 | `http://localhost:8000` | `GET /stock/etat` | État du stock (`categorie`, `fournisseur`) | Vérifié |
| M1 | `http://localhost:8000` | `GET /mouvements` | Derniers mouvements (`limit`) | Vérifié |
| M3 | `http://localhost:8000` | `POST /api/forecasts/generate` | Génération des prévisions | Non implémenté (501/404) |
| M3 | `http://localhost:8000` | `GET /api/forecasts/{product_id}` | Prévision d'un produit (`horizon`) | Non implémenté (501/404) |
| M3 | `http://localhost:8000` | `GET /api/forecasts/metrics` | Métriques de prévision (`product_id`) | Non implémenté (501/404) |
| M4 | `http://localhost:8001` | `GET /api/v1/stock-intelligence/kpis` | KPI Stock Intelligence | Vérifié (démo) |
| M4 | `http://localhost:8001` | `GET /api/v1/alerts` | Alertes (`level`, `status`) | Vérifié (démo) |
| M4 | `http://localhost:8001` | `PATCH /api/v1/alerts/{id}/status` | Mise à jour d'une alerte | Vérifié (démo) |
| M4 | `http://localhost:8001` | `GET /api/v1/recommendations` | Recommandations (`status`) | Vérifié (démo) |
| M4 | `http://localhost:8001` | `GET /api/v1/recommendations/export.csv` | Export CSV | Vérifié (démo) |
| M4 | `http://localhost:8001` | `POST /api/v1/recommendations/{id}/validate` | Validation | Vérifié (démo) |
| M4 | `http://localhost:8001` | `POST /api/v1/recommendations/{id}/reject` | Rejet (`motif`) | Vérifié (démo) |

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

Les API de démonstration M1 et M4 peuvent encore renvoyer leurs propres références tant qu'elles ne sont pas raccordées aux données M2/PostgreSQL : l'interface affiche alors ces valeurs telles quelles, sans les réécrire.

## 4. Limites connues

- Les routes M3 ne sont pas encore disponibles : la page Prévisions affiche un message explicite au lieu de résultats.
- M4 fonctionne sur des CSV de démonstration ; le repository PostgreSQL/SQLAlchemy doit être fourni par M1.
- Les pages Alertes et Recommandations signalent clairement le mode démonstration.
- Aucune donnée n'est inventée côté interface : chaque écran n'affiche que la réponse réelle des API.

## 5. Tests

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest
```

Les tests du client API et des pages Streamlit simulent les réponses HTTP : ils ne nécessitent ni PostgreSQL ni les services M1/M3/M4 démarrés.

## 6. Conteneurisation

| Élément | État |
|---|---|
| `frontend/Dockerfile` | Défini (Streamlit sur le port 8501, healthcheck) |
| `docker-compose.yml` | Service `ui` validé avec `docker compose config` |
| Services `db` et `api` | À ajouter après fusion des branches M1/M3/M4 dans `main` |
