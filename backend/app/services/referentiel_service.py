"""Logique métier : catégories et fournisseurs (M1.4)."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError, commit_or_raise
from app.models.inventory import Categorie, Fournisseur
from app.schemas.referentiel import (
    CategorieCreate,
    CategorieUpdate,
    FournisseurCreate,
    FournisseurUpdate,
)


# ----- Catégories -----
def lister_categories(db: Session) -> list[Categorie]:
    return list(db.scalars(select(Categorie).order_by(Categorie.nom)))


def obtenir_categorie(db: Session, id_categorie: int) -> Categorie:
    categorie = db.get(Categorie, id_categorie)
    if categorie is None:
        raise NotFoundError(f"Catégorie {id_categorie} introuvable.")
    return categorie


def creer_categorie(db: Session, donnees: CategorieCreate) -> Categorie:
    categorie = Categorie(**donnees.model_dump())
    db.add(categorie)
    commit_or_raise(db)
    db.refresh(categorie)
    return categorie


def modifier_categorie(db: Session, id_categorie: int, donnees: CategorieUpdate) -> Categorie:
    categorie = obtenir_categorie(db, id_categorie)
    for champ, valeur in donnees.model_dump(exclude_unset=True).items():
        setattr(categorie, champ, valeur)
    commit_or_raise(db)
    db.refresh(categorie)
    return categorie


def supprimer_categorie(db: Session, id_categorie: int) -> None:
    """Les produits de cette catégorie passent à 'sans catégorie' (ON DELETE SET NULL)."""
    categorie = obtenir_categorie(db, id_categorie)
    db.delete(categorie)
    commit_or_raise(db)


# ----- Fournisseurs -----
def lister_fournisseurs(db: Session, inclure_inactifs: bool = False) -> list[Fournisseur]:
    requete = select(Fournisseur).order_by(Fournisseur.nom)
    if not inclure_inactifs:
        requete = requete.where(Fournisseur.actif.is_(True))
    return list(db.scalars(requete))


def obtenir_fournisseur(db: Session, id_fournisseur: int) -> Fournisseur:
    fournisseur = db.get(Fournisseur, id_fournisseur)
    if fournisseur is None:
        raise NotFoundError(f"Fournisseur {id_fournisseur} introuvable.")
    return fournisseur


def creer_fournisseur(db: Session, donnees: FournisseurCreate) -> Fournisseur:
    fournisseur = Fournisseur(**donnees.model_dump())
    db.add(fournisseur)
    commit_or_raise(db)
    db.refresh(fournisseur)
    return fournisseur


def modifier_fournisseur(db: Session, id_fournisseur: int, donnees: FournisseurUpdate) -> Fournisseur:
    fournisseur = obtenir_fournisseur(db, id_fournisseur)
    for champ, valeur in donnees.model_dump(exclude_unset=True).items():
        setattr(fournisseur, champ, valeur)
    commit_or_raise(db)
    db.refresh(fournisseur)
    return fournisseur


def desactiver_fournisseur(db: Session, id_fournisseur: int) -> Fournisseur:
    """On ne supprime pas un fournisseur (historique) : on le désactive."""
    fournisseur = obtenir_fournisseur(db, id_fournisseur)
    fournisseur.actif = False
    commit_or_raise(db)
    db.refresh(fournisseur)
    return fournisseur
