"""Authentification des utilisateurs et contrôle d'accès par rôle (F27)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import (
    TokenError,
    auth_required,
    create_token,
    decode_token,
    verify_password,
)
from app.database.session import get_db
from app.models.inventory import Utilisateur
from app.schemas.auth import LoginRequest, LoginResponse, UserRead

router = APIRouter(prefix="/auth", tags=["Authentification"])

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "admin": {
        "manage_products",
        "manage_movements",
        "manage_referentiels",
        "manage_alerts",
        "manage_recommendations",
        "manage_settings",
        "manage_users",
        "manage_models",
        "view_journal",
    },
    "gestionnaire_stock": {
        "manage_products",
        "manage_movements",
        "manage_referentiels",
        "manage_alerts",
        "manage_recommendations",
        "manage_settings",
    },
    "responsable_achats": {
        "manage_referentiels",
        "manage_alerts",
        "manage_recommendations",
        "manage_settings",
    },
    "direction": {"view_journal"},
}


def _bearer(authorization: str | None) -> str | None:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    return token or None


def _resolve_user(authorization: str | None, db: Session, *, required: bool) -> Utilisateur | None:
    token = _bearer(authorization)
    if not token:
        if required or auth_required():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentification requise.",
            )
        return None
    try:
        payload = decode_token(token)
    except TokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)
        ) from exc
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)
        ) from exc
    try:
        user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Jeton d'authentification invalide.",
        ) from exc
    utilisateur = db.get(Utilisateur, user_id)
    if utilisateur is None or not utilisateur.actif:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Utilisateur inactif ou introuvable.",
        )
    return utilisateur


def utilisateur_courant(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> Utilisateur:
    """Dépendance stricte : exige toujours un jeton valide (``/auth/me``)."""
    utilisateur = _resolve_user(authorization, db, required=True)
    assert utilisateur is not None
    return utilisateur


def utilisateur_optionnel(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> Utilisateur | None:
    """Dépendance lecture : exige un jeton si l'auth est active, sinon None."""
    return _resolve_user(authorization, db, required=False)


def require_permission(permission: str):
    """Dépendance d'écriture : vérifie l'authentification et la permission."""

    def dependency(
        utilisateur: Utilisateur | None = Depends(utilisateur_optionnel),
    ) -> Utilisateur | None:
        if not auth_required():
            return utilisateur
        if utilisateur is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentification requise.",
            )
        if permission not in ROLE_PERMISSIONS.get(utilisateur.role, set()):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permission insuffisante : {permission}.",
            )
        return utilisateur

    return dependency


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
    try:
        token = create_token(utilisateur.id, utilisateur.email, utilisateur.role)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)
        ) from exc
    return LoginResponse(access_token=token, user=UserRead.model_validate(utilisateur))


@router.get("/me", response_model=UserRead)
def me(utilisateur: Utilisateur = Depends(utilisateur_courant)) -> Utilisateur:
    return utilisateur
