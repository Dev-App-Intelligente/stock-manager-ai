# Backend – Module M1 Inventory Management

API FastAPI de gestion des produits, catégories, fournisseurs, mouvements et état du stock.

## Installation

```bash
cd backend
python -m venv venv
venv\Scripts\activate            # Windows   (Linux/Mac : source venv/bin/activate)
pip install -r requirements.txt
```

Le fichier `.env` à la racine du projet doit contenir :

```
DATABASE_URL=postgresql://stock_user:VOTRE_MOT_DE_PASSE@localhost:5433/stock_db
```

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

Les tests utilisent la base `stock_db`, mais chaque test est annulé à la fin : les données ne sont pas modifiées.

## Endpoints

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
| GET | /mouvements | Historique (filtres : id_produit, type, date_debut, date_fin) |
| POST | /mouvements | Enregistrer une entrée, sortie, retour ou ajustement |
| GET | /stock/etat | État de chaque produit (rupture, critique, a_commander, surstock, normal) |
| GET | /stock/resume | Indicateurs globaux pour le tableau de bord |
| POST | /api/forecasts/generate | Contrat M3 de génération de prévisions (placeholder 501 en attente du branchement M3/M5) |
| GET | /api/forecasts/metrics | Contrat M3 des métriques de prévision (placeholder 501) |
| GET | /api/forecasts/{product_id} | Contrat M3 de prévision d'un produit (placeholder 501) |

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
├── core/              configuration (.env) et erreurs métier
├── database/          connexion SQLAlchemy
├── models/            modèles des tables
├── schemas/           validation des données (Pydantic)
├── services/          logique métier
└── api/               endpoints FastAPI
```
