"""Consultation et décision sur les recommandations M4."""

from datetime import date

import pandas as pd
import streamlit as st

from services.api_client import (
    ApiError,
    get_m4_recommendations,
    get_m4_recommendations_csv,
    reject_m4_recommendation,
    validate_m4_recommendation,
)
from services.ui import apply_theme, page_header


st.set_page_config(page_title="Recommandations | Stock Manager AI", layout="wide")
apply_theme()
page_header(
    "Réapprovisionnement",
    "Examinez les propositions du moteur M4, puis validez, ajustez ou rejetez une commande.",
    "AIDE À LA DÉCISION",
)
st.warning(
    "Les propositions sont calculées par M4 à partir des produits, mouvements et prévisions PostgreSQL. "
    "Les décisions restent en mémoire tant que leur persistance n’est pas branchée."
)

status_options = {
    "Toutes": None,
    "Proposées": "PROPOSEE",
    "Validées": "VALIDEE",
    "Modifiées": "MODIFIEE",
    "Rejetées": "REJETEE",
    "Expirées": "EXPIREE",
}
toolbar = st.columns([1, 2.5])
selected_status = toolbar[0].selectbox("Statut", list(status_options))
try:
    csv_content = get_m4_recommendations_csv()
    toolbar[1].download_button(
        "Exporter les recommandations (CSV)",
        data=csv_content,
        file_name="recommandations_reapprovisionnement.csv",
        mime="text/csv; charset=utf-8",
        width="content",
    )
except ApiError as exc:
    toolbar[1].caption(f"Export indisponible : {exc}")

try:
    recommendations = get_m4_recommendations(status_options[selected_status])
    if not recommendations:
        st.info("Aucune recommandation pour ce statut.")
    else:
        metrics = st.columns(3)
        metrics[0].metric("Propositions", len(recommendations))
        metrics[1].metric(
            "Quantité totale proposée",
            f"{sum(float(item.get('recommended_quantity', 0)) for item in recommendations):,.0f}",
        )
        metrics[2].metric(
            "Coût estimé total",
            f"{sum(float(item.get('estimated_cost', 0) or 0) for item in recommendations):,.2f}",
        )

        rec_df = pd.DataFrame(recommendations)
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
        st.dataframe(
            rec_df[visible].rename(columns={key: label for key, label in columns}),
            width="stretch",
            hide_index=True,
        )

        choices = {
            f"{item.get('product_reference', item.get('product_id'))} — {item.get('recommended_quantity')} unités — {item.get('status')}": item
            for item in recommendations
        }
        choice = st.selectbox("Détail de la proposition", list(choices))
        selected = choices[choice]
        st.markdown('<div class="panel-title">Justification de la proposition</div>', unsafe_allow_html=True)
        st.write(selected.get("justification", "Aucune justification fournie."))
        with st.expander("Détail du calcul"):
            st.json(selected.get("explanation", {}), expanded=True)

        if selected.get("status") == "PROPOSEE":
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
                        st.success("Recommandation validée.")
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
                        st.success("Recommandation rejetée.")
                        st.rerun()
                    except ApiError as exc:
                        st.error(str(exc))
except ApiError as exc:
    st.error(str(exc))
    st.caption("Vérifiez que le service M4 est lancé sur l’adresse configurée par M4_API_URL.")
