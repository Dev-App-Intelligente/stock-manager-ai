from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.auth import require_permission, utilisateur_optionnel
from app.database.session import get_db
from app.models.inventory import Utilisateur
from app.schemas.referentiel import CategorieCreate, CategorieRead, CategorieUpdate
from app.services import referentiel_service as service

router = APIRouter(prefix="/categories", tags=["Catégories"])


@router.get("", response_model=list[CategorieRead])
def lister(
    _utilisateur: Utilisateur | None = Depends(utilisateur_optionnel),
    db: Session = Depends(get_db),
):
    return service.lister_categories(db)


@router.get("/{id_categorie}", response_model=CategorieRead)
def obtenir(
    id_categorie: int,
    _utilisateur: Utilisateur | None = Depends(utilisateur_optionnel),
    db: Session = Depends(get_db),
):
    return service.obtenir_categorie(db, id_categorie)


@router.post("", response_model=CategorieRead, status_code=status.HTTP_201_CREATED)
def creer(
    donnees: CategorieCreate,
    _utilisateur: Utilisateur | None = Depends(require_permission("manage_referentiels")),
    db: Session = Depends(get_db),
):
    return service.creer_categorie(db, donnees)


@router.put("/{id_categorie}", response_model=CategorieRead)
def modifier(
    id_categorie: int,
    donnees: CategorieUpdate,
    _utilisateur: Utilisateur | None = Depends(require_permission("manage_referentiels")),
    db: Session = Depends(get_db),
):
    return service.modifier_categorie(db, id_categorie, donnees)


@router.delete("/{id_categorie}", status_code=status.HTTP_204_NO_CONTENT)
def supprimer(
    id_categorie: int,
    _utilisateur: Utilisateur | None = Depends(require_permission("manage_referentiels")),
    db: Session = Depends(get_db),
):
    service.supprimer_categorie(db, id_categorie)
