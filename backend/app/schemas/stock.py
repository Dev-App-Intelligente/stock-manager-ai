"""Schémas Pydantic : état du stock (vue v_etat_stock)."""
from typing import Literal

from pydantic import BaseModel

EtatProduit = Literal["rupture", "critique", "a_commander", "surstock", "normal"]


class EtatStock(BaseModel):
    id: int
    reference: str
    designation: str
    categorie: str | None
    fournisseur: str | None
    stock_actuel: float
    stock_securite: float
    point_commande: float
    stock_max: float | None
    valeur_stock: float
    etat: EtatProduit


class ResumeStock(BaseModel):
    nb_produits: int
    valeur_totale: float
    nb_rupture: int
    nb_critique: int
    nb_a_commander: int
    nb_surstock: int
    nb_normal: int
