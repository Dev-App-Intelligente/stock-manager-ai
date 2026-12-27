"""Authentification Bearer et permissions de l'API M4.

L'API M4 partage le meme ``SECRET_KEY`` que l'API M1 : les jetons emis par
``POST /auth/login`` sont donc valides directement cote M4. Aucune valeur par
defaut n'est fournie pour ``SECRET_KEY``.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, status

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "admin": {
        "manage_products",
        "manage_movements",
        "manage_referentiels",
        "manage_alerts",
        "manage_recommendations",
        "manage_settings",
        "manage_users",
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


class TokenError(ValueError):
    """Jeton absent, invalide ou expire."""


@dataclass(frozen=True)
class AuthUser:
    id: int
    email: str
    role: str


def auth_required() -> bool:
    """Authentification obligatoire par defaut (desactivable pour les tests)."""
    value = os.getenv("STOCK_REQUIRE_AUTH")
    if value is None or not value.strip():
        return True
    return value.strip().lower() in {"1", "true", "oui", "yes", "on"}


def _secret_key() -> str:
    value = (os.getenv("SECRET_KEY") or "").strip()
    if not value:
        raise RuntimeError(
            "SECRET_KEY non configuree : definissez-la dans l'environnement ou .env."
        )
    return value


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def decode_token(token: str) -> dict:
    try:
        body, signature = token.split(".", 1)
        expected = hmac.new(
            _secret_key().encode("utf-8"), body.encode("ascii"), hashlib.sha256
        ).digest()
        if not hmac.compare_digest(_b64decode(signature), expected):
            raise TokenError("Signature du jeton invalide.")
        payload = json.loads(_b64decode(body))
    except TokenError:
        raise
    except RuntimeError:
        raise
    except Exception as exc:  # noqa: BLE001 - tout jeton malforme est refuse
        raise TokenError("Jeton d'authentification invalide.") from exc
    if int(payload.get("exp", 0)) < int(time.time()):
        raise TokenError("Session expiree, reconnectez-vous.")
    return payload


def _bearer(authorization: str | None) -> str | None:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    return token or None


def _user_is_active(user_id: int) -> bool:
    """Vérifie dans PostgreSQL que l'utilisateur du jeton existe et est actif.

    M1 et M4 partagent la table ``utilisateurs`` : désactiver un compte dans
    l'interface (ou via l'API) doit révoquer immédiatement son accès aux deux
    APIs, sans attendre l'expiration du jeton.
    """
    from inventory_intelligence.storage import _connect, database_url_from_env

    with _connect(database_url_from_env()) as conn, conn.cursor() as cur:
        cur.execute("SELECT actif FROM utilisateurs WHERE id = %s", (user_id,))
        row = cur.fetchone()
    return row is not None and row[0] is True


def get_current_user(authorization: str | None = Header(default=None)) -> AuthUser | None:
    """Retourne l'utilisateur du jeton, ou ``None`` si l'auth est desactivee."""
    token = _bearer(authorization)
    if not token:
        if auth_required():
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
        role = str(payload["role"])
        email = str(payload.get("email") or "")
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Jeton d'authentification invalide.",
        ) from exc
    if role not in ROLE_PERMISSIONS:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Role inconnu dans le jeton."
        )
    # Cohérence du compte avec la base utilisateurs partagée avec M1 : un compte
    # supprimé ou désactivé est immédiatement révoqué ici aussi.
    if auth_required() and not _user_is_active(user_id):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Utilisateur inactif ou introuvable.",
        )
    return AuthUser(id=user_id, email=email, role=role)


def require_permission(permission: str):
    """Dependance FastAPI verifiant une permission metier."""

    def dependency(user: AuthUser | None = Depends(get_current_user)) -> AuthUser | None:
        if not auth_required():
            return user
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentification requise.",
            )
        if permission not in ROLE_PERMISSIONS.get(user.role, set()):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permission insuffisante : {permission}.",
            )
        return user

    return dependency
