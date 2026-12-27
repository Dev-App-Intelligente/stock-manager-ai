"""Consultation et traitement des alertes M4 (F14-F16)."""

import pandas as pd
import streamlit as st

from services.api_client import (
    ApiError,
    get_m4_alerts,
    get_m4_health,
    update_m4_alert_status,
)
from services.ui import (
    ALERT_STATUS_LABELS,
    ALERT_TYPE_LABELS,
    LEVEL_LABELS,
    apply_theme,
    can,
    ensure_authenticated,
    format_datetime,
    label_for,
    log_action,
    page_header,
    panel_title,
    render_sidebar,
    set_flash,
    show_flash,
)


st.set_page_config(page_title="Alertes | Stock Manager AI", layout="wide")
apply_theme()
ensure_authenticated()
render_sidebar()
page_header(
    "Alertes de stock",
    "Priorisez les risques, consultez leur justification et suivez leur traitement.",
    "SURVEILLANCE",
)
show_flash()

source_caption = None
try:
    health = get_m4_health()
    source = health.get("source")
    if source == "postgresql":
        source_caption = "Moteur M4 connecté à PostgreSQL (référentiel M1, demande M2 et prévisions M3)"
    elif source == "dataset_m2":
        source_caption = "Moteur M4 connecté au dataset réel M2"
    elif source:
        source_caption = f"Moteur M4 connecté (source : {source})"
    details = []
    if health.get("as_of"):
        details.append(f"situation au {health.get('as_of')}")
    if health.get("products") is not None:
        details.append(f"{health.get('products')} produits analysés")
    if details:
        source_caption = f"{source_caption} — " + ", ".join(details)
except ApiError:
    source_caption = None
if source_caption:
    st.caption(source_caption)

levels = {"Tous les niveaux": None, "Critique": "CRITIQUE", "Avertissement": "AVERTISSEMENT", "Information": "INFORMATION"}
statuses = {
    "Tous les statuts actifs": None,
    "Nouvelle": "NOUVELLE",
    "Vue": "VUE",
    "Traitée": "TRAITEE",
    "Ignorée": "IGNOREE",
    "Résolue": "RESOLUE",
}
alert_types = {"Tous les types": None, **{label: value for value, label in ALERT_TYPE_LABELS.items()}}

filter_cols = st.columns([1, 1, 1, 1.2, 1])
level_label = filter_cols[0].selectbox("Niveau de criticité", list(levels), key="alerts_level")
status_label = filter_cols[1].selectbox("Statut", list(statuses), key="alerts_status")
type_label = filter_cols[2].selectbox("Type d'alerte", list(alert_types), key="alerts_type")
search = filter_cols[3].text_input("Recherche produit", placeholder="Référence ou nom", key="alerts_search")
include_resolved = filter_cols[4].checkbox(
    "Inclure les résolues",
    value=statuses[status_label] == "RESOLUE",
    key="alerts_include_resolved",
)

try:
    alerts = get_m4_alerts(
        level=levels[level_label],
        status=statuses[status_label],
        alert_type=alert_types[type_label],
        include_resolved=bool(include_resolved) or statuses[status_label] == "RESOLUE",
    )
except ApiError as exc:
    st.error(str(exc))
    st.caption("Vérifiez que le service M4 est lancé sur l'adresse configurée par M4_API_URL.")
    st.stop()

if search.strip() and alerts:
    term = search.strip().casefold()
    alerts = [
        item
        for item in alerts
        if term in str(item.get("product_reference", "")).casefold()
        or term in str(item.get("product_name", "")).casefold()
        or term in str(item.get("product_id", "")).casefold()
    ]

if not alerts:
    st.success("Aucune alerte ne correspond à ces filtres.")
    st.stop()

alert_df = pd.DataFrame(alerts)
metrics = st.columns(4)
metrics[0].metric("Alertes affichées", f"{len(alerts):,}")
metrics[1].metric("Critiques", f"{sum(item.get('level') == 'CRITIQUE' for item in alerts):,}")
metrics[2].metric("Avertissements", f"{sum(item.get('level') == 'AVERTISSEMENT' for item in alerts):,}")
metrics[3].metric("Nouvelles", f"{sum(item.get('status') == 'NOUVELLE' for item in alerts):,}")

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
table = alert_df[visible].rename(columns={source: label for source, label in display_cols}).copy()
if "Type" in table:
    table["Type"] = table["Type"].map(lambda value: label_for(ALERT_TYPE_LABELS, value))
if "Niveau" in table:
    table["Niveau"] = table["Niveau"].map(lambda value: label_for(LEVEL_LABELS, value))
if "Statut" in table:
    table["Statut"] = table["Statut"].map(lambda value: label_for(ALERT_STATUS_LABELS, value))
st.dataframe(table, width="stretch", hide_index=True)

options = {
    f"{item.get('product_reference', item.get('product_id'))} — "
    f"{label_for(LEVEL_LABELS, item.get('level'))} — "
    f"{label_for(ALERT_TYPE_LABELS, item.get('type'))} — "
    f"{label_for(ALERT_STATUS_LABELS, item.get('status'))} [{item.get('id')}]": item
    for item in alerts
}
selected_label = st.selectbox("Détail de l'alerte", list(options), key="alerts_selected")
selected = options[selected_label]

left, right = st.columns([1.5, 1], gap="medium")
with left, st.container(border=True):
    panel_title("Analyse et justification", f"Alerte {selected.get('id')}")
    st.write(selected.get("message", "Aucun message"))
    if selected.get("justification"):
        st.caption(selected["justification"])
    if selected.get("created_at"):
        st.caption(
            f"Créée le {format_datetime(selected.get('created_at'))} — "
            f"mise à jour le {format_datetime(selected.get('updated_at'))}"
        )
    history = selected.get("history") or []
    if history:
        with st.expander(f"Historique ({len(history)})"):
            for event in history:
                st.write(
                    f"• {format_datetime(event.get('at'))} — {event.get('event')} "
                    f"{event.get('status', '')} {event.get('comment') or ''}".strip()
                )

with right, st.container(border=True):
    panel_title("Indicateurs associés", "Données ayant déclenché l'analyse M4")
    st.json(selected.get("metrics", {}), expanded=False)

if not can("manage_alerts"):
    st.info("Votre rôle permet uniquement la consultation des alertes.")
    st.stop()

st.divider()
st.markdown('<div class="panel-title">Traitement de l\'alerte sélectionnée</div>', unsafe_allow_html=True)
alert_id = selected["id"]
current_status = selected.get("status")

if current_status == "NOUVELLE":
    with st.form(f"mark_alert_seen_{alert_id}"):
        comment = st.text_input("Commentaire de prise en charge", placeholder="Optionnel")
        submitted = st.form_submit_button("Marquer comme vue", type="primary")
    if submitted:
        try:
            update_m4_alert_status(alert_id, "VUE", comment or None)
            log_action("PRISE_EN_CHARGE_ALERTE", "alerte", id_entite=alert_id, details={"statut": "VUE"})
            set_flash("Alerte marquée comme vue.")
            st.rerun()
        except ApiError as exc:
            st.error(str(exc))

action_cols = st.columns(2, gap="medium")
if current_status in ("NOUVELLE", "VUE"):
    with action_cols[0], st.container(border=True):
        with st.form(f"resolve_alert_{alert_id}"):
            st.markdown('<div class="panel-title">Marquer comme traitée</div>', unsafe_allow_html=True)
            treated_comment = st.text_input(
                "Commentaire de traitement", placeholder="Action réalisée", key="alert_treated_comment"
            )
            treated = st.form_submit_button("Marquer comme traitée", type="primary")
        if treated:
            try:
                update_m4_alert_status(alert_id, "TRAITEE", treated_comment or None)
                log_action("TRAITEMENT_ALERTE", "alerte", id_entite=alert_id, details={"statut": "TRAITEE"})
                set_flash("Alerte marquée comme traitée.")
                st.rerun()
            except ApiError as exc:
                st.error(str(exc))

    with action_cols[1], st.container(border=True):
        with st.form(f"ignore_alert_{alert_id}"):
            st.markdown('<div class="panel-title">Ignorer l\'alerte</div>', unsafe_allow_html=True)
            ignored_comment = st.text_input(
                "Motif", placeholder="Pourquoi ignorer cette alerte ?", key="alert_ignored_comment"
            )
            ignored = st.form_submit_button("Ignorer l'alerte")
        if ignored:
            try:
                update_m4_alert_status(alert_id, "IGNOREE", ignored_comment or None)
                log_action("IGNOREMENT_ALERTE", "alerte", id_entite=alert_id, details={"statut": "IGNOREE"})
                set_flash("Alerte ignorée.")
                st.rerun()
            except ApiError as exc:
                st.error(str(exc))
else:
    st.info(
        f"Cette alerte est au statut « {label_for(ALERT_STATUS_LABELS, current_status)} ». "
        "Aucune action supplémentaire n'est disponible."
    )
