"""Interface de consultation et de génération des prévisions M3."""

import pandas as pd
import streamlit as st

from services.api_client import ApiError, generate_forecasts, get_forecast_metrics
from services.ui import apply_theme, page_header


st.set_page_config(page_title="Prévisions | Stock Manager AI", layout="wide")
apply_theme()
page_header(
    "Prévisions de la demande",
    "Générez des projections par produit et consultez la qualité des modèles prédictifs.",
    "ANALYSE PRÉDICTIVE",
)

st.info(
    "Les prévisions sont générées par le module M3 et enregistrées dans PostgreSQL. "
    "Un modèle entraîné doit être disponible pour le produit demandé ; sinon l’API signale "
    "explicitement l’absence de modèle au lieu d’afficher une valeur simulée."
)
st.caption(
    "Les métriques proviennent du dernier entraînement M3 (`results/metrics.csv`). "
    "La route de réentraînement n’est pas exposée par l’API : lancer le pipeline M3/DVC."
)

with st.container(border=True):
    st.markdown('<div class="panel-title">Paramètres de prévision</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="panel-subtitle">Saisissez la référence produit utilisée par le module Forecasting (ex. 10002).</div>',
        unsafe_allow_html=True,
    )
    form_cols = st.columns([1.2, 1, 1, 1])
    product_id = form_cols[0].text_input("Référence produit", value="10002")
    horizon = form_cols[1].number_input("Horizon", min_value=1, max_value=365, value=30, step=1)
    frequency = form_cols[2].selectbox(
        "Fréquence",
        options=["D", "W", "MS"],
        format_func={"D": "Quotidienne", "W": "Hebdomadaire", "MS": "Mensuelle"}.get,
    )
    form_cols[3].markdown("&nbsp;", unsafe_allow_html=True)
    generate = st.button("Générer la prévision", type="primary", width="stretch")

if generate:
    if not product_id.strip():
        st.warning("Saisissez une référence produit.")
    else:
        try:
            result = generate_forecasts(
                product_ids=[product_id.strip()],
                horizon=int(horizon),
                freq=frequency,
            )
            forecasts = result.get("forecasts", [])
            selected_forecast = next(
                (item for item in forecasts if item.get("id_produit") == product_id.strip()),
                forecasts[0] if forecasts else None,
            )
            if not selected_forecast or not selected_forecast.get("points"):
                st.warning("L’API n’a retourné aucun point de prévision pour ce produit.")
            else:
                st.markdown('<div class="panel-title">Résultat de prévision</div>', unsafe_allow_html=True)
                st.caption(f"Modèle sélectionné : {selected_forecast.get('modele', 'Non précisé')}")
                points = pd.DataFrame(selected_forecast["points"])
                points["date_prevue"] = pd.to_datetime(points["date_prevue"])
                points = points.rename(
                    columns={
                        "date_prevue": "Date",
                        "quantite_prevue": "Demande prévue",
                        "borne_inf": "Borne basse",
                        "borne_sup": "Borne haute",
                    }
                )
                st.line_chart(points, x="Date", y="Demande prévue", color="#2583c5", width="stretch")
                visible_columns = [
                    name for name in ["Date", "Demande prévue", "Borne basse", "Borne haute"] if name in points
                ]
                st.dataframe(points[visible_columns], width="stretch", hide_index=True)
                if result.get("errors"):
                    st.warning(f"L’API a signalé {len(result['errors'])} erreur(s) pendant la génération.")
        except ApiError as exc:
            st.error(str(exc))

st.markdown('<div class="panel-title">Métriques des modèles</div>', unsafe_allow_html=True)
if st.button("Charger les métriques", width="content"):
    try:
        metrics = get_forecast_metrics(product_id.strip() or None)
        if metrics:
            metrics_df = pd.DataFrame(metrics).rename(
                columns={
                    "id_produit": "Produit",
                    "modele": "Modèle",
                    "mae": "MAE",
                    "rmse": "RMSE",
                    "mape": "MAPE (%)",
                    "wape": "WAPE (%)",
                    "n_train": "Échantillons train",
                    "n_test": "Échantillons test",
                    "trained_at": "Entraîné le",
                }
            )
            st.dataframe(metrics_df, width="stretch", hide_index=True)
        else:
            st.info("Aucune métrique disponible pour le moment.")
    except ApiError as exc:
        st.error(str(exc))
