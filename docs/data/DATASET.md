# Fiche dataset : Online Retail II (UCI)

**Responsable** : HARISS Anas (M2, tâche M2.1)
**Source** : UCI Machine Learning Repository, "Online Retail II" (id 502). Licence CC BY 4.0.
**Fichier** : `data/raw/online_retail_II.csv` (95 Mo)

## Description
Transactions d'un détaillant en ligne britannique (cadeaux et articles de maison, nombreux clients grossistes).

- Période : 2009-12-01 au 2011-12-09 (environ 2 ans)
- Volume : 1 067 371 lignes, 8 colonnes
- 5 305 codes produits, 5 942 clients, 43 pays (UK : 92 % des lignes)

## Colonnes
| Colonne | Type | Description | Usage projet |
|---|---|---|---|
| Invoice | texte | N° de facture ; préfixe `C` = annulation/retour | mouvements.id / type |
| StockCode | texte | Code produit | produits.référence |
| Description | texte | Désignation | produits.désignation |
| Quantity | entier | Quantité (négative = retour) | mouvements.quantité |
| InvoiceDate | datetime | Date et heure | mouvements.date |
| Price | décimal | Prix unitaire (GBP) | produits.prix_unitaire |
| Customer ID | décimal | Id client (souvent absent) | non utilisé (anonymisé) |
| Country | texte | Pays du client | filtre éventuel |

## Problèmes de qualité détectés
| Problème | Volume | Traitement prévu (M2.3) |
|---|---|---|
| Doublons exacts | 34 335 lignes | suppression |
| Description manquante | 4 382 | reconstitution via le StockCode, sinon suppression |
| Customer ID manquant | 243 007 (23 %) | colonne ignorée (inutile pour la demande) |
| Quantités négatives | 22 950 | retours/annulations : séparés des ventes |
| Factures annulées (préfixe C) | 19 494 | type de mouvement "retour" |
| Prix <= 0 | 6 207 (dont 5 négatifs) | suppression ou marquage (ajustements) |
| Codes non produits (POST, DOT, M, D, S, BANK CHARGES, ADJUST, AMAZONFEE, TEST001...) | plusieurs milliers | exclusion |
| Valeurs extrêmes (Quantity ±80 995, Price jusqu'à 38 970) | quelques lignes | détection IQR / seuils, vérification manuelle |
| Plusieurs descriptions pour un même code | 5 698 desc. pour 5 305 codes | une désignation canonique par code |

## Données absentes à simuler (exigées par le cahier des charges)
- Fournisseurs (table `fournisseurs`) et affectation produit -> fournisseur
- Délai de livraison par produit/fournisseur
- Stock initial et mouvements d'entrée (réceptions) : le dataset ne contient que des sorties
- Catégories produits (à déduire des mots-clés de la désignation)
- Stock de sécurité, point de commande, stock max : calculés par M4

Toute donnée simulée sera générée avec une graine fixe (reproductible) et clairement signalée comme synthétique.

## Limites
- Ce sont des ventes, pas la demande réelle : les ruptures passées censurent la demande.
- Beaucoup de produits à demande intermittente (méthode de Croston à prévoir côté M3).
- Forte saisonnalité de Noël, avec seulement 2 cycles annuels.
- Une partie des clients sont des grossistes : pics de quantité.
