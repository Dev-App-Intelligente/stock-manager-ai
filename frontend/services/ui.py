"""Composants visuels partagés par les pages Streamlit."""

from pathlib import Path

import streamlit as st


STYLE_FILE = Path(__file__).resolve().parents[1] / "assets" / "style.css"

BRAND_MARK = """<svg viewBox="0 0 32 32" aria-hidden="true"><path d="M16 3 28 9.5v13L16 29 4 22.5v-13L16 3Z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><path d="m4.5 9.8 11.5 6.4 11.5-6.4M16 16.2V29M10 6.3l12 6.5" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/></svg>"""
NOTIFICATION_MARK = """<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M18 9a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>"""
REFRESH_MARK = """<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 7v5h-5M4 17v-5h5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/><path d="M5.6 9A7 7 0 0 1 18 6l2 6M4 12l2 6a7 7 0 0 0 12.4-3" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>"""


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
