"""Erreurs métier et traduction des erreurs PostgreSQL en messages clairs."""
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session


class NotFoundError(Exception):
    """L'élément demandé n'existe pas (HTTP 404)."""


class BusinessRuleError(Exception):
    """Une règle de gestion n'est pas respectée (HTTP 400)."""


# Nom de la contrainte PostgreSQL -> message affiché à l'utilisateur
MESSAGES_CONTRAINTES = {
    "produits_reference_key": "Cette référence produit existe déjà.",
    "produits_stock_actuel_check": "Stock insuffisant : le stock ne peut pas devenir négatif.",
    "produits_check": "Le stock maximum doit être supérieur ou égal au point de commande.",
    "produits_id_categorie_fkey": "La catégorie indiquée n'existe pas.",
    "produits_id_fournisseur_fkey": "Le fournisseur indiqué n'existe pas.",
    "categories_nom_key": "Une catégorie porte déjà ce nom.",
    "fournisseurs_nom_key": "Un fournisseur porte déjà ce nom.",
    "mouvements_id_produit_fkey": "Le produit indiqué n'existe pas.",
    "mouvements_id_utilisateur_fkey": "L'utilisateur indiqué n'existe pas.",
    "utilisateurs_email_key": "Un utilisateur utilise déjà cet email.",
    "journal_actions_id_utilisateur_fkey": "L'utilisateur indiqué n'existe pas.",
}


def commit_or_raise(db: Session, message_par_defaut: str = "Opération refusée par la base de données.") -> None:
    """Valide la transaction ; en cas de violation de contrainte, annule et lève une BusinessRuleError."""
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        contrainte = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        raise BusinessRuleError(MESSAGES_CONTRAINTES.get(contrainte, message_par_defaut)) from exc
