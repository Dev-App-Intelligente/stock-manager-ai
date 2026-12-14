"""Helpers de mise en forme (messages en francais, exports CSV)."""

from __future__ import annotations

from datetime import date


def fmt_number(value: float | int | None, decimals: int = 0) -> str:
    """Format francais : espace insecable pour les milliers, virgule decimale."""
    if value is None:
        return "-"
    formatted = f"{value:,.{decimals}f}"
    return formatted.replace(",", "\u202f").replace(".", ",")


def fmt_money(value: float | None, currency: str = "MAD") -> str:
    if value is None:
        return "-"
    return f"{fmt_number(value, 2)} {currency}"


def fmt_days(value: float | None) -> str:
    if value is None:
        return "illimitee (aucune demande)"
    return f"{fmt_number(value, 1)} jour(s)"


def fmt_date(value: date | None) -> str:
    return value.strftime("%d/%m/%Y") if value else "-"
