"""Adaptateur PostgreSQL/SQLAlchemy pour le moteur M4 (Stock Intelligence).

Le module M4 ne dépend que du protocole ``DataRepository``. Cette
implémentation lit les tables M1 (``produits``, ``mouvements``) et les
prévisions M3 persistées dans ``previsions``. L'identifiant produit exposé à
M4 est la référence M1/M2 (``produits.reference``), conformément à la
convention d'intégration M5.
"""

from __future__ import annotations

from datetime import datetime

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
        """Mouvements M1 projetés vers le contrat M4.

        Sélection ciblée des colonnes utiles pour éviter de charger l'objet
        ORM complet (et ses relations) pour chaque ligne.
        """
        with self._session_factory() as session:
            requete = (
                select(
                    Mouvement.id,
                    Mouvement.type,
                    Mouvement.quantite,
                    Mouvement.date_mouvement,
                    Mouvement.commentaire,
                    Produit.reference,
                )
                .join(Produit, Mouvement.id_produit == Produit.id)
                .order_by(Mouvement.date_mouvement, Mouvement.id)
            )
            if product_id is not None:
                requete = requete.where(Produit.reference == product_id)

            result: list[Movement] = []
            for row in session.execute(requete):
                movement_type = _MOVEMENT_TYPES.get(str(row.type).lower())
                if movement_type is None:
                    continue
                date_mouvement = row.date_mouvement
                if isinstance(date_mouvement, datetime):
                    date_mouvement = date_mouvement.date()
                result.append(
                    Movement(
                        id=str(row.id),
                        product_id=row.reference,
                        type=movement_type,
                        quantity=float(row.quantite),
                        date=date_mouvement,
                        comment=row.commentaire,
                    )
                )
            return result

    def forecasts(self, product_id: str | None = None) -> list[ForecastPoint]:
        """Dernières prévisions M3 par produit, projetées vers le contrat M4."""
        with self._session_factory() as session:
            latest_query = select(func.max(Prevision.date_calcul))
            if product_id is not None:
                latest_query = latest_query.join(
                    Produit, Prevision.id_produit == Produit.id
                ).where(Produit.reference == product_id)
            latest = session.scalar(latest_query)
            if latest is None:
                return []

            requete = (
                select(
                    Produit.reference,
                    Prevision.date_prevue,
                    Prevision.quantite_prevue,
                    Prevision.borne_inf,
                    Prevision.borne_sup,
                    Prevision.modele,
                )
                .join(Produit, Prevision.id_produit == Produit.id)
                .where(Prevision.date_calcul == latest)
                .order_by(Prevision.date_prevue)
            )
            if product_id is not None:
                requete = requete.where(Produit.reference == product_id)

            return [
                ForecastPoint(
                    product_id=row.reference,
                    date=row.date_prevue,
                    quantity=float(row.quantite_prevue),
                    lower=float(row.borne_inf) if row.borne_inf is not None else None,
                    upper=float(row.borne_sup) if row.borne_sup is not None else None,
                    model=row.modele,
                )
                for row in session.execute(requete)
            ]
