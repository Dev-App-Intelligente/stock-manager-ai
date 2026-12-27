"""Administration : utilisateurs, rôles et journal d'activité (F27, F28)."""

import json

import pandas as pd
import streamlit as st

from services.api_client import (
    ApiError,
    create_user,
    get_journal,
    get_users,
    update_user,
)
from services.ui import (
    AUTH_ROLES,
    ROLE_LABELS,
    apply_theme,
    can,
    ensure_authenticated,
    format_datetime,
    log_action,
    page_header,
    panel_title,
    render_sidebar,
    set_flash,
    show_flash,
)


st.set_page_config(page_title="Administration | Stock Manager AI", layout="wide")
apply_theme()
ensure_authenticated()
render_sidebar()
page_header(
    "Administration",
    "Gérez les comptes utilisateurs, leurs rôles et consultez le journal des actions réalisées dans l'application.",
    "SÉCURITÉ & TRAÇABILITÉ",
)
show_flash()

users_tab, journal_tab = st.tabs(["Utilisateurs & rôles", "Journal d'activité"])

# ---------------------------------------------------------------------------
# Utilisateurs
# ---------------------------------------------------------------------------
with users_tab:
    if not can("manage_users"):
        st.info("Seul un administrateur peut gérer les utilisateurs et leurs rôles.")
    else:
        users: list[dict] = []
        users_error = None
        try:
            users = get_users()
        except ApiError as exc:
            users_error = str(exc)
            st.error(users_error)

        if users:
            users_df = pd.DataFrame(users).rename(
                columns={
                    "id": "ID",
                    "nom": "Nom",
                    "email": "Email",
                    "role": "Rôle",
                    "actif": "Actif",
                    "date_creation": "Créé le",
                }
            )
            if "Rôle" in users_df:
                users_df["Rôle"] = users_df["Rôle"].map(lambda value: ROLE_LABELS.get(str(value), str(value)))
            if "Créé le" in users_df:
                users_df["Créé le"] = users_df["Créé le"].map(format_datetime)
            st.dataframe(users_df, width="stretch", hide_index=True)
        elif not users_error:
            st.info("Aucun utilisateur enregistré.")

        create_col, edit_col = st.columns(2, gap="medium")
        with create_col, st.container(border=True):
            panel_title("Créer un utilisateur")
            with st.form("create_user_form"):
                new_name = st.text_input("Nom", key="user_create_name")
                new_email = st.text_input("Email", key="user_create_email")
                new_password = st.text_input("Mot de passe", type="password", key="user_create_password")
                new_role_label = st.selectbox(
                    "Rôle",
                    [ROLE_LABELS[role] for role in AUTH_ROLES],
                    key="user_create_role",
                )
                new_active = st.checkbox("Compte actif", value=True, key="user_create_active")
                create_submitted = st.form_submit_button("Créer l'utilisateur", type="primary")
            if create_submitted:
                if not new_name.strip() or not new_email.strip() or len(new_password) < 6:
                    st.warning("Nom, email et mot de passe (6 caractères minimum) sont obligatoires.")
                else:
                    role_key = next(role for role in AUTH_ROLES if ROLE_LABELS[role] == new_role_label)
                    try:
                        created = create_user(
                            {
                                "nom": new_name.strip(),
                                "email": new_email.strip(),
                                "password": new_password,
                                "role": role_key,
                                "actif": bool(new_active),
                            }
                        )
                        log_action(
                            "CREATION_UTILISATEUR",
                            "utilisateur",
                            id_entite=created.get("id"),
                            details={"email": created.get("email"), "role": created.get("role")},
                        )
                        set_flash(f"Utilisateur {created.get('email')} créé.")
                        st.rerun()
                    except ApiError as exc:
                        st.error(str(exc))

        with edit_col, st.container(border=True):
            panel_title("Modifier un utilisateur")
            if not users:
                st.caption("Aucun utilisateur à modifier.")
            else:
                user_map = {
                    f"{item.get('nom')} — {item.get('email')} [{ROLE_LABELS.get(str(item.get('role')), item.get('role'))}]": item
                    for item in users
                }
                selected_user_label = st.selectbox(
                    "Utilisateur", list(user_map), key="user_edit_select"
                )
                selected_user = user_map[selected_user_label]
                selected_user_id = int(selected_user["id"])
                with st.form(f"edit_user_form_{selected_user_id}"):
                    edit_name = st.text_input(
                        "Nom", value=str(selected_user.get("nom") or ""), key="user_edit_name"
                    )
                    edit_email = st.text_input(
                        "Email", value=str(selected_user.get("email") or ""), key="user_edit_email"
                    )
                    edit_role_labels = [ROLE_LABELS[role] for role in AUTH_ROLES]
                    current_role = str(selected_user.get("role") or "gestionnaire_stock")
                    edit_role_label = st.selectbox(
                        "Rôle",
                        edit_role_labels,
                        index=edit_role_labels.index(ROLE_LABELS.get(current_role, edit_role_labels[0])),
                        key="user_edit_role",
                    )
                    edit_password = st.text_input(
                        "Nouveau mot de passe",
                        type="password",
                        placeholder="Laisser vide pour conserver le mot de passe actuel",
                        key="user_edit_password",
                    )
                    edit_active = st.checkbox(
                        "Compte actif",
                        value=bool(selected_user.get("actif", True)),
                        key="user_edit_active",
                    )
                    edit_submitted = st.form_submit_button("Enregistrer l'utilisateur")
                if edit_submitted:
                    role_key = next(
                        role for role in AUTH_ROLES if ROLE_LABELS[role] == edit_role_label
                    )
                    payload: dict[str, object] = {
                        "nom": edit_name.strip(),
                        "email": edit_email.strip(),
                        "role": role_key,
                        "actif": bool(edit_active),
                    }
                    if edit_password:
                        if len(edit_password) < 6:
                            st.error("Le nouveau mot de passe doit contenir au moins 6 caractères.")
                            payload = None
                        else:
                            payload["password"] = edit_password
                    if payload is not None:
                        try:
                            updated = update_user(selected_user_id, payload)
                            log_action(
                                "MODIFICATION_UTILISATEUR",
                                "utilisateur",
                                id_entite=selected_user_id,
                                details={"email": updated.get("email"), "role": updated.get("role")},
                            )
                            set_flash(f"Utilisateur {updated.get('email')} mis à jour.")
                            st.rerun()
                        except ApiError as exc:
                            st.error(str(exc))

# ---------------------------------------------------------------------------
# Journal d'activité
# ---------------------------------------------------------------------------
with journal_tab:
    if not can("view_journal"):
        st.info("Le journal d'activité est réservé aux rôles Administrateur et Direction.")
    else:
        journal: list[dict] = []
        journal_error = None
        try:
            journal = get_journal(limit=200)
        except ApiError as exc:
            journal_error = str(exc)
            st.error(journal_error)

        if journal:
            action_values = sorted({str(item.get("action")) for item in journal if item.get("action")})
            entity_values = sorted({str(item.get("entite")) for item in journal if item.get("entite")})
            filter_cols = st.columns([1.2, 1.2, 2])
            selected_action = filter_cols[0].selectbox(
                "Action", ["Toutes les actions"] + action_values, key="journal_action"
            )
            selected_entity = filter_cols[1].selectbox(
                "Entité", ["Toutes les entités"] + entity_values, key="journal_entity"
            )
            search_text = filter_cols[2].text_input(
                "Recherche", placeholder="Utilisateur, détail…", key="journal_search"
            )
            filtered_journal = journal
            if selected_action != "Toutes les actions":
                filtered_journal = [
                    item for item in filtered_journal if str(item.get("action")) == selected_action
                ]
            if selected_entity != "Toutes les entités":
                filtered_journal = [
                    item for item in filtered_journal if str(item.get("entite")) == selected_entity
                ]
            if search_text.strip():
                term = search_text.strip().casefold()
                filtered_journal = [
                    item
                    for item in filtered_journal
                    if term in str(item.get("utilisateur_nom") or "").casefold()
                    or term in str(item.get("details") or "").casefold()
                    or term in str(item.get("action") or "").casefold()
                ]
            if filtered_journal:
                journal_df = pd.DataFrame(
                    [
                        {
                            "Date": format_datetime(item.get("date_action")),
                            "Utilisateur": item.get("utilisateur_nom") or "Système",
                            "Action": item.get("action"),
                            "Entité": item.get("entite"),
                            "ID entité": item.get("id_entite"),
                            "Détails": json.dumps(item.get("details") or {}, ensure_ascii=False),
                        }
                        for item in filtered_journal
                    ]
                )
                st.caption(f"{len(filtered_journal)} action(s) journalisée(s)")
                st.dataframe(journal_df, width="stretch", hide_index=True)
            else:
                st.info("Aucune action ne correspond à ces filtres.")
        elif not journal_error:
            st.info("Le journal d'activité est vide pour le moment.")
