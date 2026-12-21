"""Logique métier : mouvements de stock (M1.5, M1.6).

Le stock est recalculé par le trigger PostgreSQL trg_maj_stock.
Ce service vérifie les règles avant l'insertion pour renvoyer des messages clairs.
"""
from datetime import date, datetime, time

from sqlalchemy import select
from sqlalchemy.orm import Session, lazyload

from app.core.exceptions import BusinessRuleError, NotFoundError, commit_or_raise
from app.models.inventory import Mouvement, Produit
from app.schemas.mouvements import MouvementCreate

SIGNE = {"entree": 1, "retour": 1, "sortie": -1, "ajustement": 1}


def enregistrer_mouvement(db: Session, donnees: MouvementCreate) -> tuple[Mouvement, float]:
    # Verrouille la ligne du produit pour éviter deux sorties simultanées sur le même stock
    produit = db.scalar(
        select(Produit)
        .options(lazyload("*"))
        .where(Produit.id == donnees.id_produit)
        .with_for_update()
    )
    if produit is None:
        raise NotFoundError(f"Produit {donnees.id_produit} introuvable.")
    if produit.archive:
        db.rollback()
        raise BusinessRuleError("Impossible d'enregistrer un mouvement sur un produit archivé.")

    nouveau_stock = float(produit.stock_actuel) + SIGNE[donnees.type] * donnees.quantite
    if nouveau_stock < 0:
        db.rollback()
        raise BusinessRuleError(
            f"Stock insuffisant pour {produit.reference} : stock actuel {float(produit.stock_actuel):g}, "
            f"mouvement demandé {donnees.type} de {abs(donnees.quantite):g}."
        )

    valeurs = donnees.model_dump(exclude_none=True)
    mouvement = Mouvement(**valeurs)
    db.add(mouvement)
    commit_or_raise(db)  # le trigger met à jour produits.stock_actuel

    db.refresh(mouvement)
    db.refresh(produit)
    return mouvement, float(produit.stock_actuel)


def obtenir_mouvement(db: Session, id_mouvement: int) -> Mouvement:
    mouvement = db.get(Mouvement, id_mouvement)
    if mouvement is None:
        raise NotFoundError(f"Mouvement {id_mouvement} introuvable.")
    return mouvement


def lister_mouvements(
    db: Session,
    id_produit: int | None = None,
    type_mouvement: str | None = None,
    date_debut: date | None = None,
    date_fin: date | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[Mouvement]:
    """F3 : historique filtré par produit, type et période (dates incluses)."""
    requete = select(Mouvement).order_by(Mouvement.date_mouvement.desc(), Mouvement.id.desc())
    if id_produit is not None:
        requete = requete.where(Mouvement.id_produit == id_produit)
    if type_mouvement is not None:
        requete = requete.where(Mouvement.type == type_mouvement)
    if date_debut is not None:
        requete = requete.where(Mouvement.date_mouvement >= datetime.combine(date_debut, time.min))
    if date_fin is not None:
        requete = requete.where(Mouvement.date_mouvement <= datetime.combine(date_fin, time.max))
    return list(db.scalars(requete.limit(limit).offset(offset)).unique())
