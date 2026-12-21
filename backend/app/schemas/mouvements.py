"""Schémas Pydantic : mouvements de stock (F2, F3)."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

TypeMouvement = Literal["entree", "sortie", "retour", "ajustement"]


class MouvementCreate(BaseModel):
    id_produit: int
    type: TypeMouvement
    quantite: float = Field(description="Positive pour entree/sortie/retour ; signée (+/-) pour un ajustement")
    date_mouvement: datetime | None = Field(None, description="Par défaut : maintenant")
    commentaire: str | None = None
    id_utilisateur: int | None = None

    @field_validator("date_mouvement")
    @classmethod
    def date_sans_fuseau(cls, valeur: datetime | None):
        # La colonne est un TIMESTAMP sans fuseau : on convertit en heure locale du serveur
        if valeur is not None and valeur.tzinfo is not None:
            valeur = valeur.astimezone().replace(tzinfo=None)
        if valeur is not None and valeur > datetime.now():
            raise ValueError("La date du mouvement ne peut pas être dans le futur.")
        return valeur

    @model_validator(mode="after")
    def verifier_quantite(self):
        if self.type == "ajustement":
            if self.quantite == 0:
                raise ValueError("Un ajustement doit avoir une quantité différente de 0.")
        elif self.quantite <= 0:
            raise ValueError("La quantité doit être strictement positive pour une entrée, une sortie ou un retour.")
        return self


class MouvementRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    id_produit: int
    reference_produit: str | None = None
    type: TypeMouvement
    quantite: float
    date_mouvement: datetime
    commentaire: str | None = None
    id_utilisateur: int | None = None


class MouvementCree(MouvementRead):
    """Réponse après l'enregistrement : on renvoie aussi le nouveau stock du produit."""
    stock_produit_apres: float
