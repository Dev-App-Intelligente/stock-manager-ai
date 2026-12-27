from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.auth import utilisateur_optionnel
from app.database.session import get_db
from app.models.inventory import Utilisateur
from app.schemas.stock import EtatProduit, EtatStock, ResumeStock
from app.services import stock_service as service

router = APIRouter(prefix="/stock", tags=["État du stock"])


@router.get("/etat", response_model=list[EtatStock])
def etat(
    etat: EtatProduit | None = None,
    categorie: str | None = None,
    fournisseur: str | None = None,
    _utilisateur: Utilisateur | None = Depends(utilisateur_optionnel),
    db: Session = Depends(get_db),
):
    """État de chaque produit actif : rupture, critique, a_commander, surstock ou normal."""
    return service.etat_stock(db, etat, categorie, fournisseur)


@router.get("/resume", response_model=ResumeStock)
def resume(
    _utilisateur: Utilisateur | None = Depends(utilisateur_optionnel),
    db: Session = Depends(get_db),
):
    """Indicateurs globaux pour le tableau de bord."""
    return service.resume_stock(db)
