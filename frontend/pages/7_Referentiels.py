"""Référentiels : catégories et fournisseurs (F1, M1)."""

import pandas as pd
import streamlit as st

from services.api_client import (
    ApiError,
    create_category,
    create_supplier,
    deactivate_supplier,
    delete_category,
    get_categories,
    get_suppliers,
    update_category,
    update_supplier,
)
from services.ui import (
    apply_theme,
    can,
    ensure_authenticated,
    log_action,
    page_header,
    panel_title,
    render_sidebar,
    set_flash,
    show_flash,
)


st.set_page_config(page_title="Référentiels | Stock Manager AI", layout="wide")
apply_theme()
ensure_authenticated()
render_sidebar()
page_header(
    "Référentiels",
    "Gérez les catégories de produits et les fournisseurs utilisés par le catalogue et les mouvements.",
    "ADMINISTRATION MÉTIER",
)
show_flash()

can_manage = can("manage_referentiels")
if not can_manage:
    st.info("Votre rôle permet uniquement la consultation des référentiels.")

categories_tab, suppliers_tab = st.tabs(["Catégories", "Fournisseurs"])

# ---------------------------------------------------------------------------
# Catégories
# ---------------------------------------------------------------------------
with categories_tab:
    categories: list[dict] = []
    categories_error = None
    try:
        categories = get_categories()
    except ApiError as exc:
        categories_error = str(exc)
        st.error(categories_error)

    if categories:
        categories_df = pd.DataFrame(categories).rename(
            columns={"id": "ID", "nom": "Nom", "description": "Description"}
        )
        st.dataframe(categories_df, width="stretch", hide_index=True)
    elif not categories_error:
        st.info("Aucune catégorie enregistrée.")

    if can_manage:
        create_col, edit_col = st.columns(2, gap="medium")
        with create_col, st.container(border=True):
            panel_title("Nouvelle catégorie")
            with st.form("create_category_form"):
                category_name = st.text_input("Nom", key="cat_create_name")
                category_description = st.text_area("Description", key="cat_create_description")
                submitted = st.form_submit_button("Créer la catégorie", type="primary")
            if submitted:
                if not category_name.strip():
                    st.warning("Le nom de la catégorie est obligatoire.")
                else:
                    try:
                        created = create_category(
                            {"nom": category_name.strip(), "description": category_description.strip() or None}
                        )
                        log_action(
                            "CREATION_CATEGORIE",
                            "categorie",
                            id_entite=created.get("id"),
                            details={"nom": created.get("nom")},
                        )
                        set_flash(f"Catégorie « {created.get('nom')} » créée.")
                        st.rerun()
                    except ApiError as exc:
                        st.error(str(exc))

        with edit_col, st.container(border=True):
            panel_title("Modifier ou supprimer une catégorie")
            if not categories:
                st.caption("Aucune catégorie à modifier.")
            else:
                category_map = {
                    f"{item.get('nom')} (ID {item.get('id')})": item for item in categories
                }
                selected_label = st.selectbox(
                    "Catégorie", list(category_map), key="cat_edit_select"
                )
                selected_category = category_map[selected_label]
                with st.form(f"edit_category_form_{selected_category.get('id')}"):
                    edit_name = st.text_input(
                        "Nom", value=str(selected_category.get("nom") or ""), key="cat_edit_name"
                    )
                    edit_description = st.text_area(
                        "Description",
                        value=str(selected_category.get("description") or ""),
                        key="cat_edit_description",
                    )
                    save_category = st.form_submit_button("Enregistrer la catégorie")
                if save_category:
                    try:
                        updated = update_category(
                            int(selected_category["id"]),
                            {"nom": edit_name.strip(), "description": edit_description.strip() or None},
                        )
                        log_action(
                            "MODIFICATION_CATEGORIE",
                            "categorie",
                            id_entite=int(selected_category["id"]),
                            details={"nom": updated.get("nom")},
                        )
                        set_flash(f"Catégorie « {updated.get('nom')} » mise à jour.")
                        st.rerun()
                    except ApiError as exc:
                        st.error(str(exc))
                if st.button("Supprimer la catégorie", key="cat_delete_button"):
                    try:
                        delete_category(int(selected_category["id"]))
                        log_action(
                            "SUPPRESSION_CATEGORIE",
                            "categorie",
                            id_entite=int(selected_category["id"]),
                            details={"nom": selected_category.get("nom")},
                        )
                        set_flash(f"Catégorie « {selected_category.get('nom')} » supprimée.")
                        st.rerun()
                    except ApiError as exc:
                        st.error(str(exc))

# ---------------------------------------------------------------------------
# Fournisseurs
# ---------------------------------------------------------------------------
with suppliers_tab:
    suppliers: list[dict] = []
    suppliers_error = None
    try:
        suppliers = get_suppliers(inclure_inactifs=True)
    except ApiError as exc:
        suppliers_error = str(exc)
        st.error(suppliers_error)

    if suppliers:
        suppliers_df = pd.DataFrame(suppliers).rename(
            columns={
                "id": "ID",
                "nom": "Nom",
                "contact": "Contact",
                "email": "Email",
                "telephone": "Téléphone",
                "delai_moyen": "Délai moyen (j)",
                "actif": "Actif",
            }
        )
        st.dataframe(suppliers_df, width="stretch", hide_index=True)
    elif not suppliers_error:
        st.info("Aucun fournisseur enregistré.")

    if can_manage:
        create_sup_col, edit_sup_col = st.columns(2, gap="medium")
        with create_sup_col, st.container(border=True):
            panel_title("Nouveau fournisseur")
            with st.form("create_supplier_form"):
                supplier_name = st.text_input("Nom", key="sup_create_name")
                supplier_contact = st.text_input("Contact", key="sup_create_contact")
                contact_cols = st.columns(2)
                supplier_email = contact_cols[0].text_input("Email", key="sup_create_email")
                supplier_phone = contact_cols[1].text_input("Téléphone", key="sup_create_phone")
                supplier_delay = st.number_input(
                    "Délai moyen de livraison (jours)",
                    min_value=0,
                    value=7,
                    step=1,
                    key="sup_create_delay",
                )
                submitted_supplier = st.form_submit_button("Créer le fournisseur", type="primary")
            if submitted_supplier:
                if not supplier_name.strip():
                    st.warning("Le nom du fournisseur est obligatoire.")
                else:
                    try:
                        created = create_supplier(
                            {
                                "nom": supplier_name.strip(),
                                "contact": supplier_contact.strip() or None,
                                "email": supplier_email.strip() or None,
                                "telephone": supplier_phone.strip() or None,
                                "delai_moyen": int(supplier_delay),
                            }
                        )
                        log_action(
                            "CREATION_FOURNISSEUR",
                            "fournisseur",
                            id_entite=created.get("id"),
                            details={"nom": created.get("nom")},
                        )
                        set_flash(f"Fournisseur « {created.get('nom')} » créé.")
                        st.rerun()
                    except ApiError as exc:
                        st.error(str(exc))

        with edit_sup_col, st.container(border=True):
            panel_title("Modifier un fournisseur")
            if not suppliers:
                st.caption("Aucun fournisseur à modifier.")
            else:
                supplier_map = {
                    f"{item.get('nom')} (ID {item.get('id')})": item for item in suppliers
                }
                selected_supplier_label = st.selectbox(
                    "Fournisseur", list(supplier_map), key="sup_edit_select"
                )
                selected_supplier = supplier_map[selected_supplier_label]
                selected_supplier_id = int(selected_supplier["id"])
                with st.form(f"edit_supplier_form_{selected_supplier_id}"):
                    edit_sup_name = st.text_input(
                        "Nom", value=str(selected_supplier.get("nom") or ""), key="sup_edit_name"
                    )
                    edit_sup_contact = st.text_input(
                        "Contact", value=str(selected_supplier.get("contact") or ""), key="sup_edit_contact"
                    )
                    edit_sup_cols = st.columns(2)
                    edit_sup_email = edit_sup_cols[0].text_input(
                        "Email", value=str(selected_supplier.get("email") or ""), key="sup_edit_email"
                    )
                    edit_sup_phone = edit_sup_cols[1].text_input(
                        "Téléphone", value=str(selected_supplier.get("telephone") or ""), key="sup_edit_phone"
                    )
                    edit_sup_delay = st.number_input(
                        "Délai moyen de livraison (jours)",
                        min_value=0,
                        value=int(selected_supplier.get("delai_moyen") or 0),
                        step=1,
                        key="sup_edit_delay",
                    )
                    edit_sup_active = st.checkbox(
                        "Fournisseur actif",
                        value=bool(selected_supplier.get("actif", True)),
                        key="sup_edit_active",
                    )
                    save_supplier = st.form_submit_button("Enregistrer le fournisseur")
                if save_supplier:
                    try:
                        updated = update_supplier(
                            selected_supplier_id,
                            {
                                "nom": edit_sup_name.strip(),
                                "contact": edit_sup_contact.strip() or None,
                                "email": edit_sup_email.strip() or None,
                                "telephone": edit_sup_phone.strip() or None,
                                "delai_moyen": int(edit_sup_delay),
                                "actif": bool(edit_sup_active),
                            },
                        )
                        log_action(
                            "MODIFICATION_FOURNISSEUR",
                            "fournisseur",
                            id_entite=selected_supplier_id,
                            details={"nom": updated.get("nom")},
                        )
                        set_flash(f"Fournisseur « {updated.get('nom')} » mis à jour.")
                        st.rerun()
                    except ApiError as exc:
                        st.error(str(exc))
                if selected_supplier.get("actif", True):
                    if st.button("Désactiver le fournisseur", key="sup_deactivate_button"):
                        try:
                            deactivate_supplier(selected_supplier_id)
                            log_action(
                                "DESACTIVATION_FOURNISSEUR",
                                "fournisseur",
                                id_entite=selected_supplier_id,
                                details={"nom": selected_supplier.get("nom")},
                            )
                            set_flash(f"Fournisseur « {selected_supplier.get('nom')} » désactivé.")
                            st.rerun()
                        except ApiError as exc:
                            st.error(str(exc))
                else:
                    if st.button("Réactiver le fournisseur", key="sup_reactivate_button", type="primary"):
                        try:
                            update_supplier(selected_supplier_id, {"actif": True})
                            log_action(
                                "REACTIVATION_FOURNISSEUR",
                                "fournisseur",
                                id_entite=selected_supplier_id,
                                details={"nom": selected_supplier.get("nom")},
                            )
                            set_flash(f"Fournisseur « {selected_supplier.get('nom')} » réactivé.")
                            st.rerun()
                        except ApiError as exc:
                            st.error(str(exc))
