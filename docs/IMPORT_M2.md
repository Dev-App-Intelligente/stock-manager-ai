# Intégration des données M2 dans PostgreSQL

## 1. Présentation

Projet : Stock Manager AI
Responsable : Oulmidi Rania
Module : M1 - Inventory Management

L'objectif est d'intégrer les données historiques fournies
par Anas dans la base PostgreSQL du module M1, tout en
respectant les règles métier et les contraintes d'intégrité.

## 2. Organisation des données

Les archives sont placées dans le répertoire data/ :

- data/M2_donnees_stock.zip
- data/M2_features.zip
- data/M2_donnees_entrainement.zip

Les fichiers sont versionnés avec DVC et ne sont pas
directement stockés dans GitHub.

## 3. Validation des données

Le script scripts/import_anas.py permet de vérifier les
données avant toute modification de PostgreSQL.

```cmd
python scripts/import_anas.py --check-only
```

Les contrôles comprennent :

- Vérification SHA-256 de l'archive.
- Intégrité des références produits et fournisseurs.
- Validation des quantités.
- Contrôle des mouvements.
- Détection des stocks négatifs.
- Vérification de la cohérence des stocks finaux.

Le rapport de validation du pipeline DVC est disponible dans :

    reports/validation_stock.json

## 4. Configuration PostgreSQL

Environnement :

- PostgreSQL 16
- Docker Compose
- Python 3.12.6
- FastAPI
- SQLAlchemy
- Psycopg2

Le port PostgreSQL exposé sur la machine hôte est 5433.
Le port interne du conteneur reste 5432.

Créer le fichier .env uniquement s'il n'existe pas :

```cmd
if not exist .env copy .env.example .env
```

Installer les dépendances du backend :

```cmd
python -m pip install -r backend/requirements.txt
```

Démarrer PostgreSQL :

```cmd
docker compose up -d db
docker compose ps
```

Le service doit être healthy avant l'import.

Le fichier .env contient la configuration de connexion
et ne doit jamais être publié sur GitHub.

## 5. Import standard

```cmd
python scripts/import_anas.py --apply
```

Le mode standard importe les mouvements par lots
et conserve le trigger de mise à jour du stock actif.

## 6. Import optimisé

```cmd
python scripts/import_anas.py --apply --fast
```

Le mode rapide utilise :

- Une transaction PostgreSQL unique.
- Le chargement des données dans des tables temporaires.
- L'insertion en masse des mouvements.
- La suspension transactionnelle du trigger de stock.
- La vérification des stocks intermédiaires.
- Le recalcul des stocks par agrégation SQL.
- La réactivation et la vérification du trigger avant COMMIT.
- Un rollback en cas d'erreur.
- Le contrôle des doublons et des références.

Les contraintes d'intégrité et les autres règles métier
restent actives pendant l'import.

Temps d'import réel observé : 2 minutes et 42 secondes.

Un deuxième import des mêmes références est volontairement
refusé afin d'éviter les doublons.

## 7. Résultats de l'import

| Indicateur | Résultat |
|---|---:|
| Catégories importées | 10 |
| Fournisseurs importés | 12 |
| Produits importés | 4877 |
| Mouvements importés | 1101311 |
| Entrées | 80206 |
| Sorties | 1003212 |
| Retours | 17893 |
| Stock total importé | 1005059 |
| Stocks négatifs | 0 |
| Écarts de stock | 0 |
| Références étrangères orphelines | 0 |

Les données préexistantes sont conservées (utiliser `--reset-data` pour un import complet).

Après import, la base testée contient :

- 13 catégories.
- 15 fournisseurs.
- 4882 produits.
- 1101322 mouvements.
- Un stock total de 1006110 unités.

## 8. Mapping des identifiants

Le fichier suivant est généré après l'import :

    data/mapping_produits.csv

Il associe les références produits du dataset M2
aux identifiants internes de PostgreSQL.

Ce mapping dépend de l'instance de la base de données.
Il est exclu de Git pour éviter de publier des identifiants
locaux non reproductibles.

Les références métier originales sont conservées pour
assurer les échanges entre les modules M1 et M3.

## 9. Vérifications PostgreSQL

```cmd
docker compose exec -T db psql -U stock_user -d stock_db -c "SELECT COUNT(*) FROM produits;"
```

```cmd
docker compose exec -T db psql -U stock_user -d stock_db -c "SELECT COUNT(*) FROM mouvements;"
```

```cmd
docker compose exec -T db psql -U stock_user -d stock_db -c "SELECT SUM(stock_actuel) FROM produits;"
```

Dans la base de référence testée, les valeurs attendues
sont 4882 produits, 1101322 mouvements et un stock total
de 1006110 unités.

Ces valeurs peuvent évoluer avec les opérations métier.

## 10. Tests et validation

```cmd
python scripts/test_import_anas.py
python -m pytest -q
```

Résultats de la validation réalisée :

| Suite | Tests réussis |
|---|---:|
| Tests métier initiaux | 30 |
| Nouveaux tests d'intégration | 20 |
| Tests unitaires d'import | 4 |
| Total | 54 |

Les tests vérifient notamment les triggers, les contraintes,
la cohérence des stocks, les indicateurs, la pagination,
l'archivage et l'isolation transactionnelle.

Une panne simulée a également permis de vérifier le
rollback de l'import et la réactivation du trigger.

## 11. Intégration DVC

La validation et la préparation des données sont intégrées
dans le pipeline DVC.

```cmd
dvc repro
dvc status
```

Le pipeline DVC valide les archives sans modifier
la base PostgreSQL.

L'import PostgreSQL reste une opération explicite,
afin d'éviter de charger plusieurs fois les données.

La documentation complète du pipeline est disponible
dans MLOPS_DVC.md.

## 12. Précautions

Pour arrêter PostgreSQL sans effacer les données :

```cmd
docker compose stop
```

Ne pas utiliser docker compose down -v sur la base
contenant les données importées.

Cette commande supprimerait le volume PostgreSQL.

## 13. Conclusion

L'intégration des données M2 dans PostgreSQL a permis
d'alimenter le module Inventory Management avec plus
d'un million de mouvements de stock.

L'import optimisé, les contrôles de qualité et les
tests automatisés garantissent la cohérence des données
dans le périmètre testé.