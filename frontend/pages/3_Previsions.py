"""Prévisions de la demande : consultation des résultats pré-calculés M3 (F6-F11)."""

import pandas as pd
import streamlit as st
from services.api_client import (
    ApiError,
    generate_forecasts,
    get_forecast_metrics,
    get_ml_retrain_status,
    start_ml_retrain,
)
from services.ui import (
    apply_theme,
    can,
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

# ---------------------------------------------------------------------------
# Réentraînement M3 (admin) : déclenche le pipeline dans un conteneur trainer
# ---------------------------------------------------------------------------
st.divider()
st.markdown('<div class="panel-title">Réentraînement des modèles M3</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="panel-subtitle">Relance le pipeline M3 (entraînement, MLflow, alias champion, '
    "prévisions) sur les produits champions, puis applique automatiquement les nouveaux "
    "résultats aux prévisions de l'application.</div>",
    unsafe_allow_html=True,
)

if not can("manage_models"):
    st.info("Le réentraînement des modèles est réservé aux administrateurs.")
else:
    retrain_status = None
    retrain_error = None
    try:
        retrain_status = get_ml_retrain_status()
    except ApiError as exc:
        retrain_error = str(exc)

    if retrain_error:
        st.error(retrain_error)
    elif retrain_status is not None:
        enabled = bool(retrain_status.get("enabled"))
        status_value = str(retrain_status.get("status") or "never")
        status_labels = {
            "never": "Aucun run",
            "running": "En cours",
            "succeeded": "Terminé",
            "failed": "Échec",
            "apply_failed": "Échec d'application",
        }
        status_label = status_labels.get(status_value, status_value)

        if not enabled:
            st.info("Le réentraînement n'est pas disponible sur ce déploiement.")
            if retrain_status.get("reason"):
                st.caption(f"Raison : {retrain_status.get('reason')}")
        else:
            status_cols = st.columns(4)
            status_cols[0].metric("État du réentraînement", status_label)
            status_cols[1].metric(
                "Produits ciblés",
                f"{format_number(retrain_status.get('max_products', 0))}",
            )
            elapsed = retrain_status.get("elapsed_seconds")
            status_cols[2].metric(
                "Durée",
                f"{format_number(elapsed, 0)} s" if isinstance(elapsed, (int, float)) else "—",
            )
            status_cols[3].metric(
                "Dernier run MLflow",
                str(retrain_status.get("run_name") or "—"),
            )

            if status_value == "running":
                started_at = format_datetime(retrain_status.get("started_at"))
                detail = f" depuis {started_at}" if started_at else ""
                st.info(
                    f"Réentraînement en cours{detail}. Le pipeline dure environ 2 minutes ; "
                    "actualisez l'état pour suivre son avancement."
                )
                if st.button("Actualiser l'état", key="refresh_retrain_status"):
                    st.rerun()
            else:
                if st.button(
                    "Lancer un réentraînement M3",
                    type="primary",
                    key="start_retrain",
                ):
                    try:
                        started = start_ml_retrain()
                        run_name = started.get("run_name") or "réentraînement M3"
                        set_flash(
                            f"Réentraînement lancé ({run_name}). "
                            "Cliquez sur « Actualiser l'état » dans environ 2 minutes."
                        )
                        st.rerun()
                    except ApiError as exc:
                        st.error(str(exc))

                if status_value == "succeeded":
                    applied = bool(retrain_status.get("applied"))
                    apply_report = retrain_status.get("apply") or {}
                    if applied:
                        products = apply_report.get("products") or []
                        st.success(
                            "Réentraînement terminé et appliqué : "
                            f"{len(products)} produit(s), "
                            f"{format_number(apply_report.get('previsions_rows', 0))} prévisions "
                            f"et {format_number(apply_report.get('evaluations_rows', 0))} "
                            "évaluations mises à jour. Recliquez sur « Afficher la prévision » "
                            "pour voir les nouvelles valeurs ; M4 se recale à la prochaine consultation."
                        )
                    else:
                        st.info("Réentraînement terminé ; application des résultats en cours.")
                elif status_value == "failed":
                    st.error(
                        "Le réentraînement a échoué"
                        + (
                            f" (code {retrain_status.get('exit_code')})."
                            if retrain_status.get("exit_code") is not None
                            else "."
                        )
                    )
                elif status_value == "apply_failed":
                    st.error(
                        "Le réentraînement a réussi mais l'application des résultats a échoué : "
                        f"{retrain_status.get('apply_error') or 'erreur inconnue'}"
                    )

                if status_value == "never":
                    st.caption(
                        "Aucun réentraînement lancé depuis ce déploiement. "
                        "Les nouveaux modèles sont enregistrés dans MLflow avec l'alias champion."
                    )
                if status_value in {"succeeded", "failed", "apply_failed"}:
                    finished_at = format_datetime(retrain_status.get("finished_at"))
                    mlflow_url = retrain_status.get("mlflow_url")
                    meta_parts = []
                    if finished_at:
                        meta_parts.append(f"terminé le {finished_at}")
                    if retrain_status.get("container_name"):
                        meta_parts.append(f"conteneur {retrain_status.get('container_name')}")
                    if meta_parts:
                        st.caption(" · ".join(meta_parts))
                    if mlflow_url:
                        st.markdown(f"[Ouvrir MLflow — runs et alias champion]({mlflow_url})")
                    logs_tail = str(retrain_status.get("logs_tail") or "").strip()
                    if logs_tail:
                        with st.expander(
                            "Journal du réentraînement",
                            expanded=status_value in {"failed", "apply_failed"},
                        ):
                            st.code(logs_tail, language="text")
