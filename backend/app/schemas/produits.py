"""Schémas Pydantic : produits (F1, F12)."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ProduitBase(BaseModel):
    reference: str = Field(min_length=1, max_length=50)
    designation: str = Field(min_length=1, max_length=200)
    id_categorie: int | None = None
    id_fournisseur: int | None = None
    prix_unitaire: float = Field(0, ge=0)
    unite: str = Field("unite", min_length=1, max_length=20)
    delai_livraison: int = Field(7, ge=0, description="Délai de livraison en jours")
    stock_securite: float = Field(0, ge=0)
    point_commande: float = Field(0, ge=0)
    stock_max: float | None = Field(None, ge=0)


class ProduitCreate(ProduitBase):
    """Le stock initial ne se saisit pas ici : il s'enregistre par un mouvement 'entree'."""

    @model_validator(mode="after")
    def verifier_seuils(self):
        if self.stock_max is not None and self.stock_max < self.point_commande:
            raise ValueError("Le stock maximum doit être supérieur ou égal au point de commande.")
        return self


class ProduitUpdate(BaseModel):
    """Tous les champs sont facultatifs : seuls les champs envoyés sont modifiés."""
    reference: str | None = Field(None, min_length=1, max_length=50)
    designation: str | None = Field(None, min_length=1, max_length=200)
    id_categorie: int | None = None
    id_fournisseur: int | None = None
    prix_unitaire: float | None = Field(None, ge=0)
    unite: str | None = Field(None, min_length=1, max_length=20)
    delai_livraison: int | None = Field(None, ge=0)
    stock_securite: float | None = Field(None, ge=0)
    point_commande: float | None = Field(None, ge=0)
    stock_max: float | None = Field(None, ge=0)


class ProduitRead(ProduitBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    stock_actuel: float
    seuils_manuels: bool
    archive: bool
    nom_categorie: str | None = None
    nom_fournisseur: str | None = None
    date_creation: datetime
    date_modification: datetime
