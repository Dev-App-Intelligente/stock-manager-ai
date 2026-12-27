"""Paramètres du moteur Stock Intelligence : seuils d'alerte et recalcul (F12, F26)."""

import pandas as pd
import streamlit as st
from services.api_client import (
    ApiError,
    get_m4_health,
    get_m4_settings,
    run_m4,
    update_m4_settings,
)
from services.ui import (
    apply_theme,
    can,
    ensure_authenticated,
    format_number,
    log_action,
    page_header,
    panel_title,
    render_sidebar,
    set_flash,
    show_flash,
)

st.set_page_config(page_title="Paramètres | Stock Manager AI", layout="wide")
apply_theme()
ensure_authenticated()
render_sidebar()
page_header(
    "Paramètres du moteur",
    "Configurez les seuils utilisés par le moteur Stock Intelligence, puis recalculez analyses, alertes et recommandations.",
    "CONFIGURATION",
)
show_flash()

# Champs modifiables : clé API, libellé, type, min, max, pas, aide.
SETTING_FIELDS = [
    ("service_level", "Niveau de service cible", "float", 0.5, 0.99, 0.01, "Probabilité de service souhaitée (ex. 0,95)."),
    ("history_window_days", "Fenêtre d'historique (jours)", "int", 7, 365, 1, "Nombre de jours d'historique utilisés pour estimer la demande."),
    ("min_history_days", "Historique minimal (jours)", "int", 1, 180, 1, "En dessous, l'estimation est signalée comme peu fiable."),
    ("review_period_days", "Période de revue (jours)", "int", 0, 90, 1, "Période couverte en plus du délai de livraison."),
    ("default_horizon_days", "Horizon par défaut (jours)", "int", 1, 365, 1, "Horizon minimal de projection pour la détection des risques."),
    ("max_coverage_days", "Couverture maximale (jours)", "float", 1.0, 730.0, 5.0, "Au-delà, le produit est signalé en surstock."),
    ("low_rotation_threshold", "Seuil de faible rotation", "float", 0.0, 100.0, 0.5, "Rotation annuelle minimale acceptable."),
    ("near_reorder_factor", "Facteur d'approche du point de commande", "float", 1.0, 5.0, 0.1, "Bande d'information entre le point de commande et ce facteur."),
    ("default_ordering_cost", "Coût de passation d'une commande", "float", 0.0, 100000.0, 5.0, "Coût fixe utilisé dans le calcul de l'EOQ."),
    ("default_holding_rate", "Taux de détention annuel", "float", 0.0, 5.0, 0.01, "Fraction annuelle du prix unitaire (0,20 = 20 %)."),
    ("default_lead_time_std_ratio", "Incertitude relative du délai", "float", 0.0, 2.0, 0.01, "Écart-type du délai = ratio × délai moyen."),
    ("default_min_order_qty", "Quantité minimale de commande", "float", 0.01, 100000.0, 1.0, "Quantité minimale par défaut si le produit n'en définit pas."),
    ("default_pack_size", "Taille de colisage par défaut", "int", 1, 10000, 1, "Multiple de commande par défaut."),
    ("priority_value_scale", "Échelle monétaire de priorisation", "float", 1.0, 1000000.0, 100.0, "Normalise l'impact financier dans le score de priorité."),
]

try:
    settings = get_m4_settings()
except ApiError as exc:
    st.error(str(exc))
    st.caption("Vérifiez que le service M4 est lancé sur l'adresse configurée par M4_API_URL.")
    st.stop()

m4_health = None
health_error = None
try:
    m4_health = get_m4_health()
except ApiError as exc:
    health_error = str(exc)

if m4_health:
    source_label = {
        "postgresql": "PostgreSQL",
        "dataset_m2": "Dataset réel M2",
    }.get(str(m4_health.get("source")), str(m4_health.get("source")))
    info_cols = st.columns(4)
    info_cols[0].metric("Source de données", source_label)
    info_cols[1].metric("Situation au", str(m4_health.get("as_of") or "—"))
    info_cols[2].metric("Produits analysés", format_number(m4_health.get("products", 0)))
    info_cols[3].metric("Prévisions chargées", format_number(m4_health.get("forecasts", 0)))
    if m4_health.get("demand_source"):
        st.caption(f"Source de demande : `{m4_health.get('demand_source')}`")
elif health_error:
    st.caption(f"État du moteur indisponible : {health_error}")

if not can("manage_settings"):
    st.info("Votre rôle permet uniquement la consultation des paramètres.")
    st.json(settings)
    st.stop()

with st.container(border=True):
    panel_title(
        "Seuils d'alerte et paramètres de calcul",
        "Les modifications sont enregistrées dans le moteur M4 et déclenchent un recalcul immédiat.",
    )
    with st.form("thresholds_form"):
        settings_values: dict[str, object] = {}
        for index in range(0, len(SETTING_FIELDS), 2):
            row = st.columns(2)
            for column, spec in zip(row, SETTING_FIELDS[index : index + 2], strict=False):
                key, label, kind, minimum, maximum, step, help_text = spec
                current = settings.get(key)
                if kind == "int":
                    value = int(round(float(current))) if current is not None else int(minimum)
                    value = max(int(minimum), min(int(maximum), value))
                    settings_values[key] = column.number_input(
                        label,
                        min_value=int(minimum),
                        max_value=int(maximum),
                        value=value,
                        step=int(step),
                        help=help_text,
                        key=f"setting_{key}",
                    )
                else:
                    value = float(current) if current is not None else float(minimum)
                    value = max(float(minimum), min(float(maximum), value))
                    settings_values[key] = column.number_input(
                        label,
                        min_value=float(minimum),
                        max_value=float(maximum),
                        value=value,
                        step=float(step),
                        format="%.3f" if key in {"service_level", "default_holding_rate", "default_lead_time_std_ratio"} else "%.2f",
                        help=help_text,
                        key=f"setting_{key}",
                    )
        if settings.get("currency"):
            st.caption(f"Devise : {settings.get('currency')}")
        saved = st.form_submit_button("Enregistrer et recalculer", type="primary")

    if saved:
        payload = {}
        for spec in SETTING_FIELDS:
            key, _, kind, *_ = spec
            value = settings_values[key]
            payload[key] = int(value) if kind == "int" else float(value)
        try:
            updated = update_m4_settings(payload)
            log_action(
                "MODIFICATION_PARAMETRES",
                "parametres",
                details={"parametres": payload},
            )
            set_flash("Paramètres enregistrés : analyses, alertes et recommandations ont été recalculées.")
            st.session_state["m4_settings_updated"] = updated
            st.rerun()
        except ApiError as exc:
            st.error(str(exc))

st.markdown('<div class="panel-title">Recalcul manuel</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="panel-subtitle">Relance le moteur M4 (analyses, alertes, recommandations, KPI) à la date de situation courante.</div>',
    unsafe_allow_html=True,
)
if st.button("Recalculer le moteur maintenant", type="secondary"):
    try:
        result = run_m4()
        log_action(
            "RECALCUL_MOTEUR_M4",
            "moteur",
            details={
                "analyses": len(result.get("analyses", [])),
                "alertes": len(result.get("alerts", [])),
                "recommandations": len(result.get("recommendations", [])),
            },
        )
        set_flash(
            f"Recalcul effectué : {len(result.get('analyses', []))} analyse(s), "
            f"{len(result.get('alerts', []))} alerte(s), "
            f"{len(result.get('recommendations', []))} recommandation(s)."
        )
        st.rerun()
    except ApiError as exc:
        st.error(str(exc))

with st.expander("Valeurs courantes du moteur"):
    st.dataframe(
        pd.DataFrame(
            [{"Paramètre": key, "Valeur": value} for key, value in settings.items() if key != "currency"]
        ),
        width="stretch",
        hide_index=True,
    )
