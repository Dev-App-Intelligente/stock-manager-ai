"""Gestion des utilisateurs et des rôles (F27)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import require_permission
from app.core.exceptions import BusinessRuleError, NotFoundError, commit_or_raise
from app.core.security import hash_password
from app.database.session import get_db
from app.models.inventory import Utilisateur
from app.schemas.auth import UserCreate, UserRead, UserUpdate

router = APIRouter(prefix="/utilisateurs", tags=["Utilisateurs"])


@router.get("", response_model=list[UserRead])
def lister(
    _utilisateur: Utilisateur | None = Depends(require_permission("manage_users")),
    db: Session = Depends(get_db),
):
    return list(db.scalars(select(Utilisateur).order_by(Utilisateur.nom)))


@router.post("", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def creer(
    donnees: UserCreate,
    _utilisateur: Utilisateur | None = Depends(require_permission("manage_users")),
    db: Session = Depends(get_db),
):
    existant = db.scalar(select(Utilisateur).where(Utilisateur.email == donnees.email.strip().lower()))
    if existant is not None:
        raise BusinessRuleError("Un utilisateur utilise déjà cet email.")
    utilisateur = Utilisateur(
        nom=donnees.nom.strip(),
        email=donnees.email.strip().lower(),
        mot_de_passe_hache=hash_password(donnees.password),
        role=donnees.role,
        actif=donnees.actif,
    )
    db.add(utilisateur)
    commit_or_raise(db)
    db.refresh(utilisateur)
    return utilisateur


@router.put("/{id_utilisateur}", response_model=UserRead)
def modifier(
    id_utilisateur: int,
    donnees: UserUpdate,
    _utilisateur: Utilisateur | None = Depends(require_permission("manage_users")),
    db: Session = Depends(get_db),
):
    utilisateur = db.get(Utilisateur, id_utilisateur)
    if utilisateur is None:
        raise NotFoundError(f"Utilisateur {id_utilisateur} introuvable.")
    modifications = donnees.model_dump(exclude_unset=True, exclude_none=True)
    mot_de_passe = modifications.pop("password", None)
    if "email" in modifications:
        modifications["email"] = modifications["email"].strip().lower()
        doublon = db.scalar(
            select(Utilisateur).where(
                Utilisateur.email == modifications["email"], Utilisateur.id != id_utilisateur
            )
        )
        if doublon is not None:
            raise BusinessRuleError("Un utilisateur utilise déjà cet email.")
    if mot_de_passe:
        utilisateur.mot_de_passe_hache = hash_password(mot_de_passe)
    for champ, valeur in modifications.items():
        setattr(utilisateur, champ, valeur)
    commit_or_raise(db)
    db.refresh(utilisateur)
    return utilisateur
