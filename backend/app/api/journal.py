"""Journalisation des actions importantes (F28)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import TokenError, decode_token
from app.database.session import get_db
from app.models.inventory import JournalAction, Utilisateur
from app.schemas.auth import JournalCreate, JournalRead

router = APIRouter(prefix="/journal", tags=["Journal d'activité"])


@router.get("", response_model=list[JournalRead])
def lister(
    action: str | None = Query(None),
    entite: str | None = Query(None),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    requete = select(JournalAction).order_by(JournalAction.date_action.desc(), JournalAction.id.desc())
    if action:
        requete = requete.where(JournalAction.action == action)
    if entite:
        requete = requete.where(JournalAction.entite == entite)
    lignes = list(db.scalars(requete.limit(limit).offset(offset)))
    utilisateurs = {u.id: u.nom for u in db.scalars(select(Utilisateur))}
    return [
        JournalRead(
            id=ligne.id,
            id_utilisateur=ligne.id_utilisateur,
            utilisateur_nom=utilisateurs.get(ligne.id_utilisateur),
            action=ligne.action,
            entite=ligne.entite,
            id_entite=ligne.id_entite,
            details=ligne.details,
            date_action=ligne.date_action,
        )
        for ligne in lignes
    ]


@router.post("", response_model=JournalRead, status_code=status.HTTP_201_CREATED)
def enregistrer(
    donnees: JournalCreate,
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    id_utilisateur = donnees.id_utilisateur
    if authorization and authorization.lower().startswith("bearer "):
        try:
            id_utilisateur = int(decode_token(authorization.split(" ", 1)[1].strip())["sub"])
        except (TokenError, KeyError, ValueError):
            pass
    ligne = JournalAction(
        id_utilisateur=id_utilisateur,
        action=donnees.action,
        entite=donnees.entite,
        id_entite=donnees.id_entite,
        details=donnees.details,
    )
    db.add(ligne)
    db.commit()
    db.refresh(ligne)
    nom = None
    if ligne.id_utilisateur:
        utilisateur = db.get(Utilisateur, ligne.id_utilisateur)
        nom = utilisateur.nom if utilisateur else None
    return JournalRead(
        id=ligne.id,
        id_utilisateur=ligne.id_utilisateur,
        utilisateur_nom=nom,
        action=ligne.action,
        entite=ligne.entite,
        id_entite=ligne.id_entite,
        details=ligne.details,
        date_action=ligne.date_action,
    )
