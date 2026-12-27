# Pipeline MLOps avec DVC

## 1. Présentation

Projet : Stock Manager AI
Responsable DVC : Oulmidi Rania
Module métier : M1 - Inventory Management

L'objectif est d'assurer le versioning des données,
la reproductibilité des traitements, l'automatisation
de l'entraînement et le suivi des métriques.

Les datasets sont fournis par Anas.
Les modèles de forecasting sont développés par Alae.
L'orchestration, la validation et le versioning DVC
constituent la contribution MLOps de Rania.

## 2. Environnement technique

- Python 3.12.6
- DVC 3.67.1
- Pandas 3.1.2
- NumPy 2.5.5
- Scikit-learn 1.10.0
- Statsmodels 0.15.0
- Git et GitHub
- Windows

Les versions des bibliothèques sont enregistrées dans
requirements-lock.txt.

## 3. Versioning des données

Les trois archives suivies avec DVC sont :

- data/M2_donnees_stock.zip
- data/M2_features.zip
- data/M2_donnees_entrainement.zip

Les fichiers volumineux ne sont pas stockés dans GitHub.
Git conserve les fichiers .dvc, le code source,
les paramètres et les métriques agrégées.

DVC conserve les données et les modèles dans son cache
et dans un espace de stockage local.

## 4. Architecture du pipeline

Le pipeline est défini dans dvc.yaml.

```mermaid
flowchart TD
    A[Donnees stock M2] --> B[validation_stock]
    A --> C[validation_ml]
    D[Features M2] --> C
    E[Donnees entrainement M2] --> C
    B --> C
    C --> F[preparation_training]
    E --> F
    F --> G[entrainement_modeles]
    H[params.yaml] --> G
    I[Module forecasting] --> G
    G --> J[evaluation_modeles]
    G --> K[Modeles versionnes]
    J --> L[Metriques DVC]
```

## 5. Description des stages

| Stage | Fonction | Sortie |
|---|---|---|
| validation_stock | Validation des stocks et mouvements | reports/validation_stock.json |
| validation_ml | Contrôle de qualité des datasets ML | reports/validation_ml.json |
| preparation_training | Extraction du dataset validé | data/prepared/training_data.csv |
| entrainement_modeles | Orchestration des modèles M3 | artifacts/forecasting et results/forecasting |
| evaluation_modeles | Agrégation des métriques | reports/forecast_metrics.json |

Chaque stage déclare ses dépendances et ses sorties.
DVC relance les étapes affectées par une modification.

## 6. Qualité des données

Les contrôles automatisés comprennent :

- Vérification des empreintes SHA-256.
- Cohérence des stocks.
- Absence de stocks négatifs.
- Intégrité des références produits.
- Absence de clés produit-date dupliquées.
- Vérification des quantités.
- Cohérence des features et des données ML.
- Contrôle du rapport des anomalies.

Résultats de validation :

| Indicateur | Valeur |
|---|---:|
| Produits stock | 4877 |
| Mouvements | 1101311 |
| Observations ML | 1189624 |
| Produits forecasting | 1855 |
| Références inconnues | 0 |
| Clés temporelles dupliquées | 0 |
| Stocks négatifs | 0 |
| Écarts de stock | 0 |

## 7. Paramétrage de l'entraînement

Les paramètres sont centralisés dans params.yaml.

```yaml
training:
  max_products: 5
  test_size: 30
  validation_size: 30
  folds: 3
  fold_horizon: 30
  random_state: 42
```

Le paramètre max_products limite le nombre de produits
entraînés pour la démonstration.

La valeur null permet de traiter l'ensemble des produits,
sous réserve des ressources de calcul disponibles.

## 8. Model Versioning

Les modèles générés sont conservés dans :

    artifacts/forecasting/

Chaque modèle dispose notamment des fichiers :

- model.joblib
- metadata.json

Les résultats détaillés sont conservés dans :

    results/forecasting/

Les modèles et les résultats détaillés sont suivis par DVC.

## 9. Comparaison des expériences

Deux expériences ont été réalisées sur des sous-ensembles
de trois puis cinq produits réels.

| Métrique | Version 1 | Version 2 |
|---|---:|---:|
| Produits entraînés | 3 | 5 |
| Entraînements réussis | 3 | 5 |
| Entraînements échoués | 0 | 0 |
| MAE moyenne | 1.031746 | 2.908571 |
| RMSE moyenne | 3.843853 | 5.810815 |
| MAPE moyenne | 97.777778 | 105.488760 |
| WAPE moyenne | 107.973422 | 120.118125 |
| Couverture (%) | 0.1617 | 0.2695 |

Les valeurs NaN sont exclues du calcul des moyennes.

Les moyennes MAPE et WAPE ne concernent que les produits
pour lesquels ces métriques sont définies.

Les périmètres des deux expériences étant différents,
cette comparaison démontre le suivi DVC mais ne permet
pas de conclure à une amélioration des modèles.

## 10. Installation

Créer un environnement virtuel Windows :

```cmd
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements-lock.txt
python -m pip check
```

Le fichier requirements-lock.txt correspond à
l'environnement Windows avec Python 3.12.6.

Son installation sur Linux ou macOS nécessite
une vérification des dépendances spécifiques à Windows.

## 11. Commandes DVC principales

```cmd
dvc repro
dvc dag
dvc status
dvc params diff
dvc metrics show
dvc metrics diff
```

- dvc repro : exécution du pipeline.
- dvc dag : visualisation des dépendances.
- dvc status : vérification des modifications.
- dvc params diff : comparaison des paramètres.
- dvc metrics show : consultation des métriques.
- dvc metrics diff : comparaison des métriques.

## 12. Stockage DVC local

Configurer un stockage local :

```cmd
mkdir "%USERPROFILE%\dvc-storage-stock-manager"
dvc remote add --local -d stockage_local "%USERPROFILE%\dvc-storage-stock-manager"
```

Synchroniser les fichiers versionnés :

```cmd
dvc push
dvc status -c
```

Restaurer les données et modèles dans un dépôt cloné :

```cmd
dvc remote add --local -d stockage_local "%USERPROFILE%\dvc-storage-stock-manager"
dvc pull
dvc status
```

La configuration locale n'est pas publiée sur GitHub.

Le transfert nécessite que le stockage local contienne
déjà les objets DVC de la version concernée.

## 13. Vérification de la reproductibilité

Une vérification a été effectuée dans une nouvelle
copie du dépôt.

Les datasets, modèles et rapports ont été restaurés
avec dvc pull.

Un problème lié notamment aux fins de ligne LF/CRLF
a été identifié lors du premier clonage.

Les corrections suivantes ont été effectuées :

- Standardisation des fins de ligne avec .gitattributes.
- Exclusion des fichiers Python temporaires avec .dvcignore.
- Actualisation des empreintes dans dvc.lock.
- Synchronisation du stockage DVC.

Après un nouveau clonage et une restauration,
la commande dvc status a retourné :

    Data and pipelines are up to date.

La restauration et la cohérence des dépendances
ont ainsi été validées sur Windows.

## 14. Limites et perspectives

- Le pipeline a été exécuté sur cinq produits réels.
- L'entraînement complet des 1855 produits reste à réaliser.
- Le stockage DVC est local et non partagé.
- MLflow est actuellement désactivé dans le pipeline DVC.
- Les performances prédictives restent à améliorer.
- L'installation et la réexécution complète dans un
  environnement Python neuf restent à vérifier.

## 15. Conclusion

Le pipeline permet le versioning des données et des modèles,
la validation automatisée des datasets, la gestion des
paramètres, l'entraînement reproductible et le suivi
des métriques.

Il facilite la traçabilité des traitements et l'intégration
du module forecasting dans le cadre du projet Stock Manager AI.