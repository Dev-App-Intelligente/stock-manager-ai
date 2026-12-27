# Backend – Module M1 Inventory Management (+ routes M3, auth et journal)

API FastAPI de gestion des produits, catégories, fournisseurs, mouvements et
état du stock, complétée par les routes de prévision M3, l'authentification,
la gestion des utilisateurs et le journal d'activité.

## Installation

```bash
cd backend
python -m venv venv
source venv/bin/activate         # Windows : venv\Scripts\activate
pip install -r requirements.txt
```

Le fichier `.env` à la racine du projet doit contenir :

```
DATABASE_URL=postgresql://stock_user:VOTRE_MOT_DE_PASSE@localhost:5433/stock_db
SECRET_KEY=une_cle_aleatoire_longue
STOCK_REQUIRE_AUTH=true
```

`SECRET_KEY` est obligatoire (aucune valeur par défaut). Après le premier
démarrage de PostgreSQL, injecter les données réelles et créer le premier
administrateur :

```bash
python scripts/import_dataset.py --dataset-dir dataset --results-dir results --apply --if-empty
```

Si `ADMIN_PASSWORD` est vide, un mot de passe aléatoire est généré et affiché
une seule fois par le script.

Le conteneur Docker `stock_db` publie PostgreSQL sur le port **5433** de l'hôte
(`5433:5432` dans `docker-compose.yml`), pour éviter un conflit avec une
installation PostgreSQL locale sur 5432.

## Lancement

```bash
cd backend
uvicorn app.main:app --reload
```

- Documentation interactive (Swagger) : http://localhost:8000/docs
- Test rapide : http://localhost:8000/health

## Tests (M1.8)

Depuis la racine du projet :

```bash
pytest -v
```

Les tests d'intégration utilisent la base `stock_db` et annulent leurs
modifications à la fin : les données ne sont pas altérées.

## Endpoints

### Référentiel et stock (M1)

| Méthode | URL | Rôle |
|---|---|---|
| GET | /produits | Liste (filtres : id_categorie, id_fournisseur, recherche, inclure_archives) |
| GET | /produits/{id} | Détail d'un produit |
| POST | /produits | Créer un produit |
| PUT | /produits/{id} | Modifier (seuls les champs envoyés changent) |
| POST | /produits/{id}/archiver | Archiver |
| POST | /produits/{id}/restaurer | Restaurer |
| GET, POST | /categories | Lister, créer |
| GET, PUT, DELETE | /categories/{id} | Détail, modifier, supprimer |
| GET, POST | /fournisseurs | Lister, créer |
| GET, PUT, DELETE | /fournisseurs/{id} | Détail, modifier, désactiver |
| GET | /mouvements | Historique (filtres : id_produit, type, date_debut, date_fin, limit, offset) |
| GET | /mouvements/{id} | Détail d'un mouvement |
| POST | /mouvements | Enregistrer une entrée, sortie, retour ou ajustement |
| GET | /stock/etat | État de chaque produit (rupture, critique, a_commander, surstock, normal) |
| GET | /stock/resume | Indicateurs globaux pour le tableau de bord |

### Prévisions M3 (implémentées)

| Méthode | URL | Rôle |
|---|---|---|
| POST | /api/forecasts/generate | Génère les prévisions pour un ou plusieurs produits (`product_ids`, `horizon`, `freq`) |
| GET | /api/forecasts/metrics | Métriques M3 par produit (`product_id` optionnel) |
| GET | /api/forecasts/{product_id} | Prévision d'un produit (`horizon` optionnel) |

Les routes lisent `results/metrics.csv` et `results/previsions_m4.csv`
(répertoire surchargeable via `FORECAST_RESULTS_DIR`). Elles renvoient
`503` si les résultats M3 sont absents et `404` si le produit est inconnu.

### Authentification, utilisateurs et journal (F27, F28)

| Méthode | URL | Rôle |
|---|---|---|
| POST | /auth/login | Connexion (`email`, `password`) → jeton Bearer HMAC + utilisateur |
| GET | /auth/me | Profil de l'utilisateur authentifié (`Authorization: Bearer ...`) |
| GET | /utilisateurs | Liste des utilisateurs |
| POST | /utilisateurs | Créer un utilisateur (`nom`, `email`, `password`, `role`, `actif`) |
| PUT | /utilisateurs/{id} | Modifier un utilisateur (mot de passe facultatif) |
| GET | /journal | Journal d'activité (filtres : `action`, `entite`, `id_utilisateur`, `limit`, `offset`) |
| POST | /journal | Ajouter une entrée au journal |

Rôles disponibles : `admin`, `gestionnaire_stock`, `responsable_achats`,
`direction`. Les mots de passe sont hachés en bcrypt ; les jetons sont signés
avec `SECRET_KEY` (durée `TOKEN_TTL_SECONDS`, 12 h par défaut). Aucun compte
ni mot de passe par défaut n'est fourni : le premier administrateur est créé
par `scripts/import_dataset.py` (ou par le service `importer` en Docker).

L'authentification est obligatoire par défaut (`STOCK_REQUIRE_AUTH=true`) :
seuls `GET /health` et `POST /auth/login` restent publics. Les lectures
exigent un jeton valide et les écritures vérifient la permission du rôle :

| Permission | admin | gestionnaire_stock | responsable_achats | direction |
|---|---|---|---|---|
| `manage_products` | oui | oui | non | non |
| `manage_movements` | oui | oui | non | non |
| `manage_referentiels` | oui | oui | oui | non |
| `manage_users` | oui | non | non | non |
| `view_journal` | oui | non | non | oui |
| `manage_alerts`, `manage_recommendations`, `manage_settings` (M4) | oui | oui | oui | non |

Les mouvements et entrées de journal enregistrent toujours l'utilisateur du
jeton, jamais un identifiant fourni dans le corps de la requête.

## Règles de gestion

- Le stock (`stock_actuel`) n'est jamais modifié directement : il est recalculé par le trigger PostgreSQL à chaque mouvement.
- Une sortie supérieure au stock est refusée (HTTP 400).
- Les mouvements ne se modifient pas et ne se suppriment pas : une erreur se corrige par un ajustement (quantité + ou -).
- Un produit n'est jamais supprimé : il est archivé. Un produit archivé ne peut plus recevoir de mouvements.
- Modifier un seuil (stock de sécurité, point de commande, stock max) marque le produit `seuils_manuels = true` : le module M4 ne doit pas les écraser.
- Un fournisseur n'est jamais supprimé : il est désactivé.

## Structure

```
backend/app/
├── main.py            point d'entrée, gestion des erreurs
├── core/              configuration (.env), erreurs métier et sécurité (jetons bcrypt/HMAC)
├── database/          connexion SQLAlchemy
├── models/            modèles des tables
├── schemas/           validation des données (Pydantic)
├── services/          logique métier et lecture des résultats M3
└── api/               endpoints FastAPI
```
