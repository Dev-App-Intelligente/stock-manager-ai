from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.auth import require_permission, utilisateur_optionnel
from app.database.session import get_db
from app.models.inventory import Utilisateur
from app.schemas.referentiel import FournisseurCreate, FournisseurRead, FournisseurUpdate
from app.services import referentiel_service as service

router = APIRouter(prefix="/fournisseurs", tags=["Fournisseurs"])


@router.get("", response_model=list[FournisseurRead])
def lister(
    inclure_inactifs: bool = False,
    _utilisateur: Utilisateur | None = Depends(utilisateur_optionnel),
    db: Session = Depends(get_db),
):
    return service.lister_fournisseurs(db, inclure_inactifs)


@router.get("/{id_fournisseur}", response_model=FournisseurRead)
def obtenir(
    id_fournisseur: int,
    _utilisateur: Utilisateur | None = Depends(utilisateur_optionnel),
    db: Session = Depends(get_db),
):
    return service.obtenir_fournisseur(db, id_fournisseur)


@router.post("", response_model=FournisseurRead, status_code=status.HTTP_201_CREATED)
def creer(
    donnees: FournisseurCreate,
    _utilisateur: Utilisateur | None = Depends(require_permission("manage_referentiels")),
    db: Session = Depends(get_db),
):
    return service.creer_fournisseur(db, donnees)


@router.put("/{id_fournisseur}", response_model=FournisseurRead)
def modifier(
    id_fournisseur: int,
    donnees: FournisseurUpdate,
    _utilisateur: Utilisateur | None = Depends(require_permission("manage_referentiels")),
    db: Session = Depends(get_db),
):
    return service.modifier_fournisseur(db, id_fournisseur, donnees)


@router.delete("/{id_fournisseur}", response_model=FournisseurRead)
def desactiver(
    id_fournisseur: int,
    _utilisateur: Utilisateur | None = Depends(require_permission("manage_referentiels")),
    db: Session = Depends(get_db),
):
    """Désactive le fournisseur (pas de suppression physique)."""
    return service.desactiver_fournisseur(db, id_fournisseur)
