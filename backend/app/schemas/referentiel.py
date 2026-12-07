"""Schémas Pydantic : catégories et fournisseurs."""
from pydantic import BaseModel, ConfigDict, Field


# ----- Catégories -----
class CategorieCreate(BaseModel):
    nom: str = Field(min_length=1, max_length=100)
    description: str | None = None


class CategorieUpdate(BaseModel):
    nom: str | None = Field(None, min_length=1, max_length=100)
    description: str | None = None


class CategorieRead(CategorieCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int


# ----- Fournisseurs -----
class FournisseurCreate(BaseModel):
    nom: str = Field(min_length=1, max_length=150)
    contact: str | None = Field(None, max_length=150)
    email: str | None = Field(None, max_length=150)
    telephone: str | None = Field(None, max_length=30)
    delai_moyen: int = Field(7, ge=0, description="Délai moyen de livraison en jours")


class FournisseurUpdate(BaseModel):
    nom: str | None = Field(None, min_length=1, max_length=150)
    contact: str | None = Field(None, max_length=150)
    email: str | None = Field(None, max_length=150)
    telephone: str | None = Field(None, max_length=30)
    delai_moyen: int | None = Field(None, ge=0)
    actif: bool | None = None


class FournisseurRead(FournisseurCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    actif: bool
