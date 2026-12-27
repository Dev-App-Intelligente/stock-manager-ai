"""Schémas Pydantic : authentification, utilisateurs et journal d'actions."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

RoleUtilisateur = Literal[
    "admin", "gestionnaire_stock", "responsable_achats", "direction"
]


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=150)
    password: str = Field(min_length=1, max_length=200)


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nom: str
    email: str
    role: RoleUtilisateur
    actif: bool
    date_creation: datetime


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserRead


class UserCreate(BaseModel):
    nom: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=150)
    password: str = Field(min_length=6, max_length=200)
    role: RoleUtilisateur = "gestionnaire_stock"
    actif: bool = True


class UserUpdate(BaseModel):
    nom: str | None = Field(None, min_length=1, max_length=100)
    email: str | None = Field(None, min_length=3, max_length=150)
    password: str | None = Field(None, min_length=6, max_length=200)
    role: RoleUtilisateur | None = None
    actif: bool | None = None


class JournalCreate(BaseModel):
    action: str = Field(min_length=1, max_length=50)
    entite: str = Field(min_length=1, max_length=50)
    id_entite: int | None = None
    details: dict[str, Any] | None = None
    id_utilisateur: int | None = None


class JournalRead(BaseModel):
    id: int
    id_utilisateur: int | None = None
    utilisateur_nom: str | None = None
    action: str
    entite: str
    id_entite: int | None = None
    details: dict[str, Any] | None = None
    date_action: datetime
