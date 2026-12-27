"""Mouvements de stock : historique filtré et enregistrement (F2, F3, F5)."""

from datetime import date, timedelta

import pandas as pd
import streamlit as st

from services.api_client import (
    ApiError,
    create_movement,
    get_movements,
    get_products,
)
from services.ui import (
    MOVEMENT_LABELS,
    apply_theme,
    can,
    current_user,
    ensure_authenticated,
    format_datetime,
    format_number,
    log_action,
    page_header,
    panel_title,
    render_sidebar,
    set_flash,
    show_flash,
)


st.set_page_config(page_title="Mouvements | Stock Manager AI", layout="wide")
apply_theme()
ensure_authenticated()
render_sidebar()
page_header(
    "Mouvements de stock",
    "Consultez l'historique des entrées, sorties, retours et ajustements, puis enregistrez de nouveaux mouvements.",
    "OPÉRATIONS DE STOCK",
)
show_flash()

try:
    products = get_products(all_pages=True)
except ApiError as exc:
    products = []
    st.warning(f"Liste des produits indisponible : {exc}")

product_by_id: dict[int, dict] = {}
for item in products:
    try:
        product_by_id[int(item.get("id"))] = item
    except (TypeError, ValueError):
        continue

MOVEMENT_TYPE_LABELS = {
    "entree": "Entrée",
    "sortie": "Sortie",
    "retour": "Retour",
    "ajustement": "Ajustement",
}
LABEL_TO_TYPE = {label: key for key, label in MOVEMENT_TYPE_LABELS.items()}

filter_cols = st.columns([1.5, 1, 1, 1])
product_filter_options = ["Tous les produits"] + [
    f"{item.get('reference')} — {item.get('designation')}" for item in products
]
product_filter_label_map = {
    f"{item.get('reference')} — {item.get('designation')}": int(item.get("id"))
    for item in products
}
filter_product_label = filter_cols[0].selectbox(
    "Produit", product_filter_options, key="mv_filter_product"
)
filter_type_label = filter_cols[1].selectbox(
    "Type", ["Tous les types"] + list(MOVEMENT_TYPE_LABELS.values()), key="mv_filter_type"
)
filter_cols[2].markdown("&nbsp;", unsafe_allow_html=True)
filter_period = filter_cols[3].checkbox("Filtrer par période", value=False, key="mv_filter_period")

date_debut = None
date_fin = None
if filter_period:
    period_cols = st.columns(2)
    start_date = period_cols[0].date_input(
        "Du", value=date.today() - timedelta(days=30), key="mv_filter_start"
    )
    end_date = period_cols[1].date_input("Au", value=date.today(), key="mv_filter_end")
    if start_date > end_date:
        st.warning("La date de début est postérieure à la date de fin : la période est inversée.")
        start_date, end_date = end_date, start_date
    date_debut = start_date.isoformat()
    date_fin = end_date.isoformat()

id_produit_filter = (
    product_filter_label_map.get(filter_product_label)
    if filter_product_label != "Tous les produits"
    else None
)
type_filter = LABEL_TO_TYPE.get(filter_type_label)

movements: list[dict] = []
movements_error = None
try:
    movements = get_movements(
        id_produit=id_produit_filter,
        type_mouvement=type_filter,
        date_debut=date_debut,
        date_fin=date_fin,
        limit=200,
    )
except ApiError as exc:
    movements_error = str(exc)

if movements_error:
    st.error(movements_error)

if movements:
    total_qty = sum(abs(float(item.get("quantite") or 0)) for item in movements)
    entries_qty = sum(
        float(item.get("quantite") or 0) for item in movements if item.get("type") in ("entree", "retour")
    )
    exits_qty = sum(float(item.get("quantite") or 0) for item in movements if item.get("type") == "sortie")
    kpis = st.columns(4)
    kpis[0].metric("Mouvements affichés", f"{len(movements):,}")
    kpis[1].metric("Entrées / retours", format_number(entries_qty, 1))
    kpis[2].metric("Sorties", format_number(exits_qty, 1))
    kpis[3].metric("Volume total", format_number(total_qty, 1))

    rows = []
    for item in movements:
        reference = item.get("reference_produit")
        if not reference:
            product = product_by_id.get(item.get("id_produit"))
            reference = product.get("reference") if product else item.get("id_produit")
        rows.append(
            {
                "ID": item.get("id"),
                "Date": format_datetime(item.get("date_mouvement")),
                "Référence": reference,
                "Type": MOVEMENT_LABELS.get(str(item.get("type")), item.get("type")),
                "Quantité": item.get("quantite"),
                "Commentaire": item.get("commentaire") or "",
            }
        )
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
elif not movements_error:
    st.info("Aucun mouvement ne correspond à ces filtres.")

st.divider()
st.markdown('<div class="page-eyebrow">NOUVEAU MOUVEMENT</div>', unsafe_allow_html=True)

if not can("manage_movements"):
    st.info("Votre rôle permet uniquement la consultation de l'historique des mouvements.")
    st.stop()

active_products = [item for item in products if not item.get("archive") and item.get("id") is not None]
if not active_products:
    st.info("Aucun produit actif disponible : créez d'abord un produit dans le catalogue.")
    st.stop()

product_form_map = {
    f"{item.get('reference')} — {item.get('designation')} (stock : {format_number(item.get('stock_actuel'))})": int(
        item.get("id")
    )
    for item in active_products
}

with st.container(border=True):
    panel_title(
        "Enregistrer un mouvement",
        "Le stock du produit est recalculé automatiquement par le backend M1.",
    )
    with st.form("create_movement_form"):
        row1 = st.columns([2, 1.2, 1, 1.2])
        movement_product_label = row1[0].selectbox(
            "Produit concerné", list(product_form_map), key="mv_create_product"
        )
        movement_type_label = row1[1].selectbox(
            "Type de mouvement",
            list(LABEL_TO_TYPE),
            key="mv_create_type",
        )
        quantity = row1[2].number_input(
            "Quantité",
            min_value=-1_000_000.0,
            value=1.0,
            step=1.0,
            help="Positive pour une entrée, une sortie ou un retour. Signée (+/-) pour un ajustement.",
            key="mv_create_qty",
        )
        movement_date = row1[3].date_input(
            "Date du mouvement",
            value=date.today(),
            max_value=date.today(),
            key="mv_create_date",
        )
        comment = st.text_input(
            "Commentaire",
            placeholder="Ex. réception fournisseur, vente comptoir, inventaire…",
            key="mv_create_comment",
        )
        submitted = st.form_submit_button("Enregistrer le mouvement", type="primary")

    if submitted:
        movement_type = LABEL_TO_TYPE[movement_type_label]
        if movement_type == "ajustement" and float(quantity) == 0:
            st.error("Un ajustement doit avoir une quantité différente de 0.")
        elif movement_type != "ajustement" and float(quantity) <= 0:
            st.error("La quantité doit être strictement positive pour une entrée, une sortie ou un retour.")
        else:
            product_id = product_form_map[movement_product_label]
            payload = {
                "id_produit": product_id,
                "type": movement_type,
                "quantite": float(quantity),
                "date_mouvement": f"{movement_date.isoformat()}T00:00:00",
                "commentaire": comment.strip() or None,
            }
            user = current_user()
            if user and user.get("id") is not None:
                payload["id_utilisateur"] = user["id"]
            try:
                created = create_movement(payload)
                reference = created.get("reference_produit") or product_by_id.get(product_id, {}).get("reference")
                stock_after = created.get("stock_produit_apres")
                if stock_after is not None:
                    message = (
                        f"Mouvement enregistré pour {reference}. "
                        f"Nouveau stock : {format_number(stock_after, 1)}."
                    )
                else:
                    message = f"Mouvement enregistré pour {reference}."
                log_action(
                    "ENREGISTREMENT_MOUVEMENT",
                    "mouvement",
                    id_entite=created.get("id"),
                    details={
                        "id_produit": product_id,
                        "type": movement_type,
                        "quantite": float(quantity),
                    },
                )
                set_flash(message)
                st.rerun()
            except ApiError as exc:
                st.error(str(exc))
