"""Logique métier : produits (M1.3)."""
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import BusinessRuleError, NotFoundError, commit_or_raise
from app.models.inventory import Produit
from app.schemas.produits import ProduitCreate, ProduitUpdate

CHAMPS_SEUILS = {"stock_securite", "point_commande", "stock_max"}


def lister_produits(
    db: Session,
    id_categorie: int | None = None,
    id_fournisseur: int | None = None,
    recherche: str | None = None,
    inclure_archives: bool = False,
    limit: int = 100,
    offset: int = 0,
) -> list[Produit]:
    requete = select(Produit).order_by(Produit.reference)
    if not inclure_archives:
        requete = requete.where(Produit.archive.is_(False))
    if id_categorie is not None:
        requete = requete.where(Produit.id_categorie == id_categorie)
    if id_fournisseur is not None:
        requete = requete.where(Produit.id_fournisseur == id_fournisseur)
    if recherche:
        motif = f"%{recherche}%"
        requete = requete.where(or_(Produit.reference.ilike(motif), Produit.designation.ilike(motif)))
    return list(db.scalars(requete.limit(limit).offset(offset)).unique())


def obtenir_produit(db: Session, id_produit: int) -> Produit:
    produit = db.get(Produit, id_produit)
    if produit is None:
        raise NotFoundError(f"Produit {id_produit} introuvable.")
    return produit


def creer_produit(db: Session, donnees: ProduitCreate) -> Produit:
    produit = Produit(**donnees.model_dump())
    # Si l'utilisateur saisit des seuils dès la création, M4 ne doit pas les écraser
    produit.seuils_manuels = any(getattr(donnees, c) not in (None, 0) for c in CHAMPS_SEUILS)
    db.add(produit)
    commit_or_raise(db)
    db.refresh(produit)
    return produit


def modifier_produit(db: Session, id_produit: int, donnees: ProduitUpdate) -> Produit:
    produit = obtenir_produit(db, id_produit)
    if produit.archive:
        raise BusinessRuleError("Ce produit est archivé : restaurez-le avant de le modifier.")

    modifications = donnees.model_dump(exclude_unset=True)
    for champ, valeur in modifications.items():
        setattr(produit, champ, valeur)

    if CHAMPS_SEUILS & modifications.keys():
        produit.seuils_manuels = True  # F12 : seuils modifiés à la main

    if produit.stock_max is not None and produit.stock_max < produit.point_commande:
        db.rollback()
        raise BusinessRuleError("Le stock maximum doit être supérieur ou égal au point de commande.")

    commit_or_raise(db)
    db.refresh(produit)
    return produit


def archiver_produit(db: Session, id_produit: int) -> Produit:
    """F1 : un produit n'est jamais supprimé (il a un historique), il est archivé."""
    produit = obtenir_produit(db, id_produit)
    produit.archive = True
    commit_or_raise(db)
    db.refresh(produit)
    return produit


def restaurer_produit(db: Session, id_produit: int) -> Produit:
    produit = obtenir_produit(db, id_produit)
    produit.archive = False
    commit_or_raise(db)
    db.refresh(produit)
    return produit
