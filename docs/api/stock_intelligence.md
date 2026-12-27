# API - Stock Intelligence (M4)

Base URL en développement : `http://127.0.0.1:8001` (service autonome) ou
`http://m4:8001` dans Docker. Documentation interactive : `/docs` (Swagger)
et `/redoc`.

Toutes les dates sont au format ISO `AAAA-MM-JJ` ; les montants sont exprimés
dans la devise configurée (`MAD` par défaut). Les données proviennent de
PostgreSQL (produits, mouvements, demande M2, prévisions M3 importées) et les
alertes, recommandations, paramètres et décisions y sont persistés.

**Authentification** : `GET /health` est public ; toutes les autres routes
exigent l'en-tête `Authorization: Bearer <jeton>` émis par
`POST /auth/login` (API M1, même `SECRET_KEY`). Permissions d'écriture :
`manage_alerts` (PATCH statut d'alerte), `manage_recommendations`
(validate/reject), `manage_settings` (PUT settings, POST run). Les lectures
exigent seulement un jeton valide (tout rôle). Si `STOCK_REQUIRE_AUTH=false`
(dev/tests uniquement), les contrôles sont désactivés.

| Statut | Cas |
|---|---|
| `401` | jeton absent, invalide ou expiré |
| `403` | rôle sans la permission requise |
| `404` | produit, alerte ou recommandation inconnue |
| `409` | transition interdite (rejeter une proposition validée, résoudre manuellement une alerte…) |
| `422` | corps de requête invalide (Pydantic) |
| `503` | PostgreSQL/moteur indisponible à l'initialisation |

---

## 1. Analyses et indicateurs

### `GET /api/v1/stock-intelligence/kpis`

Indicateurs du tableau de bord (F22).

```json
{
  "as_of": "2026-12-14",
  "products_analyzed": 8,
  "stock_value": 92365.0,
  "stockout_rate": 0.125,
  "average_coverage_days": 69.3,
  "rotation_rate": 32.79,
  "active_alerts": 7,
  "alerts_by_level": {"INFORMATION": 1, "AVERTISSEMENT": 3, "CRITIQUE": 3},
  "alerts_by_type": {"RUPTURE": 1, "RISQUE_RUPTURE": 2, "SOUS_SEUIL": 2, "SURSTOCK": 2},
  "products_rupture": 1,
  "products_risk": 2,
  "products_overstock": 2,
  "pending_recommendations": 5,
  "pending_order_value": 127260.0,
  "top_priorities": [
    {"product_id": "P-002", "reference": "PER-18V", "status": "RUPTURE", "priority_score": 90.0}
  ]
}
```

### `GET /api/v1/stock-intelligence/analysis`

Paramètres optionnels : `status` (`OK`, `SOUS_SEUIL`, `RISQUE_RUPTURE`,
`RUPTURE`, `SURSTOCK`), `category`, `supplier_id`.
Tri par priorité décroissante.

### `GET /api/v1/stock-intelligence/analysis/{product_id}`

Analyse complète : demande estimée, stock de sécurité, point de commande,
projection jour par jour, statut, priorité, notes et explication.

```json
{
  "product_id": "P-003",
  "reference": "PEI-5L",
  "status": "RISQUE_RUPTURE",
  "level": "CRITIQUE",
  "current_stock": 45,
  "on_order_qty": 20,
  "safety_stock": 15.96,
  "reorder_point": 85.34,
  "coverage_days": 4.5,
  "stockout_date": "2026-12-21",
  "days_until_stockout": 7,
  "projected_stock_at_lead_time": -4.0,
  "deficit_quantity": 230,
  "priority_score": 51.5,
  "demand": {
    "mean_daily": 9.91,
    "std_daily": 3.67,
    "source": "HISTORY",
    "window_start": "2026-09-16",
    "window_end": "2026-12-14"
  },
  "explanation": {
    "service_level": 0.95,
    "z_score": 1.645,
    "formulas": {
      "safety_stock": "z * sqrt(LT * sigma_d^2 + mean_daily^2 * sigma_LT^2)",
      "reorder_point": "mean_daily * LT + safety_stock"
    }
  },
  "projection": [
    {"date": "2026-12-15", "demand": 10.2, "projected_stock": 54.8}
  ],
  "notes": ["20 unite(s) en cours de commande pris(es) en compte dans la projection."]
}
```

### `POST /api/v1/stock-intelligence/run`

Recalcule analyses, alertes, recommandations et KPI. Corps optionnel :

```json
{"as_of": "2026-12-14"}
```

Réponse : `RunResult` (`as_of`, `analyses`, `alerts`, `recommendations`, `kpis`).

---

## 2. Alertes

### `GET /api/v1/alerts`

Filtres : `level` (`INFORMATION|AVERTISSEMENT|CRITIQUE`), `status`
(`NOUVELLE|VUE|TRAITEE|IGNOREE|RESOLUE`), `type`
(`RUPTURE|RISQUE_RUPTURE|SOUS_SEUIL|SURSTOCK`), `product_id`, `supplier_id`,
`include_resolved` (défaut `false`).

```json
[
  {
    "id": "0e4d76fc-eeef-5053-9c0e-5751da9b5e72",
    "product_id": "P-002",
    "product_reference": "PER-18V",
    "product_name": "Perceuse sans fil 18V",
    "type": "RUPTURE",
    "level": "CRITIQUE",
    "message": "Rupture de stock sur PER-18V - Perceuse sans fil 18V : ...",
    "justification": "Demande moyenne 6,07 unite(s)/jour, ecart-type 1,54. Stock de securite = ...",
    "priority_score": 90.0,
    "status": "NOUVELLE",
    "metrics": {
      "current_stock": 0,
      "reorder_point": 68.69,
      "stockout_date": "2026-12-15",
      "deficit_quantity": 174,
      "deficit_value": 78300.0
    },
    "created_at": "2026-12-14T09:00:00+00:00",
    "history": [{"at": "2026-12-14T09:00:00+00:00", "event": "CREATION"}]
  }
]
```

### `GET /api/v1/alerts/{alert_id}`

Détail d'une alerte (404 si inconnue).

### `PATCH /api/v1/alerts/{alert_id}/status`

```json
{"status": "VUE", "comment": "Prise en charge par le gestionnaire"}
```

Statuts acceptés : `NOUVELLE`, `VUE`, `TRAITEE`, `IGNOREE`.
`RESOLUE` est refusé (`409`) : il est positionné automatiquement par le moteur
quand la situation revient à la normale.

---

## 3. Recommandations

### `GET /api/v1/recommendations`

Filtres : `status` (`PROPOSEE|VALIDEE|MODIFIEE|REJETEE|EXPIREE`), `supplier_id`.

```json
[
  {
    "id": "1f1b0a5e-4c1a-5f53-9a1e-1d0f5b0c9a11",
    "product_id": "P-003",
    "product_reference": "PEI-5L",
    "product_name": "Peinture blanche 5 L",
    "supplier_id": "S1",
    "supplier_name": "Cimenterie Atlas",
    "status": "PROPOSEE",
    "urgency": "IMMEDIATE",
    "recommended_quantity": 162,
    "order_date": "2026-12-14",
    "expected_stockout_date": "2026-12-21",
    "coverage_after_delivery_days": 18.6,
    "estimated_cost": 13770.0,
    "eoq": 159.8,
    "justification": "Demande prevue sur 14 jours (delai 7 + revue 7) = 140 unite(s). ...",
    "explanation": {
      "protection_window_days": 14,
      "protection_demand": 140.0,
      "net_requirement": 90.55,
      "eoq": 159.8,
      "pack_size": 6,
      "max_stock_cap_applied": false
    }
  }
]
```

### `GET /api/v1/recommendations/grouped-by-supplier`

Propositions actives regroupées par fournisseur (F19), avec coût total et date
de commande la plus proche.

### `GET /api/v1/recommendations/export.csv`

Export CSV (F21) : séparateur `;`, BOM UTF-8 (compatible Excel français),
en-tête `Content-Disposition` pour le téléchargement.

Colonnes : `reference;designation;fournisseur;quantite_recommandee;date_commande;urgence;prix_unitaire;cout_estime;statut;justification`.

Paramètres : `supplier_id`, `include_decided` (défaut `true`).

### `GET /api/v1/recommendations/{recommendation_id}`

Détail d'une proposition.

### `POST /api/v1/recommendations/{recommendation_id}/validate`

Validation simple :

```json
{"comment": "Commande validee"}
```

Validation avec modification de la quantité et/ou de la date (statut
`MODIFIEE`) :

```json
{"quantity": 150, "order_date": "2026-12-15", "comment": "Quantite negociee"}
```

Effets : renseigne `validated_quantity`, `validated_order_date`, `comment` et
ajoute un événement `VALIDATION` dans `history`. Une proposition `REJETEE` ou
`EXPIREE` ne peut plus être validée (`409`).

### `POST /api/v1/recommendations/{recommendation_id}/reject`

```json
{"motif": "Stock fournisseur indisponible jusqu'en janvier"}
```

Statut `REJETEE`. Une proposition déjà validée ne peut pas être rejetée (`409`).

---

## 4. Cycle de vie et correspondance base de données

### Alertes (`table alertes`)

```
NOUVELLE ──> VUE ──> TRAITEE
    │          └───> IGNOREE
    └── (la situation disparait) ──> RESOLUE (automatique)
```

| Champ API | Colonne SQL |
|---|---|
| `id`, `product_id`, `type`, `level`, `message`, `status` | `id`, `id_produit`, `type`, `niveau`, `message`, `statut` |
| `created_at` / `updated_at` | `date` / date de mise à jour |
| `justification`, `metrics` | colonnes JSON ou texte (traçabilité) |
| `priority_score` | priorité de tri |

### Recommandations (`table recommandations`)

```
PROPOSEE ──> VALIDEE ──> (commande passee)
    ├─────> MODIFIEE
    ├─────> REJETEE
    └── (besoin disparu) ──> EXPIREE
```

| Champ API | Colonne SQL |
|---|---|
| `id`, `product_id`, `recommended_quantity`, `order_date`, `status` | `id`, `id_produit`, `quantite`, `date_commande`, `statut` |
| `validated_quantity`, `validated_order_date` | quantités/dates réellement décidées |
| `estimated_cost` | coût estimé de la ligne |
| `justification`, `explanation` | justification auditable |

### Persistance PostgreSQL (implémentation réelle)

Le moteur de production utilise `PostgresRepository` et
`PostgresStateStore` (`inventory_intelligence/storage.py`) :

| Table | Contenu | Comportement |
|---|---|---|
| `alertes` | alertes, métriques, justification, statut, historique JSON | UPSERT par `id_externe` (identifiants `uuid5` stables) ; les alertes qui disparaissent passent `RESOLUE` |
| `recommandations` | propositions, quantités, décisions, validateur, historique JSON | UPSERT ; les décisions `VALIDEE`/`MODIFIEE`/`REJETEE` ne sont jamais écrasées par `run()` |
| `parametres_m4` | seuils globaux (`Thresholds`) | mis à jour par `PUT /settings` |
| `journal_actions` | actions utilisateur M4 | alimenté par les décisions, recalculs et changements de seuils |
| `produits` | `stock_securite`, `point_commande`, `stock_max` | écrits par M4 uniquement si `seuils_manuels = FALSE` |

Le moteur recharge cet état au démarrage du service : statuts d'alertes,
décisions et paramètres survivent aux recalculs et aux redémarrages. Aucun
état en mémoire n'est requis comme source de vérité.

---

## 5. Exemple d'intégration Streamlit (M5)

```python
import requests

M1 = "http://127.0.0.1:8000"
M4 = "http://127.0.0.1:8001"
token = requests.post(f"{M1}/auth/login", json={"email": "...", "password": "..."}).json()[
    "access_token"
]
headers = {"Authorization": f"Bearer {token}"}

kpis = requests.get(f"{M4}/api/v1/stock-intelligence/kpis", headers=headers).json()
alerts = requests.get(
    f"{M4}/api/v1/alerts", params={"level": "CRITIQUE"}, headers=headers
).json()
recs = requests.get(f"{M4}/api/v1/recommendations", headers=headers).json()

st.metric("Alertes actives", kpis["active_alerts"])
st.dataframe(alerts)
if st.button("Valider la commande"):
    requests.post(
        f"{M4}/api/v1/recommendations/{recs[0]['id']}/validate",
        json={},
        headers=headers,
    )
```

---

## 6. Dataset reel M2 (`dataset/`)

Le module se branche sur le dataset fourni par M2 sans modifier l'API ni le
moteur : `inventory_intelligence.dataset_loader.load_m2_dataset(dataset_dir, ...)`
convertit `produits.csv`, `mouvements.csv`, `fournisseurs.csv` et
`training_data.csv` vers les contrats M4 (`Product`, `Movement`, `ForecastPoint`).
Le dossier `dataset/` n'est pas versionne (volumineux).

| Source M2 | Regle de chargement |
|---|---|
| `M2_donnees_stock/produits.csv` | `reference` -> `id`/`reference`, `designation`, `categorie`, `prix_unitaire`, `delai_livraison`, `stock_actuel`, `id_fournisseur` |
| `M2_donnees_stock/fournisseurs.csv` | `nom` -> `supplier_name` |
| `M2_donnees_stock/mouvements.csv` | `entree/sortie/retour` -> `ENTREE/SORTIE/RETOUR`, date `AAAA-MM-JJ HH:MM:SS` -> jour |
| `M2_donnees_entrainement/training_data.csv` | demande journaliere nettoyee -> `SORTIE` (lignes > 0, zero-fill moteur) |
| CSV previsions M3 (optionnel) | `product_id,date,quantity,lower,upper,model` |

Modes de demande : `auto` (defaut, hybride : nettoyee M2 prioritaire, repli
sorties brutes pour les produits hors training), `training` (nettoyee seule),
`raw` (sorties brutes seules). Les statistiques de demande utilisent une
fenetre glissante de 90 jours se terminant a `as_of` ; un stock nul sans aucun
signe de demande est classe `OK` (dormant) et non `RUPTURE`.

```bash
python -m inventory_intelligence.cli --dataset-m2 dataset --limit 20
python -m inventory_intelligence.cli --dataset-m2 dataset \
    --demand-source training --only-with-history
python -m inventory_intelligence.cli --dataset-m2 dataset --forecasts previsions_m3.csv
```

Sur le dataset M2 au 09/12/2011 (sans previsions M3, mode hybride) :
4 877 produits analyses, 4 207 alertes (478 critiques, 464 avertissements,
3 265 informations), 1 271 recommandations (2,18 M MAD), valeur du stock
2,01 M MAD.
