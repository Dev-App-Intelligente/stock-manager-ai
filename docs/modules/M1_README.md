
# Stock Manager AI

Application intelligente de gestion des stocks combinant
PostgreSQL, FastAPI, prévision de la demande et MLOps.

## Contribution — Oulmidi Rania

- Développement du module M1 Inventory Management.
- Modélisation et intégration PostgreSQL.
- Développement des API métier FastAPI.
- Gestion des produits, fournisseurs et mouvements.
- Automatisation du calcul des stocks.
- Import optimisé des données historiques M2.
- Tests unitaires et tests d'intégration.
- Mise en place du pipeline MLOps avec DVC.

## Technologies

Python 3.12.6, PostgreSQL 16, FastAPI, SQLAlchemy,
Docker, Git, GitHub, DVC 3.67.1 et Scikit-learn.

## Installation

```cmd
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements-lock.txt
if not exist .env copy .env.example .env
```

Le fichier requirements-lock.txt correspond à
l'environnement Windows testé.

## Lancement de PostgreSQL

```cmd
docker compose up -d db
docker compose ps
```

PostgreSQL est accessible sur le port 5433.

## Lancement de l'API

```cmd
cd backend
python -m uvicorn app.main:app --reload
```

Documentation Swagger :

http://localhost:8000/docs

## Pipeline DVC

Les cinq stages du pipeline sont :

1. validation_stock
2. validation_ml
3. preparation_training
4. entrainement_modeles
5. evaluation_modeles

```cmd
dvc repro
dvc dag
dvc status
dvc metrics show
```

Les datasets et les modèles sont versionnés avec DVC.
Les fichiers volumineux ne sont pas publiés dans GitHub.

## Tests

Depuis la racine, avec PostgreSQL démarré :

```cmd
python -m pytest -q
python scripts/test_import_anas.py
```

## Résultats obtenus

| Indicateur | Résultat |
|---|---:|
| Produits importés | 4877 |
| Mouvements importés | 1101311 |
| Observations ML validées | 1189624 |
| Écarts de stock | 0 |
| Stocks négatifs | 0 |
| Tests réussis lors de la validation | 54 |
| Stages DVC | 5 |
| Produits entraînés pour la démonstration DVC | 5 |

## Documentation

- [Documentation API FastAPI](backend/README.md)
- [Intégration PostgreSQL](docs/IMPORT_M2.md)
- [Documentation MLOps DVC](docs/MLOPS_DVC.md)
- [Scripts PostgreSQL](database/init/)

## Limites actuelles

Le pipeline DVC a été validé sur cinq produits réels.
L'entraînement du catalogue complet reste à réaliser.

Le remote DVC est local. La récupération depuis un autre
ordinateur nécessite un accès aux objets DVC.

MLflow est activé dans le pipeline serveur (runs, artefacts, Model Registry et alias `champion`) ; voir `docs/MLOPS_DVC.md`.

## Collaboration

Les datasets M2 sont fournis par Anas.
Les modèles M3 sont développés par Alae.
L'intégration PostgreSQL et l'orchestration DVC
constituent les contributions de Rania.