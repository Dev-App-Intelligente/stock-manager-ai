Assistant intelligent de gestion des stocks
Module M1 — Inventory Management
Responsable : Rania OULMIDI

Ce module constitue le socle métier de l'application intelligente de gestion des stocks. Il assure la gestion des produits, des catégories, des fournisseurs et des mouvements de stock, ainsi que le calcul automatique des stocks et la mise à disposition des données via une API REST.
Fonctionnalités
- Gestion des produits : création, consultation, recherche, modification, archivage et restauration.
- Gestion des catégories et des fournisseurs.
- Enregistrement des entrées, sorties, retours et ajustements de stock.
- Consultation de l'historique des mouvements avec filtres par produit, type et période.
- Mise à jour automatique du stock après chaque mouvement.
- Consultation de l'état des stocks et des indicateurs de synthèse.
- Validation des règles métier et tests d'intégration automatisés.
Technologies
Technologie	Utilisation
Python	Développement backend
FastAPI / Uvicorn	API REST et serveur applicatif
PostgreSQL 16	Stockage des données et règles d'intégrité
SQLAlchemy	Accès à la base de données (ORM)
Pydantic	Validation des données
Docker Compose	Lancement de PostgreSQL et pgAdmin
pgAdmin	Administration de la base de données
Pytest / HTTPX	Tests d'intégration de l'API


Structure du projet
stock-manager-ai/
├── backend/
│   ├── app/
│   │   ├── api/          # Routes FastAPI
│   │   ├── core/         # Configuration et exceptions métier
│   │   ├── database/     # Connexion à PostgreSQL
│   │   ├── models/       # Modèles SQLAlchemy
│   │   ├── schemas/      # Schémas Pydantic
│   │   ├── services/     # Logique métier
│   │   └── main.py       # Point d'entrée de l'API
│   ├── requirements.txt
│   └── README.md
├── database/
│   └── init/
│       ├── 01_schema.sql # Tables, contraintes, triggers, vue et index
│       └── 02_seed.sql   # Données de démonstration
├── tests/
│   ├── conftest.py
│   └── integration/
│       └── test_m1_inventory.py
├── .env.example
├── .gitignore
├── docker-compose.yml
├── pytest.ini
└── README.md
Base de données
Le script database/init/01_schema.sql définit 10 tables. Les quatre tables métier principales sont produits, categories, fournisseurs et mouvements. Les tables previsions, evaluations_modeles, alertes, recommandations, utilisateurs et journal_actions préparent l'intégration des autres fonctionnalités du projet.

La base contient également huit index explicites, trois triggers et une vue SQL.
Élément	Rôle
trg_maj_stock	Mise à jour automatique du stock après insertion d'un mouvement
trg_mouvements_immuables	Interdiction de modifier ou supprimer les mouvements
trg_produits_date_modif	Mise à jour de la date de modification des produits
v_etat_stock	Consultation de l'état et de la valeur du stock par produit


Règles de gestion
- La référence d'un produit est unique. Un produit créé via l'API commence avec un stock nul.
- Les entrées et les retours augmentent le stock ; les sorties le diminuent.
- Un ajustement peut être positif ou négatif, mais jamais nul.
- Le stock ne peut pas devenir négatif ; une opération entraînant un stock négatif est refusée.
- Les mouvements sont immuables. Une erreur est corrigée par un nouveau mouvement d'ajustement.
- Les produits sont archivés et non supprimés via l'API. Les mouvements sur les produits archivés sont refusés.
- Les fournisseurs sont désactivés plutôt que supprimés via l'API.
- Le stock maximum, lorsqu'il est renseigné, doit être supérieur ou égal au point de commande.
- La modification manuelle des seuils active seuils_manuels, afin que le futur moteur de décision puisse les préserver.
- Les dates de mouvement futures sont refusées par l'API.
Installation et lancement
Prérequis
- Git
- Python 3.10 ou supérieur
- Docker et Docker Compose
1. Récupérer le projet
git clone https://github.com/Dev-App-Intelligente/stock-manager-ai.git
cd stock-manager-ai
Se placer sur la branche contenant le module si celui-ci n'est pas encore intégré à la branche principale. Pour une archive ZIP, extraire simplement le contenu et ouvrir un terminal à sa racine.
2. Configurer l'environnement
Sous Windows (PowerShell) :
Copy-Item .env.example .env
Sous Linux / macOS :
cp .env.example .env
Adapter les paramètres du fichier .env :
POSTGRES_DB=stock_db
POSTGRES_USER=stock_user
POSTGRES_PASSWORD=change_moi
PGADMIN_EMAIL=admin@stock.local
PGADMIN_PASSWORD=change_moi
DATABASE_URL=postgresql://stock_user:change_moi@localhost:5432/stock_db
Remplacer les mots de passe d'exemple et reporter le mot de passe PostgreSQL dans DATABASE_URL (encoder les caractères spéciaux dans l'URL si nécessaire). Ne jamais publier le fichier .env sur GitHub. Ces paramètres sont destinés au développement local.
3. Démarrer PostgreSQL et pgAdmin
Depuis la racine :
docker compose up -d
docker compose ps
Les scripts 01_schema.sql et 02_seed.sql sont exécutés automatiquement au premier démarrage, lorsque le volume PostgreSQL est vide. Ils ne sont pas rejoués à chaque redémarrage.

Pour accéder à pgAdmin : http://localhost:5050. Utiliser les identifiants définis dans .env, puis configurer un serveur PostgreSQL avec l'hôte db, le port 5432 et les identifiants PostgreSQL. Depuis la machine hôte, PostgreSQL est accessible sur localhost:5432.
4. Installer les dépendances Python
Depuis la racine du projet :
python -m venv .venv
Activation sous Windows (PowerShell) :
.\.venv\Scripts\Activate.ps1
Activation sous Linux / macOS :
source .venv/bin/activate
Installation :
python -m pip install -r backend/requirements.txt
5. Lancer l'API
cd backend
python -m uvicorn app.main:app --reload
- Swagger UI : http://localhost:8000/docs
- Vérification de l'API et de la base : http://localhost:8000/health
Endpoints de l'API
Méthode	Endpoint	Fonction
GET, POST	/produits	Lister ou créer les produits
GET, PUT	/produits/{id_produit}	Consulter ou modifier un produit
POST	/produits/{id_produit}/archiver	Archiver un produit
POST	/produits/{id_produit}/restaurer	Restaurer un produit
GET, POST	/categories	Lister ou créer les catégories
GET, PUT, DELETE	/categories/{id_categorie}	Consulter, modifier ou supprimer une catégorie
GET, POST	/fournisseurs	Lister ou créer les fournisseurs
GET, PUT, DELETE	/fournisseurs/{id_fournisseur}	Consulter, modifier ou désactiver un fournisseur
GET, POST	/mouvements	Consulter l'historique ou enregistrer un mouvement
GET	/mouvements/{id_mouvement}	Consulter un mouvement
GET	/stock/etat	Consulter l'état du stock par produit
GET	/stock/resume	Consulter les indicateurs globaux du stock
GET	/health	Vérifier la disponibilité de l'API et de la base


Exemple : enregistrer une entrée de stock
Dans Swagger, utiliser POST /mouvements avec un identifiant de produit existant :
{
  "id_produit": 1,
  "type": "entree",
  "quantite": 100,
  "commentaire": "Reception de marchandises"
}
Le mouvement est enregistré et le trigger PostgreSQL met automatiquement le stock à jour. Le service retourne le mouvement créé et le nouveau stock.
Tests
Depuis la racine du projet, avec l'environnement Python activé et PostgreSQL initialisé :
python -m pytest -v
Le fichier tests/integration/test_m1_inventory.py contient 30 tests couvrant les opérations CRUD, les mouvements de stock, les contraintes métier, l'historique et les indicateurs de stock. Les tests utilisent une base PostgreSQL réelle et s'appuient sur des transactions annulées en fin de test. Utiliser de préférence une base de développement ou de test dédiée ; les séquences d'identifiants peuvent avancer malgré le rollback.
Intégration et prochaines étapes
Le module fournit la base métier et les services nécessaires aux modules de préparation des données, de prévision de la demande, de détection des risques et de visualisation.

Le versioning des données et l'automatisation du pipeline ML avec DVC constituent une extension prévue de la responsabilité du module. Ils ne sont pas encore implémentés dans cette version. L'authentification, le moteur de prévision, les alertes prédictives, les recommandations et l'interface Streamlit ne sont pas exposés par cette version de l'API. Docker Compose lance uniquement PostgreSQL et pgAdmin ; le backend est exécuté localement.
