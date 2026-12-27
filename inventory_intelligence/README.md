# Module M4 - Stock Intelligence & Decision Support

Responsable : **EL OUAHABI Naoufal** - branche `naoufal`.

Ce module transforme les **previsions de demande** (M3) et les **stocks reels**
(M1) en **alertes** et **recommandations de reapprovisionnement** exploitables
par le tableau de bord (M5). En production, il lit et ecrit dans PostgreSQL
(`DATABASE_URL`) : produits, mouvements, demande nettoyee M2, previsions M3
importees, alertes, recommandations, parametres et journal. Aucun jeu de
demonstration n'est utilise a l'execution. Il couvre les besoins **F12 a F21**
du cahier des charges et les taches **M4.1 a M4.10**.

## 1. Perimetre et tracabilite des taches

| Tache | Description | Implementation |
|---|---|---|
| M4.1 | Analyse du stock et de la demande | `stock_analysis.analyze_product`, `compute_demand_stats` |
| M4.2 | Calcul du stock de securite | `stock_analysis.compute_safety_stock` |
| M4.3 | Calcul du point de commande | `stock_analysis.compute_reorder_point` |
| M4.4 | Detection des ruptures et risques | `stock_analysis.project_stock` + statuts |
| M4.5 | Detection des surstocks | statuts `SURSTOCK` (couverture, rotation, stock max) |
| M4.6 | Moteur d'alertes et classification | `alert_engine.build_alert` (3 niveaux) |
| M4.7 | Moteur de reapprovisionnement | `replenishment.build_recommendation` (EOQ, date) |
| M4.8 | Priorisation | `stock_analysis._priority_score` (score 0-100) |
| M4.9 | Explicabilite | champ `justification` + `metrics` / `explanation` |
| M4.10 | Tests metier | `tests/unit` + `tests/integration` + `tests/unit/test_pages.py` |

## 2. Arborescence

```
inventory_intelligence/
├── config.py              # seuils parametrables (niveau de service, couverture max...)
├── schemas.py             # modeles Pydantic (contrats de donnees)
├── repository.py          # protocole d'acces aux donnees + InMemoryRepository (tests)
├── storage.py             # PostgresRepository + PostgresStateStore (production)
├── dataset_loader.py      # adaptateur CSV dataset M2 (diagnostic / import)
├── stock_analysis.py      # M4.1 - M4.5 (calculs purs, sans base de donnees)
├── alert_engine.py        # M4.6, M4.8, M4.9
├── replenishment.py       # M4.7, F19, F21 (regroupement, export CSV)
├── engine.py              # orchestrateur + persistance + cycle de vie alertes/recommandations + KPI
├── formatting.py          # formatage francais (nombres, dates, montants)
├── errors.py              # exceptions metier -> codes HTTP
├── cli.py                 # dashboard console branche sur PostgreSQL
├── api/
│   ├── app.py             # application FastAPI, initialisation paresseuse PostgreSQL
│   ├── auth.py            # verification du jeton M1 + permissions par role
│   ├── deps.py            # injection du moteur (app.state.engine)
│   ├── requests.py        # corps des requetes
│   ├── routes_analysis.py # /stock-intelligence/...
│   ├── routes_alerts.py   # /alerts/...
│   └── routes_recommendations.py # /recommendations/...
├── sample_data/           # generateur de donnees de test (non utilise par l'API/CLI)
└── requirements.txt       # fastapi, uvicorn, pydantic, psycopg2-binary, python-dotenv
docs/api/stock_intelligence.md   # reference API detaillee
tests/unit/                      # calculs et regles metier
tests/integration/               # moteur complet + API FastAPI
```

## 3. Installation

Depuis la racine du depot :

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r inventory_intelligence/requirements.txt
```

Le module utilise `pydantic`, `FastAPI`/`uvicorn` pour l'API et
`psycopg2-binary`/`python-dotenv` pour PostgreSQL. Il partage le schema SQL
et les donnees importees avec M1/M2/M3 (aucun CSV n'est charge au demarrage de
l'API).

## 4. Demarrage

Prerequis : PostgreSQL demarre (schema `database/init/01_schema.sql`) et
`DATABASE_URL` defini dans l'environnement ou `.env`. Injecter une fois les
donnees reelles M2/M3 :

```bash
python scripts/import_dataset.py \
    --dataset-dir dataset --results-dir results --apply --if-empty
```

Ensuite, l'API et le CLI lisent et ecrivent dans cette base :

```bash
# Dashboard console (analyses, alertes, recommandations, KPI)
python -m inventory_intelligence.cli

# Analyse detaillee d'un produit (JSON complet)
python -m inventory_intelligence.cli --product 10002 --json

# Export CSV des propositions
python -m inventory_intelligence.cli --export-csv /tmp/commandes.csv

# API REST + documentation interactive (http://127.0.0.1:8001/docs)
uvicorn inventory_intelligence.api.app:app --reload --port 8001

# Tests
pytest tests -q
```

L'API M4 exige un jeton Bearer (obtenu via `POST /auth/login` sur l'API M1)
sauf pour `GET /health`. Les ecritures verifient les permissions du role
(`manage_alerts`, `manage_recommendations`, `manage_settings`).

### 4.1 Source de donnees PostgreSQL (dataset M2 + resultats M3 importes)

Le dossier `dataset/` (fourni par M2) est ignore par git (volumineux, un CSV
depasse 100 Mo). `scripts/import_dataset.py` valide puis importe dans
PostgreSQL :

* `M2_donnees_stock/produits.csv`, `categories.csv`, `fournisseurs.csv`,
  `mouvements.csv` -> tables M1 (`produits`, `categories`, `fournisseurs`,
  `mouvements`) ;
* `M2_donnees_entrainement/training_data.csv` -> `produits_demande_nettoyee`
  et `demandes_journalieres` (demande netoyee M2, lignes positives) ;
* `results/previsions_m4.csv` -> `previsions` ;
* `results/metrics.csv` -> `evaluations_modeles`.

`PostgresRepository` expose ces tables via le meme contrat que le depot en
memoire (utilise par les tests). Le mode `M4_DEMAND_SOURCE` pilote la source
de demande : `auto` (hybride : demande nettoyee M2 si le produit est couvert,
sinon sorties brutes des mouvements), `training` ou `raw`. Pour un diagnostic
hors base sur des fichiers CSV, le CLI conserve `--dataset-m2` et
`dataset_loader.py`.

**Mapping des donnees M2** (detaille dans `dataset_loader.py`) :

| Fichier M2 | Utilisation M4 |
|---|---|
| `M2_donnees_stock/produits.csv` | `Product` (`reference` -> `id`, `designation`, `categorie`, `prix_unitaire`, `delai_livraison`, `stock_actuel`, `id_fournisseur`) |
| `M2_donnees_stock/fournisseurs.csv` | `supplier_name` (jointure sur `id_fournisseur`) |
| `M2_donnees_stock/mouvements.csv` | types `entree/sortie/retour` -> `ENTREE/SORTIE/RETOUR`, dates `AAAA-MM-JJ HH:MM:SS` -> jour |
| `M2_donnees_entrainement/training_data.csv` | demande journaliere **nettoyee** (`product_id, date, demand`) -> mouvements `SORTIE` (jours > 0 uniquement, zero-fill par le moteur) |

**Strategie de demande (`--demand-source`)** :

* `auto` (defaut) : pour les 1 855 produits presents dans `training_data.csv`,
  la serie nettoyee M2 fait foi (jours aberrants ecretes, jours a 0 inclus) ;
  pour les 3 022 produits absents (demande intermittente / historique court),
  repli sur les sorties brutes de `mouvements.csv`. C'est le mode **hybride**.
* `training` : uniquement la demande nettoyee M2. Avec `--only-with-history`,
  le perimetre se limite aux 1 855 produits (ceux que M3 previsionne).
* `raw` : uniquement les sorties brutes (pour comparer / diagnostiquer).

**Garde-fous sur la demande** (valables dataset reel et demo) :

* fenetre glissante de 90 jours se terminant a `as_of`, jours sans vente a 0 ;
* un produit dont les dernieres ventes sortent de la fenetre n'est plus
  considere comme actif (statut `SURSTOCK` dormant) ;
* si l'existence observee est plus courte que `min_history_days` (21 jours,
  ex. produit 23843 : reception + vente + retour de 80 995 unites le meme
  jour), la fenetre standard de 90 jours est conservee pour ne pas extrapoler
  un pic journalier isole ;
* un stock nul sans aucun signe de demande (ni historique ni prevision) est
  classe `OK` (produit dormant / catalogue), pas `RUPTURE`.

**Chiffres observes** sur le dataset M2 importe au 09/12/2011 (mode hybride,
4 877 produits, 55 650 previsions M3 pour 1 855 produits) : 4 210 alertes
actives, 1 278 recommandations en attente pour environ 2,25 M MAD, valeur du
stock 2,01 M MAD, 177 produits en rupture, 349 en risque de rupture et 2 932
en surstock. Les sorties brutes seules (avant nettoyage M2) produisent des
recommandations absurdes (ex. produit 23843 : 957 560 unites), d'ou le mode
hybride par defaut.

## 5. Contrats de donnees

### 5.1 Fichiers / tables en entree

`products.csv` (table `produits`) :

| Colonne code | Colonne base | Role |
|---|---|---|
| `id`, `reference`, `designation` | `id`, `reference`, `designation` | identification |
| `category` | `categorie` | filtres / KPI |
| `supplier_id`, `supplier_name` | `id_fournisseur`, `fournisseurs.nom` | regroupement commandes |
| `unit_price` | `prix_unitaire` | valorisation, EOQ |
| `lead_time_days`, `lead_time_std_days` | `delai_livraison` (+ ecart-type optionnel) | delai, stock de securite |
| `current_stock` | `stock_actuel` | stock disponible |
| `on_order_qty` | - (a ajouter / calcule) | commandes en cours |
| `max_stock` | `stock_max` | plafond de commande |
| `ordering_cost`, `holding_rate` | - (parametres) | EOQ |
| `service_level` | - (parametre) | niveau de service par produit |
| `min_order_qty`, `pack_size` | - (parametres fournisseur) | arrondis de commande |
| `active` | - | archivage (produits inactifs ignores) |

`movements.csv` (table `mouvements`) : `id`, `product_id`, `type`
(`ENTREE` | `SORTIE` | `RETOUR` | `AJUSTEMENT`), `quantity`, `date`, `comment`.
**Seules les `SORTIE` constituent de la demande.**

`forecasts.csv` (table `previsions`, produite par M3) : `product_id`, `date`,
`quantity`, `lower`, `upper`, `model`. Le chargeur dataset M2 accepte aussi
directement l'export M3 `results/previsions_m4.csv` avec ses colonnes
francaises (`id_produit`, `date_prevue`, `quantite_prevue`, `borne_inf`,
`borne_sup`, `modele`). Le module attend **une prevision journaliere** par
produit. Si `lower`/`upper` sont fournis, ils servent a estimer la dispersion
quand l'historique est insuffisant.

### 5.2 Implementation en production (PostgreSQL)

`repository.py` definit le protocole `DataRepository` (`products()`,
`product(id)`, `movements(product_id)`, `forecasts(product_id)`).
`storage.py` fournit l'implementation reelle :

* `PostgresRepository` : lit `produits`, `fournisseurs`, `categories`,
  `mouvements`, `demandes_journalieres` et `previsions` ; expose
  `data_version()`/`refresh()` pour detecter les changements et recalcule le
  `as_of` par defaut depuis le dernier mouvement (`2011-12-09` sur le dataset
  importe). Les seuils calcules sont ecrits sur les produits non manuels
  (`seuils_manuels = FALSE`).
* `PostgresStateStore` : charge et persiste alertes (`alertes`),
  recommandations (`recommandations`), parametres (`parametres_m4`) et
  journalise dans `journal_actions`. Le moteur ne reecrit que les elements
  modifies et les decisions utilisateur ne sont jamais ecrasees.

L'API construit le moteur via `build_engine()` (`PostgresRepository` +
`PostgresStateStore` + `engine.run()`) a la premiere requete, sans repli sur
des donnees locales. Le CLI utilise la meme configuration par defaut.

## 6. Regles de decision

### 6.1 Stock de securite et point de commande

```
SS  = z(niveau de service) * sqrt(LT * sigma_demande^2 + demande_moyenne^2 * sigma_LT^2)
ROP = demande_moyenne * LT + SS
```

* `z(95 %) = 1,645`, `z(99 %) = 2,326` ;
* `sigma_LT` vaut par defaut 10 % du delai fournisseur (`default_lead_time_std_ratio`) ;
* demande moyenne et ecart-type calcules sur `history_window_days` = 90 jours
  se terminant a `as_of`, **jours sans vente inclus** (indispensable pour la
  demande intermittente) ;
* fenetre tronquee a la premiere trace du produit, sauf si son existence
  observee est inferieure a `min_history_days` (21 jours) : on garde alors la
  fenetre de 90 jours pour ne pas extrapoler un pic isole ;
* aucune vente sur la fenetre => demande moyenne nulle => produit dormant
  (`SURSTOCK` s'il reste du stock, `OK` sinon).

### 6.2 Statuts (M4.4 / M4.5)

| Statut | Regle |
|---|---|
| `RUPTURE` | stock actuel <= 0 **et** demande > 0 (historique ou prevision) |
| `RISQUE_RUPTURE` | rupture projetee avant ou a la fin du delai de livraison (projection des previsions), ou couverture <= delai |
| `SOUS_SEUIL` | stock <= point de commande, ou dans la bande `ROP x 1,4` (information) |
| `SURSTOCK` | couverture > 60 jours, ou stock > `stock_max`, ou rotation < 4/an, ou produit dormant (aucune demande sur la fenetre) |
| `OK` | sinon (y compris stock nul sans aucune demande : produit dormant) |

Projection : `stock(t) = stock_actuel + en_cours_de_commande - cumul(demande prevue)`.

### 6.3 Priorite (M4.8)

Score 0-100 par **bandes de statut disjointes** (l'ordre metier est garanti :
rupture > risque > sous seuil > surstock) :

| Statut | Bande | Composition interne |
|---|---|---|
| `RUPTURE` | 86 - 100 | 65 % impact financier du deficit + 35 % delai fournisseur |
| `RISQUE_RUPTURE` | 66 - 85 | 55 % urgence (jours avant rupture vs delai/horizon) + 30 % impact financier + 15 % delai |
| `SOUS_SEUIL` | 51 - 65 | 50 % besoin immediat (stock <= ROP) + 30 % impact financier + 20 % delai |
| `SURSTOCK` | 0 - 50 | 65 % capital immobilise + 35 % faiblesse de rotation |
| `OK` | 0 | aucune priorite |

Avec `impact = min(1, log1p(deficit_value) / log1p(echelle))` et
`capital = min(1, excedent_value / echelle)` (`echelle` = 10 000 MAD par defaut).

### 6.4 Quantite et date de commande (M4.7)

```
besoin net = demande prevue sur (LT + periode de revue 7 j) + SS - stock - en cours
quantite   = max(besoin net, EOQ), arrondie au lot superieur, plafonnee au stock max
EOQ        = sqrt(2 * demande annuelle * cout de commande / (prix * taux de detention))
```

Date = aujourd'hui si le stock est deja sous le ROP, sinon premier jour ou le
stock projete passe sous le ROP. Le plafond `stock_max` est ignore si le produit
est en rupture ou en risque de rupture (pour ne pas bloquer la commande).

## 7. Alertes et recommandations

* **Niveaux** : `INFORMATION`, `AVERTISSEMENT`, `CRITIQUE` (F15).
* **Statuts d'alerte** : `NOUVELLE` -> `VUE` -> `TRAITEE` / `IGNOREE` ;
  `RESOLUE` est reserve a la resolution automatique quand la situation revient
  a la normale.
* **Statuts de recommandation** : `PROPOSEE` -> `VALIDEE` / `MODIFIEE` /
  `REJETEE` ; `EXPIREE` si le besoin disparait avant decision.
* Une decision utilisateur (validation, modification, rejet) **n'est jamais
  ecrasee** par un recalcul (`engine.run`). Les alertes/recommandations portent
  un `history` horodate (tracabilite, F28).
* Explicabilite (M4.9) : chaque alerte expose `justification` (phrase avec les
  chiffres) et `metrics` ; chaque recommandation expose `justification` et
  `explanation` (entrees, formules, EOQ, arrondis, plafonds).

## 8. API FastAPI

14 routes exposees sous `/api/v1`. Reference detaillee :
[`docs/api/stock_intelligence.md`](../docs/api/stock_intelligence.md).

| Methode | Route | Usage |
|---|---|---|
| GET | `/api/v1/stock-intelligence/kpis` | KPI du tableau de bord (F22) |
| GET | `/api/v1/stock-intelligence/analysis` | analyses filtrables (`status`, `category`, `supplier_id`) |
| GET | `/api/v1/stock-intelligence/analysis/{product_id}` | analyse detaillee |
| POST | `/api/v1/stock-intelligence/run` | recalcul complet (`as_of` optionnel) |
| GET | `/api/v1/alerts` | alertes actives filtrables |
| GET | `/api/v1/alerts/{alert_id}` | detail |
| PATCH | `/api/v1/alerts/{alert_id}/status` | marquer VUE / TRAITEE / IGNOREE |
| GET | `/api/v1/recommendations` | propositions filtrables |
| GET | `/api/v1/recommendations/grouped-by-supplier` | regroupement fournisseur (F19) |
| GET | `/api/v1/recommendations/export.csv` | export CSV (F21) |
| GET | `/api/v1/recommendations/{id}` | detail |
| POST | `/api/v1/recommendations/{id}/validate` | valider / modifier (F20) |
| POST | `/api/v1/recommendations/{id}/reject` | rejeter (F20) |
| GET | `/health` | sante du service |

### Integration dans l'architecture M5

L'API M4 tourne comme service autonome (`http://m4:8001` en Docker) et
partage PostgreSQL et `SECRET_KEY` avec M1. Les jetons M1 sont valides par
`inventory_intelligence/api/auth.py`. Les lectures exigent un jeton ; les
mutations exigent `manage_alerts`, `manage_recommendations` ou
`manage_settings` selon la route. Les erreurs metier sont mappees
automatiquement : `NotFoundError` -> 404, `InvalidTransitionError` -> 409,
`401` sans jeton valide, `403` si le role n'a pas la permission.

## 9. Hypotheses et limites (a connaitre en soutenance)

* Les quantites en cours de commande (`on_order_qty`) sont supposees disponibles
  immediatement dans la projection (pas de date d'arrivee par ligne de commande).
* Le taux de rotation est approche par `demande annuelle / stock actuel`
  (faute d'historique des niveaux de stock ; a ameliorer si M1 expose un
  historique de stock).
* Granularite journaliere : l'agregation hebdomadaire/mensuelle (F6) est faite
  en amont par M2.
* Le module raisonne en unitaire ; la TVA et les couts de transport sont hors
  perimetre (section 1.4 du cahier des charges).
* Les textes (messages, justifications) sont en francais, conformement a
  l'exigence d'ergonomie.
* Dataset M2 : `mouvements.csv` est brut (anomalies ponctuelles) et
  `training_data.csv` est la serie nettoyee pour 1 855 produits ; le mode
  hybride utilise la seconde en priorite et la premiere en repli. Les 8 champs
  produit absents du dataset (voir section 4.1) prennent les valeurs par
  defaut de `Thresholds`.
* Les previsions M3 sont pre-calculees et importees dans `previsions` ; M4 ne
  reentraine pas de modele. Pour les produits sans prevision, la projection
  n'existe pas et la demande moyenne x jours est utilisee en repli
  (`forecast_complete=false` dans l'explication des recommandations).
