"""M2.3 : nettoyage des transactions Online Retail II.

Entrée : DataFrame issu de `ingestion.load_raw`.
Sortie : (DataFrame propre, rapport des lignes supprimées à chaque règle).

Règles (dans l'ordre) :
 1. doublons exacts supprimés
 2. codes qui ne sont pas des produits supprimés (POST, DOT, M, BANK CHARGES,
    ADJUST, AMAZONFEE, GIFT_*, TEST*, DCGS*...). Un vrai produit = 5 chiffres
    suivis de 0 à 2 lettres (ex. 85048, 79323P).
 3. prix <= 0 supprimés (ajustements / casse, sans valeur commerciale)
 4. désignation unique par référence (la plus fréquente) ; en majuscules ;
    doublons créés par cette harmonisation supprimés
 5. type de mouvement : facture "C..." -> retour, sinon vente -> sortie ;
    la quantité devient toujours positive (le signe est porté par `type`)
 6. quantités extrêmes : conservées mais marquées (est_aberrant) ;
    seuil = 99,9e percentile des quantités de vente
 7. id_client retiré (anonymisation, inutile pour la demande)
"""
import pandas as pd

PRODUCT_CODE = r"^\d{5}[A-Za-z]{0,2}$"
OUTLIER_QUANTILE = 0.999


def clean(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    report = [("lignes au départ", len(df), 0)]
    out = df.copy()

    def step(label, new):
        report.append((label, len(new), len(out) - len(new)))
        return new

    out = step("doublons exacts supprimés", out.drop_duplicates())

    is_product = out["reference"].str.match(PRODUCT_CODE)
    out = step("codes non produits supprimés", out[is_product])

    out = step("prix <= 0 supprimés", out[out["prix_unitaire"] > 0])

    # désignation canonique : la plus fréquente par référence
    desc = out.dropna(subset=["designation"]).copy()
    desc["designation"] = desc["designation"].str.strip().str.upper()
    canon = desc.groupby("reference")["designation"].agg(lambda s: s.value_counts().index[0])
    out["designation"] = out["reference"].map(canon)
    out = step("références sans aucune désignation supprimées", out.dropna(subset=["designation"]))
    # après harmonisation des désignations, certaines lignes deviennent des doublons exacts
    out = step("doublons après harmonisation supprimés", out.drop_duplicates())

    out["type"] = out["facture"].str.startswith("C").map({True: "retour", False: "sortie"})
    # Cohérence signe / type de facture : dans Online Retail II un avoir (C...)
    # porte une quantité NÉGATIVE et une vente une quantité positive. Une
    # quantité nulle est éliminée, et les lignes dont le signe contredit le
    # type (ajustement/cancellation sans avoir) sont supprimées puisqu'elles
    # gonfleraient la demande.
    signe = out["quantite"].map(lambda v: (v > 0) - (v < 0))
    coherent = ((out["type"] == "retour") & (signe < 0)) | (
        (out["type"] == "sortie") & (signe > 0)
    )
    out = step("quantités incohérentes avec la facture supprimées", out[coherent])
    out["quantite"] = out["quantite"].abs()
    out = step("quantités nulles supprimées", out[out["quantite"] > 0])

    ventes = out.loc[out["type"] == "sortie", "quantite"]
    seuil = ventes.quantile(OUTLIER_QUANTILE)
    out["est_aberrant"] = out["quantite"] > seuil

    out = out.drop(columns=["id_client"])
    out = out[["facture", "reference", "designation", "type", "quantite",
               "date", "prix_unitaire", "pays", "est_aberrant"]].reset_index(drop=True)

    rep = pd.DataFrame(report, columns=["etape", "lignes_restantes", "lignes_supprimees"])
    rep.attrs["seuil_aberrant"] = float(seuil)
    return out, rep
