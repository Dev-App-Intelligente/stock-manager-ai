"""Modèles SQLAlchemy du module M1 (correspondent aux tables de 01_schema.sql)."""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


class Utilisateur(Base):
    __tablename__ = "utilisateurs"

    id: Mapped[int] = mapped_column(primary_key=True)
    nom: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(150), unique=True)
    mot_de_passe_hache: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(30))
    actif: Mapped[bool] = mapped_column(Boolean, default=True)
    date_creation: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class JournalAction(Base):
    __tablename__ = "journal_actions"

    id: Mapped[int] = mapped_column(primary_key=True)
    id_utilisateur: Mapped[int | None] = mapped_column(ForeignKey("utilisateurs.id"))
    action: Mapped[str] = mapped_column(String(50))
    entite: Mapped[str] = mapped_column(String(50))
    id_entite: Mapped[int | None] = mapped_column(Integer)
    details: Mapped[dict | None] = mapped_column(JSONB)
    date_action: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Categorie(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    nom: Mapped[str] = mapped_column(String(100), unique=True)
    description: Mapped[str | None] = mapped_column(Text)


class Fournisseur(Base):
    __tablename__ = "fournisseurs"

    id: Mapped[int] = mapped_column(primary_key=True)
    nom: Mapped[str] = mapped_column(String(150), unique=True)
    contact: Mapped[str | None] = mapped_column(String(150))
    email: Mapped[str | None] = mapped_column(String(150))
    telephone: Mapped[str | None] = mapped_column(String(30))
    delai_moyen: Mapped[int] = mapped_column(Integer, default=7)
    actif: Mapped[bool] = mapped_column(Boolean, default=True)


class Produit(Base):
    __tablename__ = "produits"

    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(50), unique=True)
    designation: Mapped[str] = mapped_column(String(200))
    id_categorie: Mapped[int | None] = mapped_column(ForeignKey("categories.id"))
    id_fournisseur: Mapped[int | None] = mapped_column(ForeignKey("fournisseurs.id"))
    prix_unitaire: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    unite: Mapped[str] = mapped_column(String(20), default="unite")
    delai_livraison: Mapped[int] = mapped_column(Integer, default=7)
    # stock_actuel n'est jamais modifié directement : le trigger trg_maj_stock le met à jour
    stock_actuel: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    stock_securite: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    point_commande: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    stock_max: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    seuils_manuels: Mapped[bool] = mapped_column(Boolean, default=False)
    archive: Mapped[bool] = mapped_column(Boolean, default=False)
    date_creation: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    date_modification: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    categorie: Mapped[Categorie | None] = relationship(lazy="joined")
    fournisseur: Mapped[Fournisseur | None] = relationship(lazy="joined")

    @property
    def nom_categorie(self) -> str | None:
        return self.categorie.nom if self.categorie else None

    @property
    def nom_fournisseur(self) -> str | None:
        return self.fournisseur.nom if self.fournisseur else None


class Mouvement(Base):
    __tablename__ = "mouvements"

    id: Mapped[int] = mapped_column(primary_key=True)
    id_produit: Mapped[int] = mapped_column(ForeignKey("produits.id"))
    type: Mapped[str] = mapped_column(String(20))
    quantite: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    date_mouvement: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    commentaire: Mapped[str | None] = mapped_column(Text)
    id_utilisateur: Mapped[int | None] = mapped_column(Integer)  # clé étrangère gérée par PostgreSQL

    produit: Mapped[Produit] = relationship(lazy="joined")

    @property
    def reference_produit(self) -> str | None:
        return self.produit.reference if self.produit else None
