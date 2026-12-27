# Contrat de données : sorties du pipeline M2

**Statut : PROPOSITION à valider avec Rania (M1), Alae (M3) et Naoufal (M4).**
Les noms de colonnes suivent la section 5.3 du cahier des charges (sans accents, snake_case).
Tous les fichiers sont en CSV UTF-8, séparateur `,`, dates au format ISO `YYYY-MM-DD` (ou `YYYY-MM-DD HH:MM:SS`).
Les fichiers sont écrits dans `data/processed/`. Un échantillon de 1 000 lignes est mis dans `data/sample/`.

## 1. `fournisseurs.csv`  (consommé par M1)
| Colonne | Type | Règle |
|---|---|---|
| id | int | clé unique, à partir de 1 |
| nom | str | non vide |
| contact | str | email fictif |
| delai_moyen | int | jours, 2 à 30 (simulé) |

## 2. `produits.csv`  (consommé par M1, M4)
| Colonne | Type | Règle |
|---|---|---|
| reference | str | clé unique (StockCode nettoyé) |
| designation | str | non vide |
| categorie | str | déduite des mots-clés de la désignation |
| id_fournisseur | int | référence `fournisseurs.id` |
| prix_unitaire | float | > 0 (prix médian du produit, GBP) |
| unite | str | `piece` |
| delai_livraison | int | jours, > 0 (simulé) |
| stock_actuel | int | >= 0 (simulé, voir note) |

M1 attribue son propre `id` à l'import ; `reference` est la clé naturelle de liaison.

## 3. `mouvements.csv`  (consommé par M1)
| Colonne | Type | Règle |
|---|---|---|
| reference_produit | str | existe dans `produits.reference` |
| type | str | `entree`, `sortie`, `retour`, `ajustement` |
| quantite | int | toujours > 0 (le signe est porté par `type`) |
| date | datetime | entre 2009-12-01 et 2011-12-09 |
| commentaire | str | ex. n° de facture ; peut être vide |

Origine : `sortie` = ventes réelles ; `retour` = factures annulées ; `entree` = réceptions SIMULÉES.

## 4. `demande_journaliere.csv`  (consommé par M3)
Une ligne par produit et par jour, **tous les jours du calendrier présents**, jours sans vente = 0.
| Colonne | Type | Règle |
|---|---|---|
| reference_produit | str | existe dans `produits.reference` |
| date | date | continue, sans trou |
| quantite_vendue | int | >= 0 (ventes nettes de retours non incluses) |
| nb_commandes | int | >= 0 |
| prix_moyen | float | prix moyen du jour, rempli par le dernier prix connu si pas de vente |

Les agrégations hebdomadaire et mensuelle (`demande_hebdo.csv`, `demande_mensuelle.csv`) ont les mêmes colonnes avec `date` = début de période.

## 5. `features_journalieres.csv`  (consommé par M3)
Produits ayant au moins 100 jours de ventes (1 855 produits). Clé : (`reference_produit`, `date`). Cible : `quantite_vendue`.
Aucune fuite d'information : les variables d'historique n'utilisent que les jours précédents (jusqu'à J-1).

| Groupe | Colonnes |
|---|---|
| Calendrier | jour_semaine (0=lundi), mois, jour_du_mois, semaine_annee, trimestre, est_weekend, est_ferie (jours fériés UK), jour_ferme (0 vente dans toute la boutique ce jour), jours_avant_noel |
| Historique | lag_1, lag_7, lag_14, lag_28, moy_mobile_7, moy_mobile_14, moy_mobile_28, ecart_type_28, jours_depuis_derniere_vente (vide = pas encore de vente), age_produit_jours, prix_veille |
| Autre | jour_aberrant (journée avec une commande géante) |

Les valeurs vides (début de série) sont normales : à retirer ou à gérer par le modèle.

## Données simulées (graine = 42, voir `config.py`)
fournisseurs, délais de livraison, stock actuel, réceptions (`entree`), catégories. Elles sont synthétiques et doivent être indiquées comme telles dans le rapport.

## Questions à valider
1. **M1 (Rania)** : mêmes noms et types de colonnes que sa base ? Les `type` de mouvement en français sans accent vous conviennent ?
2. **M3 (Alae)** : granularité journalière par défaut OK ? Souhaite-t-il filtrer aux produits avec assez d'historique (par ex. >= 100 jours de ventes) ?
3. **M4 (Naoufal)** : a-t-il besoin d'autres colonnes (coût d'achat, stock max) ?
