"""Consultation et décision sur les recommandations M4 (F17-F21)."""

from datetime import date

import pandas as pd
import streamlit as st

from services.api_client import (
    ApiError,
    get_m4_recommendations,
    get_m4_recommendations_csv,
    get_m4_supplier_groups,
    reject_m4_recommendation,
    validate_m4_recommendation,
)
from services.ui import (
    RECOMMENDATION_STATUS_LABELS,
    URGENCY_LABELS,
    apply_theme,
    as_float,
    can,
    ensure_authenticated,
    format_date,
    format_money,
    label_for,
    log_action,
    page_header,
    panel_title,
    render_sidebar,
    set_flash,
    show_flash,
)


st.set_page_config(page_title="Recommandations | Stock Manager AI", layout="wide")
apply_theme()
ensure_authenticated()
render_sidebar()
page_header(
    "Réapprovisionnement",
    "Examinez les propositions du moteur M4, puis validez, ajustez ou rejetez une commande.",
    "AIDE À LA DÉCISION",
)
show_flash()

status_options = {
    "Toutes": None,
    "Proposées": "PROPOSEE",
    "Validées": "VALIDEE",
    "Modifiées": "MODIFIEE",
    "Rejetées": "REJETEE",
    "Expirées": "EXPIREE",
}
toolbar = st.columns([1, 1, 1.4, 1.8])
selected_status = toolbar[0].selectbox("Statut", list(status_options), key="recs_status")
view_mode = toolbar[1].selectbox(
    "Vue", ["Propositions", "Regroupement par fournisseur"], key="recs_view"
)
try:
    csv_content = get_m4_recommendations_csv()
    toolbar[3].download_button(
        "Exporter les recommandations (CSV)",
        data=csv_content,
        file_name="recommandations_reapprovisionnement.csv",
        mime="text/csv; charset=utf-8",
        width="content",
    )
except ApiError as exc:
    toolbar[3].caption(f"Export indisponible : {exc}")

try:
    recommendations = get_m4_recommendations(status_options[selected_status])
except ApiError as exc:
    st.error(str(exc))
    st.caption("Vérifiez que le service M4 est lancé sur l'adresse configurée par M4_API_URL.")
    st.stop()

if not recommendations:
    st.info("Aucune recommandation pour ce statut.")
    if view_mode == "Regroupement par fournisseur":
        try:
            groups = get_m4_supplier_groups()
        except ApiError as exc:
            st.error(str(exc))
            groups = []
        if groups:
            st.caption(f"{len(groups)} groupe(s) fournisseur disponible(s).")
    st.stop()

# Filtre fournisseur (appliqué localement sur la liste chargée).
supplier_names = sorted(
    {
        str(item.get("supplier_name") or "Sans fournisseur")
        for item in recommendations
    }
)
selected_supplier = toolbar[2].selectbox(
    "Fournisseur", ["Tous les fournisseurs"] + supplier_names, key="recs_supplier"
)
filtered = recommendations
if selected_supplier != "Tous les fournisseurs":
    filtered = [
        item
        for item in recommendations
        if str(item.get("supplier_name") or "Sans fournisseur") == selected_supplier
    ]

if view_mode == "Regroupement par fournisseur":
    st.markdown('<div class="panel-title">Commandes regroupées par fournisseur</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="panel-subtitle">Chaque groupe regroupe les propositions à commander ensemble.</div>',
        unsafe_allow_html=True,
    )
    try:
        groups = get_m4_supplier_groups()
    except ApiError as exc:
        st.error(str(exc))
        st.stop()
    if selected_supplier != "Tous les fournisseurs":
        groups = [
            group
            for group in groups
            if str(group.get("supplier_name") or "Sans fournisseur") == selected_supplier
        ]
    if not groups:
        st.info("Aucun regroupement fournisseur pour ce filtre.")
    for group in groups:
        with st.container(border=True):
            panel_title(
                str(group.get("supplier_name") or "Sans fournisseur"),
                f"Délai de livraison : {group.get('lead_time_days', '—')} jour(s) — "
                f"Commande au plus tôt : {format_date(group.get('earliest_order_date')) or '—'} — "
                f"Coût estimé : {format_money(group.get('total_estimated_cost'))}",
            )
            items = group.get("items") or []
            if items:
                items_df = pd.DataFrame(items)
                columns = [
                    ("product_reference", "Référence"),
                    ("product_name", "Produit"),
                    ("recommended_quantity", "Quantité"),
                    ("order_date", "Date de commande"),
                    ("urgency", "Urgence"),
                    ("estimated_cost", "Coût estimé"),
                    ("status", "Statut"),
                ]
                visible = [key for key, _ in columns if key in items_df]
                table = items_df[visible].rename(columns={key: label for key, label in columns}).copy()
                if "Urgence" in table:
                    table["Urgence"] = table["Urgence"].map(lambda value: label_for(URGENCY_LABELS, value))
                if "Statut" in table:
                    table["Statut"] = table["Statut"].map(
                        lambda value: label_for(RECOMMENDATION_STATUS_LABELS, value)
                    )
                st.dataframe(table, width="stretch", hide_index=True)
    st.stop()

metrics = st.columns(3)
metrics[0].metric("Propositions", f"{len(filtered):,}")
metrics[1].metric(
    "Quantité totale proposée",
    f"{sum(as_float(item.get('recommended_quantity')) for item in filtered):,.0f}",
)
metrics[2].metric(
    "Coût estimé total",
    format_money(sum(as_float(item.get("estimated_cost")) for item in filtered)),
)

if not filtered:
    st.info("Aucune recommandation pour ce fournisseur.")
    st.stop()

rec_df = pd.DataFrame(filtered)
columns = [
    ("product_reference", "Référence"),
    ("product_name", "Produit"),
    ("supplier_name", "Fournisseur"),
    ("recommended_quantity", "Quantité"),
    ("order_date", "Date de commande"),
    ("urgency", "Urgence"),
    ("estimated_cost", "Coût estimé"),
    ("status", "Statut"),
]
visible = [key for key, _ in columns if key in rec_df]
table = rec_df[visible].rename(columns={key: label for key, label in columns}).copy()
if "Urgence" in table:
    table["Urgence"] = table["Urgence"].map(lambda value: label_for(URGENCY_LABELS, value))
if "Statut" in table:
    table["Statut"] = table["Statut"].map(lambda value: label_for(RECOMMENDATION_STATUS_LABELS, value))
st.dataframe(table, width="stretch", hide_index=True)

choices = {
    f"{item.get('product_reference', item.get('product_id'))} — "
    f"{item.get('recommended_quantity')} unités — "
    f"{label_for(RECOMMENDATION_STATUS_LABELS, item.get('status'))} [{item.get('id')}]": item
    for item in filtered
}
choice = st.selectbox("Détail de la proposition", list(choices), key="recs_selected")
selected = choices[choice]
st.markdown('<div class="panel-title">Justification de la proposition</div>', unsafe_allow_html=True)
st.write(selected.get("justification", "Aucune justification fournie."))
if selected.get("validated_quantity") is not None:
    st.caption(
        f"Quantité validée : {selected.get('validated_quantity')} — "
        f"date validée : {format_date(selected.get('validated_order_date'))}"
    )
if selected.get("comment"):
    st.caption(f"Commentaire : {selected.get('comment')}")
with st.expander("Détail du calcul"):
    st.json(selected.get("explanation", {}), expanded=True)
history = selected.get("history") or []
if history:
    with st.expander(f"Historique ({len(history)})"):
        for event in history:
            st.write(f"• {event.get('at')} — {event.get('event')} {event.get('comment') or ''}".strip())

if selected.get("status") != "PROPOSEE":
    st.info(
        f"Cette proposition est au statut « "
        f"{label_for(RECOMMENDATION_STATUS_LABELS, selected.get('status'))} » et ne peut plus être modifiée."
    )
    st.stop()

if not can("manage_recommendations"):
    st.info("Votre rôle permet uniquement la consultation des recommandations.")
    st.stop()

decision, reject = st.columns(2, gap="medium")
with decision, st.container(border=True):
    st.markdown('<div class="panel-title">Valider ou ajuster</div>', unsafe_allow_html=True)
    with st.form("validate_recommendation"):
        quantity = st.number_input(
            "Quantité à commander",
            min_value=1.0,
            value=max(1.0, float(selected.get("recommended_quantity", 1))),
        )
        try:
            initial_date = date.fromisoformat(str(selected.get("order_date", date.today().isoformat())))
        except ValueError:
            initial_date = date.today()
        order_date = st.date_input("Date de commande", value=initial_date)
        validation_comment = st.text_input("Commentaire", placeholder="Optionnel")
        validate = st.form_submit_button("Valider la commande", type="primary")
    if validate:
        try:
            validate_m4_recommendation(
                selected["id"],
                quantity=quantity,
                order_date=order_date.isoformat(),
                comment=validation_comment or None,
            )
            log_action(
                "VALIDATION_RECOMMANDATION",
                "recommandation",
                details={
                    "id_recommandation": selected["id"],
                    "quantite": quantity,
                    "date_commande": order_date.isoformat(),
                },
            )
            set_flash("Recommandation validée.")
            st.rerun()
        except ApiError as exc:
            st.error(str(exc))

with reject, st.container(border=True):
    st.markdown('<div class="panel-title">Rejeter la proposition</div>', unsafe_allow_html=True)
    with st.form("reject_recommendation"):
        reason = st.text_input("Motif", placeholder="Pourquoi rejeter cette proposition ?")
        rejected = st.form_submit_button("Rejeter")
    if rejected:
        try:
            reject_m4_recommendation(selected["id"], reason or None)
            log_action(
                "REJET_RECOMMANDATION",
                "recommandation",
                details={"id_recommandation": selected["id"], "motif": reason or None},
            )
            set_flash("Recommandation rejetée.")
            st.rerun()
        except ApiError as exc:
            st.error(str(exc))
