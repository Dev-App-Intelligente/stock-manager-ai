from datetime import date

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.auth import require_permission, utilisateur_optionnel
from app.database.session import get_db
from app.models.inventory import Utilisateur
from app.schemas.mouvements import MouvementCreate, MouvementCree, MouvementRead, TypeMouvement
from app.services import mouvements_service as service

router = APIRouter(prefix="/mouvements", tags=["Mouvements de stock"])


@router.get("", response_model=list[MouvementRead])
def lister(
    id_produit: int | None = None,
    type: TypeMouvement | None = None,
    date_debut: date | None = Query(None, description="AAAA-MM-JJ, incluse"),
    date_fin: date | None = Query(None, description="AAAA-MM-JJ, incluse"),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    _utilisateur: Utilisateur | None = Depends(utilisateur_optionnel),
    db: Session = Depends(get_db),
):
    return service.lister_mouvements(db, id_produit, type, date_debut, date_fin, limit, offset)


@router.get("/{id_mouvement}", response_model=MouvementRead)
def obtenir(
    id_mouvement: int,
    _utilisateur: Utilisateur | None = Depends(utilisateur_optionnel),
    db: Session = Depends(get_db),
):
    return service.obtenir_mouvement(db, id_mouvement)


@router.post("", response_model=MouvementCree, status_code=status.HTTP_201_CREATED)
def enregistrer(
    donnees: MouvementCreate,
    utilisateur: Utilisateur | None = Depends(require_permission("manage_movements")),
    db: Session = Depends(get_db),
):
    """Enregistre une entrée, une sortie, un retour ou un ajustement. Le stock est mis à jour automatiquement.

    Les mouvements ne se modifient pas et ne se suppriment pas : une erreur se corrige par un ajustement.
    L'utilisateur enregistré est toujours celui du jeton authentifié.
    """
    donnees = donnees.model_copy(
        update={"id_utilisateur": utilisateur.id if utilisateur is not None else None}
    )
    mouvement, stock_apres = service.enregistrer_mouvement(db, donnees)
    return MouvementCree(**MouvementRead.model_validate(mouvement).model_dump(), stock_produit_apres=stock_apres)
