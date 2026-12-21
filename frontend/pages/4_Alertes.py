"""Consultation et traitement des alertes M4."""

import pandas as pd
import streamlit as st

from services.api_client import ApiError, get_m4_alerts, update_m4_alert_status
from services.ui import apply_theme, page_header


st.set_page_config(page_title="Alertes | Stock Manager AI", layout="wide")
apply_theme()
page_header(
    "Alertes de stock",
    "Priorisez les risques, consultez leur justification et suivez leur traitement.",
    "SURVEILLANCE",
)
st.warning(
    "Les alertes sont calculées par M4 à partir des produits, mouvements et prévisions PostgreSQL. "
    "Les décisions de statut restent en mémoire tant que leur persistance n’est pas branchée."
)

levels = {"Tous les niveaux": None, "Critique": "CRITIQUE", "Avertissement": "AVERTISSEMENT", "Information": "INFORMATION"}
statuses = {"Tous les statuts actifs": None, "Nouvelle": "NOUVELLE", "Vue": "VUE", "Traitée": "TRAITEE", "Ignorée": "IGNOREE"}
filter_cols = st.columns(2)
level_label = filter_cols[0].selectbox("Niveau de criticité", list(levels))
status_label = filter_cols[1].selectbox("Statut", list(statuses))

try:
    alerts = get_m4_alerts(level=levels[level_label], status=statuses[status_label])
    if not alerts:
        st.success("Aucune alerte ne correspond à ces filtres.")
    else:
        alert_df = pd.DataFrame(alerts)
        metrics = st.columns(3)
        metrics[0].metric("Alertes affichées", len(alerts))
        metrics[1].metric("Critiques", sum(item.get("level") == "CRITIQUE" for item in alerts))
        metrics[2].metric("Nouvelles", sum(item.get("status") == "NOUVELLE" for item in alerts))

        display_cols = [
            ("product_reference", "Référence"),
            ("product_name", "Produit"),
            ("type", "Type"),
            ("level", "Niveau"),
            ("priority_score", "Priorité"),
            ("status", "Statut"),
            ("message", "Résumé"),
        ]
        visible = [source for source, _ in display_cols if source in alert_df]
        table = alert_df[visible].rename(columns={source: label for source, label in display_cols})
        st.dataframe(table, width="stretch", hide_index=True)

        options = {
            f"{item.get('product_reference', item.get('product_id'))} — {item.get('level')} — {item.get('type')}": item
            for item in alerts
        }
        selected_label = st.selectbox("Détail de l’alerte", list(options))
        selected = options[selected_label]
        left, right = st.columns([1.5, 1], gap="medium")
        with left, st.container(border=True):
            st.markdown('<div class="panel-title">Analyse et justification</div>', unsafe_allow_html=True)
            st.write(selected.get("message", "Aucun message"))
            if selected.get("justification"):
                st.caption(selected["justification"])
        with right, st.container(border=True):
            st.markdown('<div class="panel-title">Indicateurs associés</div>', unsafe_allow_html=True)
            st.json(selected.get("metrics", {}), expanded=False)

        if selected.get("status") == "NOUVELLE":
            with st.form("mark_alert_seen"):
                comment = st.text_input("Commentaire de prise en charge", placeholder="Optionnel")
                submitted = st.form_submit_button("Marquer comme vue", type="primary")
            if submitted:
                try:
                    update_m4_alert_status(selected["id"], "VUE", comment or None)
                    st.success("Alerte marquée comme vue.")
                    st.rerun()
                except ApiError as exc:
                    st.error(str(exc))
except ApiError as exc:
    st.error(str(exc))
    st.caption("Vérifiez que le service M4 est lancé sur l’adresse configurée par M4_API_URL.")
