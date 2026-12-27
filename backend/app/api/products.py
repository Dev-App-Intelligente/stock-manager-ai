from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.auth import require_permission, utilisateur_optionnel
from app.database.session import get_db
from app.models.inventory import Utilisateur
from app.schemas.produits import ProduitCreate, ProduitRead, ProduitUpdate
from app.services import produits_service as service

router = APIRouter(prefix="/produits", tags=["Produits"])


@router.get("", response_model=list[ProduitRead])
def lister(
    id_categorie: int | None = None,
    id_fournisseur: int | None = None,
    recherche: str | None = Query(None, description="Recherche dans la référence ou la désignation"),
    inclure_archives: bool = False,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    _utilisateur: Utilisateur | None = Depends(utilisateur_optionnel),
    db: Session = Depends(get_db),
):
    return service.lister_produits(db, id_categorie, id_fournisseur, recherche, inclure_archives, limit, offset)


@router.get("/{id_produit}", response_model=ProduitRead)
def obtenir(
    id_produit: int,
    _utilisateur: Utilisateur | None = Depends(utilisateur_optionnel),
    db: Session = Depends(get_db),
):
    return service.obtenir_produit(db, id_produit)


@router.post("", response_model=ProduitRead, status_code=status.HTTP_201_CREATED)
def creer(
    donnees: ProduitCreate,
    _utilisateur: Utilisateur | None = Depends(require_permission("manage_products")),
    db: Session = Depends(get_db),
):
    return service.creer_produit(db, donnees)


@router.put("/{id_produit}", response_model=ProduitRead)
def modifier(
    id_produit: int,
    donnees: ProduitUpdate,
    _utilisateur: Utilisateur | None = Depends(require_permission("manage_products")),
    db: Session = Depends(get_db),
):
    return service.modifier_produit(db, id_produit, donnees)


@router.post("/{id_produit}/archiver", response_model=ProduitRead)
def archiver(
    id_produit: int,
    _utilisateur: Utilisateur | None = Depends(require_permission("manage_products")),
    db: Session = Depends(get_db),
):
    return service.archiver_produit(db, id_produit)


@router.post("/{id_produit}/restaurer", response_model=ProduitRead)
def restaurer(
    id_produit: int,
    _utilisateur: Utilisateur | None = Depends(require_permission("manage_products")),
    db: Session = Depends(get_db),
):
    return service.restaurer_produit(db, id_produit)
