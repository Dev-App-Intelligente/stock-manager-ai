"""Catalogue produits : consultation, création, modification et archivage (F1)."""

import pandas as pd
import streamlit as st

from services.api_client import (
    ApiError,
    archive_product,
    create_product,
    get_categories,
    get_products,
    get_suppliers,
    restore_product,
    update_product,
)
from services.ui import (
    apply_theme,
    as_float,
    can,
    ensure_authenticated,
    format_money,
    format_number,
    log_action,
    page_header,
    panel_title,
    render_sidebar,
    set_flash,
    show_flash,
)


st.set_page_config(page_title="Produits | Stock Manager AI", layout="wide")
apply_theme()
ensure_authenticated()
render_sidebar()
page_header(
    "Catalogue produits",
    "Recherchez, créez, modifiez ou archivez les références du catalogue.",
    "GESTION DE STOCK",
)
show_flash()

categories: list[dict] = []
suppliers: list[dict] = []
try:
    categories = get_categories()
except ApiError:
    categories = []
try:
    suppliers = get_suppliers()
except ApiError:
    suppliers = []

category_choices: list[tuple[str, int | None]] = [("Toutes les catégories", None)] + [
    (str(item.get("nom", item.get("id"))), item.get("id")) for item in categories
]
supplier_choices: list[tuple[str, int | None]] = [("Tous les fournisseurs", None)] + [
    (str(item.get("nom", item.get("id"))), item.get("id")) for item in suppliers
]

filter_row = st.columns([1.6, 1, 1, 1])
search = filter_row[0].text_input("Recherche", placeholder="Référence ou désignation")
category_label = filter_row[1].selectbox(
    "Catégorie", [label for label, _ in category_choices], key="products_filter_category"
)
supplier_label = filter_row[2].selectbox(
    "Fournisseur", [label for label, _ in supplier_choices], key="products_filter_supplier"
)
include_archived = filter_row[3].checkbox("Inclure les archives", value=False, key="products_include_archived")

selected_category_id = dict(category_choices)[category_label]
selected_supplier_id = dict(supplier_choices)[supplier_label]

try:
    products = get_products(
        recherche=search.strip() or None,
        id_categorie=selected_category_id,
        id_fournisseur=selected_supplier_id,
        inclure_archives=include_archived,
        all_pages=True,
    )
except ApiError as exc:
    st.error(str(exc))
    st.stop()

if products:
    product_df = pd.DataFrame(products)
    active_count = int(sum(1 for item in products if not item.get("archive")))
    archived_count = len(products) - active_count
    stock_value = sum(
        as_float(item.get("stock_actuel")) * as_float(item.get("prix_unitaire")) for item in products
    )
    metrics = st.columns(4)
    metrics[0].metric("Produits affichés", f"{len(products):,}")
    metrics[1].metric("Produits actifs", f"{active_count:,}")
    metrics[2].metric("Produits archivés", f"{archived_count:,}")
    metrics[3].metric("Valeur du stock affiché", format_money(stock_value, "MAD"))

    st.caption(f"{len(products)} produit(s) affiché(s)")
    column_config = {}
    labels = {
        "id": "ID",
        "reference": "Référence",
        "designation": "Désignation",
        "nom_categorie": "Catégorie",
        "nom_fournisseur": "Fournisseur",
        "prix_unitaire": "Prix unitaire",
        "unite": "Unité",
        "delai_livraison": "Délai (j)",
        "stock_actuel": "Stock actuel",
        "stock_securite": "Stock sécurité",
        "point_commande": "Point de commande",
        "stock_max": "Stock max",
        "seuils_manuels": "Seuils manuels",
        "archive": "Archivé",
    }
    for key, label in labels.items():
        if key in product_df.columns:
            column_config[key] = label
    st.dataframe(product_df, width="stretch", hide_index=True, column_config=column_config)
else:
    st.info("Aucun produit ne correspond à cette recherche.")

if not can("manage_products"):
    st.info("Votre rôle permet uniquement la consultation du catalogue.")
    st.stop()

st.divider()
st.markdown('<div class="page-eyebrow">GESTION DU CATALOGUE</div>', unsafe_allow_html=True)

create_tab, edit_tab, archive_tab = st.tabs(
    ["Créer un produit", "Modifier un produit", "Archiver / restaurer"]
)

category_form_choices: list[tuple[str, int | None]] = [("Aucune", None)] + [
    (str(item.get("nom", item.get("id"))), item.get("id")) for item in categories
]
supplier_form_choices: list[tuple[str, int | None]] = [("Aucun", None)] + [
    (str(item.get("nom", item.get("id"))), item.get("id")) for item in suppliers
]


def _choice_index(choices: list[tuple[str, int | None]], target: int | None) -> int:
    for index, (_, value) in enumerate(choices):
        if value == target:
            return index
    return 0


with create_tab:
    with st.form("create_product_form"):
        panel_title(
            "Nouveau produit",
            "Le stock initial s'enregistre ensuite via un mouvement d'entrée (page Mouvements).",
        )
        row1 = st.columns(2)
        new_reference = row1[0].text_input("Référence", key="create_reference")
        new_designation = row1[1].text_input("Désignation", key="create_designation")
        row2 = st.columns(2)
        new_category = row2[0].selectbox(
            "Catégorie", [label for label, _ in category_form_choices], key="create_category"
        )
        new_supplier = row2[1].selectbox(
            "Fournisseur", [label for label, _ in supplier_form_choices], key="create_supplier"
        )
        row3 = st.columns(4)
        new_price = row3[0].number_input("Prix unitaire", min_value=0.0, value=0.0, step=1.0, key="create_price")
        new_unit = row3[1].text_input("Unité", value="unite", key="create_unit")
        new_lead_time = row3[2].number_input("Délai de livraison (jours)", min_value=0, value=7, step=1, key="create_lead")
        new_stock_max = row3[3].number_input("Stock max (0 = non défini)", min_value=0.0, value=0.0, step=1.0, key="create_stock_max")
        row4 = st.columns(2)
        new_safety = row4[0].number_input("Stock de sécurité", min_value=0.0, value=0.0, step=1.0, key="create_safety")
        new_reorder = row4[1].number_input("Point de commande", min_value=0.0, value=0.0, step=1.0, key="create_reorder")
        submitted = st.form_submit_button("Créer le produit", type="primary")
    if submitted:
        if not new_reference.strip() or not new_designation.strip():
            st.warning("La référence et la désignation sont obligatoires.")
        else:
            payload = {
                "reference": new_reference.strip(),
                "designation": new_designation.strip(),
                "id_categorie": dict(category_form_choices)[new_category],
                "id_fournisseur": dict(supplier_form_choices)[new_supplier],
                "prix_unitaire": float(new_price),
                "unite": new_unit.strip() or "unite",
                "delai_livraison": int(new_lead_time),
                "stock_securite": float(new_safety),
                "point_commande": float(new_reorder),
                "stock_max": float(new_stock_max) if new_stock_max > 0 else None,
            }
            try:
                created = create_product(payload)
                log_action(
                    "CREATION_PRODUIT",
                    "produit",
                    id_entite=created.get("id"),
                    details={"reference": created.get("reference")},
                )
                set_flash(f"Produit {created.get('reference')} créé.")
                st.rerun()
            except ApiError as exc:
                st.error(str(exc))

with edit_tab:
    active_products = [
        item for item in products if not item.get("archive") and item.get("id") is not None
    ]
    if not active_products:
        st.info("Aucun produit actif à modifier.")
    else:
        product_labels = {
            f"{item.get('reference')} — {item.get('designation')}": item for item in active_products
        }
        selected_label = st.selectbox(
            "Produit à modifier", list(product_labels), key="edit_product_select"
        )
        selected = product_labels[selected_label]
        selected_id = selected.get("id")
        with st.form(f"edit_product_form_{selected_id}"):
            panel_title("Modifier le produit", f"Référence {selected.get('reference')}")
            row1 = st.columns(2)
            edit_reference = row1[0].text_input(
                "Référence", value=str(selected.get("reference") or ""), key="edit_reference"
            )
            edit_designation = row1[1].text_input(
                "Désignation", value=str(selected.get("designation") or ""), key="edit_designation"
            )
            row2 = st.columns(2)
            edit_cat_labels = [label for label, _ in category_form_choices]
            edit_category = row2[0].selectbox(
                "Catégorie",
                edit_cat_labels,
                index=_choice_index(category_form_choices, selected.get("id_categorie")),
                key="edit_category",
            )
            edit_supplier = row2[1].selectbox(
                "Fournisseur",
                [label for label, _ in supplier_form_choices],
                index=_choice_index(supplier_form_choices, selected.get("id_fournisseur")),
                key="edit_supplier",
            )
            row3 = st.columns(4)
            edit_price = row3[0].number_input(
                "Prix unitaire",
                min_value=0.0,
                value=as_float(selected.get("prix_unitaire")),
                step=1.0,
                key="edit_price",
            )
            edit_unit = row3[1].text_input(
                "Unité", value=str(selected.get("unite") or "unite"), key="edit_unit"
            )
            edit_lead = row3[2].number_input(
                "Délai de livraison (jours)",
                min_value=0,
                value=int(as_float(selected.get("delai_livraison"))),
                step=1,
                key="edit_lead",
            )
            edit_stock_max = row3[3].number_input(
                "Stock max (0 = non défini)",
                min_value=0.0,
                value=as_float(selected.get("stock_max")),
                step=1.0,
                key="edit_stock_max",
            )
            row4 = st.columns(2)
            edit_safety = row4[0].number_input(
                "Stock de sécurité",
                min_value=0.0,
                value=as_float(selected.get("stock_securite")),
                step=1.0,
                key="edit_safety",
            )
            edit_reorder = row4[1].number_input(
                "Point de commande",
                min_value=0.0,
                value=as_float(selected.get("point_commande")),
                step=1.0,
                key="edit_reorder",
            )
            submitted_edit = st.form_submit_button("Enregistrer les modifications", type="primary")
        if submitted_edit:
            payload = {
                "reference": edit_reference.strip(),
                "designation": edit_designation.strip(),
                "id_categorie": dict(category_form_choices)[edit_category],
                "id_fournisseur": dict(supplier_form_choices)[edit_supplier],
                "prix_unitaire": float(edit_price),
                "unite": edit_unit.strip() or "unite",
                "delai_livraison": int(edit_lead),
                "stock_securite": float(edit_safety),
                "point_commande": float(edit_reorder),
                "stock_max": float(edit_stock_max) if edit_stock_max > 0 else None,
            }
            try:
                updated = update_product(int(selected_id), payload)
                log_action(
                    "MODIFICATION_PRODUIT",
                    "produit",
                    id_entite=int(selected_id),
                    details={"reference": updated.get("reference")},
                )
                set_flash(f"Produit {updated.get('reference')} mis à jour.")
                st.rerun()
            except ApiError as exc:
                st.error(str(exc))

with archive_tab:
    all_products = [
        item
        for item in get_products(inclure_archives=True, all_pages=True)
        if item.get("id") is not None
    ]
    if not all_products:
        st.info("Aucun produit disponible.")
    else:
        archive_labels = {
            f"{'[ARCHIVÉ] ' if item.get('archive') else ''}{item.get('reference')} — {item.get('designation')}": item
            for item in all_products
        }
        archive_label = st.selectbox("Produit", list(archive_labels), key="archive_product_select")
        target = archive_labels[archive_label]
        target_id = int(target.get("id"))
        is_archived = bool(target.get("archive"))
        st.caption(
            "Un produit archivé reste consultable dans l'historique mais ne peut plus recevoir de mouvements."
            " La restauration le rend de nouveau actif."
        )
        action_columns = st.columns(2)
        if not is_archived:
            if action_columns[0].button("Archiver le produit", key="archive_product_button"):
                try:
                    archived = archive_product(target_id)
                    log_action(
                        "ARCHIVAGE_PRODUIT",
                        "produit",
                        id_entite=target_id,
                        details={"reference": archived.get("reference")},
                    )
                    set_flash(f"Produit {archived.get('reference')} archivé.")
                    st.rerun()
                except ApiError as exc:
                    st.error(str(exc))
        else:
            if action_columns[0].button("Restaurer le produit", key="restore_product_button", type="primary"):
                try:
                    restored = restore_product(target_id)
                    log_action(
                        "RESTAURATION_PRODUIT",
                        "produit",
                        id_entite=target_id,
                        details={"reference": restored.get("reference")},
                    )
                    set_flash(f"Produit {restored.get('reference')} restauré.")
                    st.rerun()
                except ApiError as exc:
                    st.error(str(exc))
