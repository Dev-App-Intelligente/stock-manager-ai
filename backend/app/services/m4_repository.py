"""Adaptateur PostgreSQL/SQLAlchemy pour le moteur M4 (Stock Intelligence).

Le module M4 ne dépend que du protocole ``DataRepository``. Cette
implémentation lit les tables M1 (``produits``, ``mouvements``) et les
prévisions M3 persistées dans ``previsions``. L'identifiant produit exposé à
M4 est la référence M1/M2 (``produits.reference``), conformément à la
convention d'intégration M5.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.models.inventory import Mouvement, Prevision, Produit
from inventory_intelligence.schemas import ForecastPoint, Movement, MovementType, Product

_MOVEMENT_TYPES = {
    "entree": MovementType.ENTREE,
    "sortie": MovementType.SORTIE,
    "retour": MovementType.RETOUR,
    "ajustement": MovementType.AJUSTEMENT,
}


class SqlAlchemyM4Repository:
    """Implémentation PostgreSQL du ``DataRepository`` consommé par M4."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    # ------------------------------------------------------------------
    # Mapping M1 -> M4
    # ------------------------------------------------------------------
    @staticmethod
    def _to_product(produit: Produit) -> Product:
        return Product(
            id=produit.reference,
            reference=produit.reference,
            designation=produit.designation,
            category=produit.nom_categorie or "NON_CLASSE",
            supplier_id=str(produit.id_fournisseur) if produit.id_fournisseur is not None else None,
            supplier_name=produit.nom_fournisseur,
            unit_price=float(produit.prix_unitaire or 0),
            lead_time_days=int(produit.delai_livraison or 0),
            current_stock=float(produit.stock_actuel or 0),
            max_stock=float(produit.stock_max) if produit.stock_max is not None else None,
            active=not produit.archive,
        )

    @staticmethod
    def _to_movement(mouvement: Mouvement) -> Movement | None:
        movement_type = _MOVEMENT_TYPES.get(str(mouvement.type).lower())
        if movement_type is None:
            return None
        return Movement(
            id=str(mouvement.id),
            product_id=mouvement.produit.reference,
            type=movement_type,
            quantity=float(mouvement.quantite),
            date=mouvement.date_mouvement.date()
            if hasattr(mouvement.date_mouvement, "date")
            else mouvement.date_mouvement,
            comment=mouvement.commentaire,
        )

    # ------------------------------------------------------------------
    # Contrat DataRepository
    # ------------------------------------------------------------------
    def products(self) -> list[Product]:
        with self._session_factory() as session:
            produits = session.scalars(select(Produit).order_by(Produit.id)).all()
            return [self._to_product(p) for p in produits]

    def products_by_id(self) -> dict[str, Product]:
        return {product.id: product for product in self.products()}

    def product(self, product_id: str) -> Product | None:
        with self._session_factory() as session:
            produit = session.scalar(select(Produit).where(Produit.reference == product_id))
            return self._to_product(produit) if produit is not None else None

    def movements(self, product_id: str | None = None) -> list[Movement]:
        with self._session_factory() as session:
            requete = (
                select(Mouvement)
                .join(Produit, Mouvement.id_produit == Produit.id)
                .order_by(Mouvement.date_mouvement, Mouvement.id)
            )
            if product_id is not None:
                requete = requete.where(Produit.reference == product_id)
            mouvements = session.scalars(requete).all()
            result: list[Movement] = []
            for mouvement in mouvements:
                mapped = self._to_movement(mouvement)
                if mapped is not None:
                    result.append(mapped)
            return result

    def forecasts(self, product_id: str | None = None) -> list[ForecastPoint]:
        with self._session_factory() as session:
            base = select(Prevision).join(Produit, Prevision.id_produit == Produit.id)
            if product_id is not None:
                base = base.where(Produit.reference == product_id)
            latest_query = select(func.max(Prevision.date_calcul))
            if product_id is not None:
                latest_query = latest_query.join(
                    Produit, Prevision.id_produit == Produit.id
                ).where(Produit.reference == product_id)
            latest = session.scalar(latest_query)
            if latest is None:
                return []
            rows = session.scalars(
                base.where(Prevision.date_calcul == latest).order_by(Prevision.date_prevue)
            ).all()
            return [
                ForecastPoint(
                    product_id=row.produit.reference,
                    date=row.date_prevue,
                    quantity=float(row.quantite_prevue),
                    lower=float(row.borne_inf) if row.borne_inf is not None else None,
                    upper=float(row.borne_sup) if row.borne_sup is not None else None,
                    model=row.modele,
                )
                for row in rows
            ]


# Réexport pratique pour les tests
__all__ = ["SqlAlchemyM4Repository", "date"]
