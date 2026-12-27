"""Authentification des utilisateurs (F27)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import TokenError, create_token, decode_token, verify_password
from app.database.session import get_db
from app.models.inventory import Utilisateur
from app.schemas.auth import LoginRequest, LoginResponse, UserRead

router = APIRouter(prefix="/auth", tags=["Authentification"])


def _bearer(authorization: str | None) -> str | None:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    return authorization.split(" ", 1)[1].strip()


def utilisateur_courant(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> Utilisateur:
    token = _bearer(authorization)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentification requise.")
    try:
        payload = decode_token(token)
    except TokenError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    utilisateur = db.get(Utilisateur, int(payload["sub"]))
    if utilisateur is None or not utilisateur.actif:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Utilisateur inactif ou introuvable.")
    return utilisateur


@router.post("/login", response_model=LoginResponse)
def login(donnees: LoginRequest, db: Session = Depends(get_db)) -> LoginResponse:
    utilisateur = db.scalar(
        select(Utilisateur).where(func.lower(Utilisateur.email) == donnees.email.strip().lower())
    )
    if utilisateur is None or not utilisateur.actif or not verify_password(
        donnees.password, utilisateur.mot_de_passe_hache
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email ou mot de passe incorrect.",
        )
    token = create_token(utilisateur.id, utilisateur.email, utilisateur.role)
    return LoginResponse(access_token=token, user=UserRead.model_validate(utilisateur))


@router.get("/me", response_model=UserRead)
def me(utilisateur: Utilisateur = Depends(utilisateur_courant)) -> Utilisateur:
    return utilisateur
