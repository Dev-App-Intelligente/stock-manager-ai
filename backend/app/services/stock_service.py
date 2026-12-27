"""Lecture de l'état du stock depuis la vue v_etat_stock (M1.6)."""
from sqlalchemy import text
from sqlalchemy.orm import Session


def etat_stock(
    db: Session,
    etat: str | None = None,
    categorie: str | None = None,
    fournisseur: str | None = None,
) -> list[dict]:
    sql = "SELECT * FROM v_etat_stock WHERE 1 = 1"
    params: dict = {}
    if etat:
        sql += " AND etat = :etat"
        params["etat"] = etat
    if categorie:
        sql += " AND categorie = :categorie"
        params["categorie"] = categorie
    if fournisseur:
        sql += " AND fournisseur = :fournisseur"
        params["fournisseur"] = fournisseur
    sql += " ORDER BY reference"
    return [dict(ligne) for ligne in db.execute(text(sql), params).mappings()]


def resume_stock(db: Session) -> dict:
    ligne = db.execute(text("""
        SELECT COUNT(*)                                   AS nb_produits,
               COALESCE(SUM(valeur_stock), 0)             AS valeur_totale,
               COUNT(*) FILTER (WHERE etat = 'rupture')     AS nb_rupture,
               COUNT(*) FILTER (WHERE etat = 'critique')    AS nb_critique,
               COUNT(*) FILTER (WHERE etat = 'a_commander') AS nb_a_commander,
               COUNT(*) FILTER (WHERE etat = 'surstock')    AS nb_surstock,
               COUNT(*) FILTER (WHERE etat = 'normal')      AS nb_normal
        FROM v_etat_stock
    """)).mappings().one()
    return dict(ligne)
