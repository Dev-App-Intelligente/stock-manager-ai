"""Prévisions de la demande : consultation des résultats pré-calculés M3 (F6-F11)."""

import pandas as pd
import streamlit as st

from services.api_client import (
    ApiError,
    generate_forecasts,
    get_forecast_metrics,
    get_product_forecast,
)
from services.ui import (
    apply_theme,
    as_float,
    ensure_authenticated,
    format_number,
    log_action,
    page_header,
    panel_title,
    render_sidebar,
    show_flash,
)


st.set_page_config(page_title="Prévisions | Stock Manager AI", layout="wide")
apply_theme()
ensure_authenticated()
render_sidebar()
page_header(
    "Prévisions de la demande",
    "Consultez les projections pré-calculées par le module M3, leur intervalle de confiance et la qualité des modèles.",
    "ANALYSE PRÉDICTIVE",
)
show_flash()

with st.container(border=True):
    panel_title(
        "Paramètres de consultation",
        "Sélectionnez une référence du catalogue pour afficher sa prévision M3 persistée (ex. 10002, 10125).",
    )
    form_cols = st.columns([1.3, 1, 1, 1.2], vertical_alignment="bottom")
    product_id = form_cols[0].text_input("Référence produit", value="10002")
    horizon = form_cols[1].number_input("Horizon (jours)", min_value=1, max_value=365, value=30, step=1)
    frequency = form_cols[2].selectbox(
        "Fréquence",
        options=["D", "W", "MS"],
        format_func={"D": "Quotidienne", "W": "Hebdomadaire", "MS": "Mensuelle"}.get,
        help="Fréquence d'affichage demandée (les prévisions sources sont journalières).",
    )
    generate = form_cols[3].button("Afficher la prévision", type="primary", width="stretch")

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
            st.session_state["forecast_result"] = result
            st.session_state["forecast_product_id"] = product_id.strip()
            st.session_state.pop("forecast_error", None)
            log_action(
                "CONSULTATION_PREVISION",
                "prevision",
                details={"produit": product_id.strip(), "horizon": int(horizon), "frequence": frequency},
            )
        except ApiError as exc:
            st.session_state["forecast_result"] = None
            st.session_state["forecast_error"] = str(exc)

active_result = st.session_state.get("forecast_result")
active_error = st.session_state.get("forecast_error")
requested_product = st.session_state.get("forecast_product_id") or product_id.strip()

if active_error:
    st.error(active_error)

if active_result:
    forecasts = active_result.get("forecasts", []) or []
    selected_forecast = next(
        (item for item in forecasts if str(item.get("id_produit")) == str(requested_product)),
        forecasts[0] if forecasts else None,
    )
    if not selected_forecast or not selected_forecast.get("points"):
        st.warning("L'API n'a retourné aucune point de prévision pour ce produit.")
    else:
        points_raw = pd.DataFrame(selected_forecast["points"])
        points_raw["date_prevue"] = pd.to_datetime(points_raw["date_prevue"])
        for column in ("quantite_prevue", "borne_inf", "borne_sup"):
            if column in points_raw:
                points_raw[column] = pd.to_numeric(points_raw[column], errors="coerce")
        points_raw = points_raw.sort_values("date_prevue")
        points = points_raw.rename(
            columns={
                "date_prevue": "Date",
                "quantite_prevue": "Demande prévue",
                "borne_inf": "Borne basse",
                "borne_sup": "Borne haute",
            }
        )

        with st.container(border=True):
            panel_title(
                "Résultat de prévision",
                f"Produit {selected_forecast.get('id_produit', requested_product)} — "
                f"{len(points)} jour(s) projeté(s)",
            )
            st.caption(f"Modèle sélectionné : {selected_forecast.get('modele', 'Non précisé')}")
            if selected_forecast.get("date_calcul"):
                st.caption(f"Calculé le : {str(selected_forecast.get('date_calcul'))[:19]}")

            total_forecast = float(points["Demande prévue"].sum()) if "Demande prévue" in points else 0.0
            average_forecast = float(points["Demande prévue"].mean()) if "Demande prévue" in points else 0.0
            summary_cols = st.columns(4)
            summary_cols[0].metric("Points de prévision", f"{len(points):,}")
            summary_cols[1].metric("Demande totale prévue", format_number(total_forecast, 1))
            summary_cols[2].metric("Moyenne journalière", format_number(average_forecast, 2))
            summary_cols[3].metric(
                "Pic prévu",
                format_number(points["Demande prévue"].max() if "Demande prévue" in points else 0, 1),
            )

            chart_columns = ["Date"] + [
                column for column in ["Demande prévue", "Borne basse", "Borne haute"] if column in points
            ]
            chart_df = points[chart_columns].set_index("Date")
            chart_colors = ["#2583c5", "#8eb9df", "#d7e6f5"][: len(chart_df.columns)]
            st.line_chart(chart_df, color=chart_colors, height=320)

            visible_columns = [
                name for name in ["Date", "Demande prévue", "Borne basse", "Borne haute"] if name in points
            ]
            display_df = points[visible_columns].copy()
            display_df["Date"] = display_df["Date"].dt.strftime("%d/%m/%Y")
            st.dataframe(display_df, width="stretch", hide_index=True)
            if active_result.get("errors"):
                st.warning(f"L'API a signalé {len(active_result['errors'])} erreur(s) pendant la génération.")

st.divider()
st.markdown('<div class="panel-title">Métriques des modèles</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="panel-subtitle">Erreurs MAE, RMSE, MAPE et WAPE des modèles évalués (résultats M3 pré-calculés).</div>',
    unsafe_allow_html=True,
)
load_metrics = st.button("Charger les métriques", width="content")
if load_metrics:
    try:
        metrics = get_forecast_metrics(product_id.strip() or None)
        st.session_state["forecast_metrics"] = metrics
        st.session_state.pop("forecast_metrics_error", None)
    except ApiError as exc:
        st.session_state["forecast_metrics"] = None
        st.session_state["forecast_metrics_error"] = str(exc)

if st.session_state.get("forecast_metrics_error"):
    st.error(st.session_state["forecast_metrics_error"])

metrics = st.session_state.get("forecast_metrics")
if metrics is not None:
    if not metrics:
        st.info("Aucune métrique disponible pour ce produit.")
    else:
        metrics_df = pd.DataFrame(metrics)
        metric_cards = st.columns(3)
        metric_cards[0].metric("Modèles évalués", f"{len(metrics_df):,}")
        if "mae" in metrics_df:
            metric_cards[1].metric("MAE moyenne", format_number(metrics_df["mae"].mean(), 2))
        if "wape" in metrics_df:
            metric_cards[2].metric("WAPE moyen", format_number(metrics_df["wape"].mean(), 1) + " %")
        metrics_df = metrics_df.rename(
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
