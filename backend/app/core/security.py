"""Authentification légère : hachage bcrypt et jetons HMAC signés."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time

import bcrypt

SECRET_KEY = os.getenv("SECRET_KEY", "stock-manager-ai-dev-secret-change-me")
TOKEN_TTL_SECONDS = int(os.getenv("TOKEN_TTL_SECONDS", str(12 * 3600)))


class TokenError(ValueError):
    """Jeton absent, invalide ou expiré."""


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def create_token(user_id: int, email: str, role: str, *, ttl: int | None = None) -> str:
    payload = {
        "sub": user_id,
        "email": email,
        "role": role,
        "exp": int(time.time()) + (ttl or TOKEN_TTL_SECONDS),
    }
    body = _b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = hmac.new(SECRET_KEY.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_b64encode(signature)}"


def decode_token(token: str) -> dict:
    try:
        body, signature = token.split(".", 1)
        expected = hmac.new(
            SECRET_KEY.encode("utf-8"), body.encode("ascii"), hashlib.sha256
        ).digest()
        if not hmac.compare_digest(_b64decode(signature), expected):
            raise TokenError("Signature du jeton invalide.")
        payload = json.loads(_b64decode(body))
    except TokenError:
        raise
    except Exception as exc:  # noqa: BLE001 - tout jeton malformé est refusé
        raise TokenError("Jeton d'authentification invalide.") from exc
    if int(payload.get("exp", 0)) < int(time.time()):
        raise TokenError("Session expirée, reconnectez-vous.")
    return payload
