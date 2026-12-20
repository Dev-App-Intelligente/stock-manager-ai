# Stock Manager AI — Application & intégration

Branche de travail de Taha El RHAYYATE (M5) : interface Streamlit, client d'API et intégration progressive des modules.

## Structure

```text
frontend/
├── Dockerfile              # Image de l'interface Streamlit
├── Home.py                 # Tableau de bord
├── pages/                  # Écrans Streamlit
└── services/api_client.py  # Communication avec FastAPI

tests/unit/                 # Tests client API et pages (sans service démarré)
docs/integration_matrix.md  # Contrats, endpoints et clés produit à harmoniser
docker-compose.yml          # Lancement de l'interface en conteneur
```

Le backend M1 fourni par Rania est actuellement utilisé comme référence externe ; il n'est pas copié dans cette branche. Le frontend s'appuie sur son contrat documenté : `/health`, `/produits`, `/stock/resume` et `/stock/etat`.

## Démarrer l'interface

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r frontend/requirements.txt
$env:STOCK_API_URL = "http://localhost:8000"
streamlit run frontend/Home.py
```

Le backend FastAPI doit être lancé séparément sur l'adresse configurée par `STOCK_API_URL`.
Les pages Alertes et Recommandations utilisent temporairement l'API de démonstration M4, configurée par `M4_API_URL` (par défaut `http://localhost:8001`). Ses CSV ne sont pas encore synchronisés avec PostgreSQL M1.

## Lancer l'interface avec Docker

```powershell
docker compose up --build ui
```

Le conteneur `ui` expose Streamlit sur `http://localhost:8501` et contacte les API de l'hôte via `host.docker.internal` (`DOCKER_STOCK_API_URL` et `DOCKER_M4_API_URL` pour les surcharger). Les services PostgreSQL et backend seront ajoutés au `docker-compose.yml` après fusion des branches M1/M3/M4.

## Configuration

Copier `.env.example` en `.env` pour documenter localement l'adresse de l'API. Ne jamais committer `.env` ni les secrets.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest
```

Les tests simulent les réponses HTTP : aucun service ni base de données ne doit être démarré.

## Travail Git

Les changements sont développés sur une branche dédiée, testés, puis proposés par Pull Request. Les documents de référence personnels ne font pas partie du dépôt.
