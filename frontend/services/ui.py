"""Composants visuels, sécurité et helpers partagés par les pages Streamlit."""

from __future__ import annotations

import os
from datetime import date, datetime
from pathlib import Path
from typing import Any

import streamlit as st

from services import api_client
from services.api_client import ApiError

STYLE_FILE = Path(__file__).resolve().parents[1] / "assets" / "style.css"

BRAND_MARK = """<svg viewBox="0 0 32 32" aria-hidden="true"><path d="M16 3 28 9.5v13L16 29 4 22.5v-13L16 3Z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><path d="m4.5 9.8 11.5 6.4 11.5-6.4M16 16.2V29M10 6.3l12 6.5" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/></svg>"""
NOTIFICATION_MARK = """<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M18 9a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>"""
REFRESH_MARK = """<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 7v5h-5M4 17v-5h5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/><path d="M5.6 9A7 7 0 0 1 18 6l2 6M4 12l2 6a7 7 0 0 0 12.4-3" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>"""

# ---------------------------------------------------------------------------
# Libellés métier partagés
# ---------------------------------------------------------------------------
STATE_LABELS = {
    "rupture": "Rupture",
    "critique": "Critique",
    "a_commander": "À commander",
    "surstock": "Surstock",
    "normal": "Normal",
}
STATE_COLORS = {
    "Rupture": "#d94f45",
    "Critique": "#ef9b42",
    "À commander": "#e7bd54",
    "Surstock": "#8e78c8",
    "Normal": "#35a987",
}
MOVEMENT_LABELS = {
    "entree": "Entrée",
    "sortie": "Sortie",
    "retour": "Retour",
    "ajustement": "Ajustement",
}
LEVEL_LABELS = {
    "CRITIQUE": "Critique",
    "AVERTISSEMENT": "Avertissement",
    "INFORMATION": "Information",
}
ALERT_STATUS_LABELS = {
    "NOUVELLE": "Nouvelle",
    "VUE": "Vue",
    "TRAITEE": "Traitée",
    "IGNOREE": "Ignorée",
    "RESOLUE": "Résolue",
}
ALERT_TYPE_LABELS = {
    "RUPTURE": "Rupture",
    "RISQUE_RUPTURE": "Risque de rupture",
    "SOUS_SEUIL": "Sous seuil",
    "SURSTOCK": "Surstock",
}
M4_STATUS_LABELS = {
    "OK": "Normal",
    "SOUS_SEUIL": "Sous seuil",
    "RISQUE_RUPTURE": "Risque de rupture",
    "RUPTURE": "Rupture",
    "SURSTOCK": "Surstock",
}
RECOMMENDATION_STATUS_LABELS = {
    "PROPOSEE": "Proposée",
    "VALIDEE": "Validée",
    "MODIFIEE": "Modifiée",
    "REJETEE": "Rejetée",
    "EXPIREE": "Expirée",
}
URGENCY_LABELS = {
    "IMMEDIATE": "Immédiate",
    "CETTE_SEMAINE": "Cette semaine",
    "PLANIFIEE": "Planifiée",
}
ROLE_LABELS = {
    "admin": "Administrateur",
    "gestionnaire_stock": "Gestionnaire de stock",
    "responsable_achats": "Responsable achats",
    "direction": "Direction",
}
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

AUTH_ROLES = list(ROLE_LABELS)


def _truthy_env(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "oui", "yes", "on"}


# ---------------------------------------------------------------------------
# Icônes et thème
# ---------------------------------------------------------------------------
def brand_lockup() -> str:
    """Retourne le logo vectoriel et le nom de l'application."""
    return (
        '<div class="brand-lockup"><span class="brand-symbol">'
        f"{BRAND_MARK}</span><span>Stock Manager AI</span></div>"
    )


def notification_icon() -> str:
    """Retourne l'icône vectorielle de notification."""
    return f'<span class="notification-icon">{NOTIFICATION_MARK}</span>'


def refresh_icon() -> str:
    """Retourne une icône vectorielle d'actualisation."""
    return f'<span class="refresh-icon">{REFRESH_MARK}</span>'


def apply_theme() -> None:
    """Charge les styles globaux de l'application."""
    css = STYLE_FILE.read_text(encoding="utf-8")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def page_header(title: str, subtitle: str, eyebrow: str = "STOCK MANAGER AI") -> None:
    """Affiche un en-tête cohérent sur chaque écran."""
    st.markdown(
        f"""
        <div class="page-hero">
          <div class="page-eyebrow">{eyebrow}</div>
          <h1 class="page-title">{title}</h1>
          <div class="page-subtitle">{subtitle}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def panel_title(title: str, subtitle: str = "") -> None:
    """Affiche un titre de panneau avec sous-titre optionnel."""
    html = f'<div class="panel-title">{title}</div>'
    if subtitle:
        html += f'<div class="panel-subtitle">{subtitle}</div>'
    st.markdown(html, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Formatage
# ---------------------------------------------------------------------------
def as_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def format_number(value: Any, digits: int = 0) -> str:
    number = as_float(value)
    if digits <= 0:
        return f"{number:,.0f}".replace(",", " ")
    return f"{number:,.{digits}f}".replace(",", " ")


def format_money(value: Any, currency: str = "") -> str:
    text = f"{as_float(value):,.2f}".replace(",", " ")
    return f"{text} {currency}".strip()


def format_percent(value: Any, digits: int = 1, ratio: bool = False) -> str:
    number = as_float(value)
    if ratio:
        number *= 100
    return f"{number:,.{digits}f} %".replace(",", " ")


def format_date(value: Any) -> str:
    """Formate une date ISO ou datetime en JJ/MM/AAAA."""
    if value is None or value == "":
        return ""
    if isinstance(value, (date, datetime)):
        return value.strftime("%d/%m/%Y")
    text = str(value)
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).strftime("%d/%m/%Y")
    except ValueError:
        try:
            return date.fromisoformat(text[:10]).strftime("%d/%m/%Y")
        except ValueError:
            return text


def format_datetime(value: Any) -> str:
    """Formate un datetime ISO en JJ/MM/AAAA HH:MM."""
    if value is None or value == "":
        return ""
    text = str(value)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text
    return parsed.strftime("%d/%m/%Y %H:%M")


def label_for(mapping: dict[str, str], value: Any) -> str:
    if value is None:
        return ""
    return mapping.get(str(value), str(value))


def options_with_labels(
    values: list[str], labels: dict[str, str]
) -> dict[str, str | None]:
    """Construit un mapping libellé -> valeur pour les filtres."""
    return {labels.get(value, value): value for value in values}


# ---------------------------------------------------------------------------
# Authentification et rôles (F27)
# ---------------------------------------------------------------------------
def auth_required() -> bool:
    """Authentification obligatoire par défaut (désactivable via STOCK_REQUIRE_AUTH=false)."""
    value = os.getenv("STOCK_REQUIRE_AUTH")
    if value is None or not value.strip():
        return True
    return value.strip().lower() in {"1", "true", "oui", "yes", "on"}


def current_user() -> dict[str, Any] | None:
    user = st.session_state.get("auth_user")
    return user if isinstance(user, dict) else None


def auth_token() -> str | None:
    token = st.session_state.get("auth_token")
    return str(token) if token else None


def sync_auth_token() -> None:
    """Réapplique le jeton de session au client HTTP."""
    api_client.set_auth_token(auth_token() if auth_required() else None)


def logout() -> None:
    st.session_state.pop("auth_token", None)
    st.session_state.pop("auth_user", None)
    api_client.set_auth_token(None)


def can(permission: str) -> bool:
    """Vérifie une permission. Sans authentification obligatoire, tout est permis."""
    if not auth_required():
        return True
    user = current_user()
    if not user:
        return False
    role = str(user.get("role", ""))
    return permission in ROLE_PERMISSIONS.get(role, set())


def _render_login_form() -> None:
    left, center, right = st.columns([1, 1.2, 1])
    with center:
        st.markdown(
            f'<div class="login-brand">{brand_lockup()}</div>',
            unsafe_allow_html=True,
        )
        st.markdown("### Connexion")
        st.caption("Accédez à la plateforme avec votre compte utilisateur.")
        with st.form("login_form"):
            email = st.text_input("Email", placeholder="nom@entreprise.com", key="login_email")
            password = st.text_input("Mot de passe", type="password", key="login_password")
            submitted = st.form_submit_button("Se connecter", type="primary", width="stretch")
        if submitted:
            if not email.strip() or not password:
                st.warning("Saisissez votre email et votre mot de passe.")
            else:
                try:
                    response = api_client.login(email.strip(), password)
                    st.session_state["auth_token"] = response.get("access_token")
                    st.session_state["auth_user"] = response.get("user")
                    api_client.set_auth_token(response.get("access_token"))
                    st.rerun()
                except ApiError as exc:
                    st.error(str(exc))


def ensure_authenticated() -> None:
    """Exige une session authentifiée sauf si STOCK_REQUIRE_AUTH=false.

    Les comptes sont créés dans PostgreSQL (bootstrap admin ou administration) :
    aucun compte ni mot de passe par défaut n'est fourni par l'application.
    """
    if not auth_required():
        api_client.set_auth_token(None)
        return

    token = auth_token()
    user = current_user()
    if token and not user:
        api_client.set_auth_token(token)
        try:
            user = api_client.get_me(token)
            st.session_state["auth_user"] = user
        except ApiError:
            logout()
            token = None
    if not token or not user:
        _render_login_form()
        st.stop()

    api_client.set_auth_token(token)


def render_sidebar() -> None:
    """Pied de barre latérale commun : marque, utilisateur et déconnexion."""
    user = current_user()
    with st.sidebar:
        st.markdown(brand_lockup(), unsafe_allow_html=True)
        st.caption("Gestion intelligente des stocks")
        st.divider()
        if user:
            name = str(user.get("nom") or "Utilisateur")
            role = ROLE_LABELS.get(str(user.get("role")), str(user.get("role") or ""))
            initials = "".join(part[0] for part in name.split()[:2]).upper() or "U"
            st.markdown(
                f'<div class="sidebar-user"><span class="profile-avatar">{initials}</span>'
                f"<span><strong>{name}</strong><br><small>{role}</small></span></div>",
                unsafe_allow_html=True,
            )
        else:
            st.caption("Accès local (authentification désactivée)")
        if auth_required() or user:
            if user and st.button("Se déconnecter", key="sidebar_logout", width="stretch"):
                logout()
                st.rerun()


# ---------------------------------------------------------------------------
# Actions différées et journalisation
# ---------------------------------------------------------------------------
def set_flash(message: str, kind: str = "success") -> None:
    """Mémorise un message à afficher après un rechargement."""
    st.session_state["_flash"] = (kind, message)


def show_flash() -> None:
    """Affiche puis efface le message différé."""
    flash = st.session_state.pop("_flash", None)
    if not flash:
        return
    kind, message = flash
    if kind == "success":
        st.success(message)
    elif kind == "warning":
        st.warning(message)
    elif kind == "error":
        st.error(message)
    else:
        st.info(message)


def log_action(
    action: str,
    entite: str,
    *,
    id_entite: int | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Journalise une action utilisateur sans faire échouer l'opération métier."""
    user = current_user()
    id_utilisateur = user.get("id") if isinstance(user, dict) else None
    try:
        api_client.log_action(
            action,
            entite,
            id_entite=id_entite,
            details=details or {},
            id_utilisateur=id_utilisateur,
        )
    except ApiError:
        # Le journal est un service secondaire : une indisponibilité ne doit
        # jamais annuler une action déjà enregistrée côté métier.
        pass
