"""Exceptions metier du module (mappees en codes HTTP par l'API)."""

from __future__ import annotations


class StockIntelligenceError(Exception):
    """Erreur de base du module M4."""


class NotFoundError(StockIntelligenceError):
    """Ressource inexistante (produit, alerte, recommandation)."""


class InvalidTransitionError(StockIntelligenceError):
    """Transition de statut interdite (ex. rejeter une proposition deja validee)."""
