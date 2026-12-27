"""Tableau de bord de pilotage des stocks."""

import pandas as pd
import streamlit as st

from services.api_client import (
    ApiError,
    get_health,
    get_recent_movements,
    get_stock_state,
    get_stock_summary,
)
from services.ui import apply_theme, brand_lockup, notification_icon, refresh_icon


st.set_page_config(page_title="Tableau de bord | Stock Manager AI", layout="wide")
apply_theme()

STATE_LABELS = {
    "rupture": "Rupture",
    "critique": "Critique",
    "a_commander": "À commander",
    "surstock": "Surstock",
    "normal": "Normal",
}
MOVEMENT_LABELS = {
    "entree": "Entrée",
    "sortie": "Sortie",
    "retour": "Retour",
    "ajustement": "Ajustement",
}


with st.sidebar:
    st.markdown(brand_lockup(), unsafe_allow_html=True)
    st.caption("Gestion intelligente des stocks")
    st.divider()
    st.caption("Vue opérationnelle du catalogue et des mouvements.")
    refresh_icon_column, refresh_button_column = st.columns([0.35, 2.65], vertical_alignment="center")
    with refresh_icon_column:
        st.markdown(refresh_icon(), unsafe_allow_html=True)
    with refresh_button_column:
        if st.button("Actualiser", width="stretch"):
            st.rerun()

top_left, top_search, top_alert, top_user = st.columns([1.35, 2.4, 0.8, 1.1], vertical_alignment="center")
with top_left:
    st.markdown("### Tableau de bord")
with top_search:
    search = st.text_input(
        "Recherche globale",
        placeholder="Rechercher un produit ou une référence…",
        label_visibility="collapsed",
    )
with top_alert:
    st.markdown(
        f'<div class="dashboard-topbar">{notification_icon()} &nbsp; Alertes stock</div>',
        unsafe_allow_html=True,
    )
with top_user:
    st.markdown(
        '<div class="profile-chip"><span class="profile-avatar">TR</span>'
        '<span>Taha<br><small>Équipe projet</small></span></div>',
        unsafe_allow_html=True,
    )

st.markdown('<div class="page-eyebrow">VUE OPÉRATIONNELLE</div>', unsafe_allow_html=True)

try:
    health = get_health()
    summary = get_stock_summary()
    stock_rows = get_stock_state()
    movement_rows = get_recent_movements(limit=6)

    stock_df = pd.DataFrame(stock_rows)
    if search.strip() and not stock_df.empty:
        term = search.strip().casefold()
        searchable = stock_df["reference"].fillna("").astype(str).str.casefold().str.contains(term)
        if "designation" in stock_df:
            searchable |= stock_df["designation"].fillna("").astype(str).str.casefold().str.contains(term)
        stock_df = stock_df[searchable]

    active_alerts = sum(
        int(summary.get(key, 0) or 0)
        for key in ("nb_rupture", "nb_critique", "nb_a_commander")
    )

    kpis = st.columns(4, gap="medium")
    kpis[0].metric("Produits actifs", f"{summary.get('nb_produits', 0):,}", help="Nombre de produits suivis")
    kpis[1].metric("Alertes à traiter", f"{active_alerts:,}", help="Ruptures, stocks critiques et produits à commander")
    kpis[2].metric("Valeur du stock", f"{summary.get('valeur_totale', 0):,.0f}", help="Valeur calculée par le backend")
    kpis[3].metric("À réapprovisionner", f"{summary.get('nb_a_commander', 0):,}", help="Produits au point de commande")

    st.markdown('<div class="dashboard-section-gap"></div>', unsafe_allow_html=True)
    chart_left, chart_right = st.columns([1.55, 1], gap="medium")

    with chart_left, st.container(border=True):
        st.markdown('<div class="panel-title">Niveaux de stock par produit</div>', unsafe_allow_html=True)
        st.markdown('<div class="panel-subtitle">Quantités disponibles actuellement</div>', unsafe_allow_html=True)
        if stock_df.empty:
            st.info("Aucun produit ne correspond à cette recherche.")
        else:
            chart_data = stock_df[["designation", "stock_actuel"]].copy()
            chart_data = chart_data.rename(columns={"designation": "Produit", "stock_actuel": "Quantité"})
            chart_data = chart_data.sort_values("Quantité", ascending=True).tail(8)
            st.bar_chart(
                chart_data,
                x="Produit",
                y="Quantité",
                horizontal=True,
                color="#2583c5",
                height=280,
            )

    with chart_right, st.container(border=True):
        st.markdown('<div class="panel-title">Répartition des stocks</div>', unsafe_allow_html=True)
        st.markdown('<div class="panel-subtitle">Produits par niveau de vigilance</div>', unsafe_allow_html=True)
        if stock_rows:
            counts = pd.DataFrame(stock_rows)["etat"].value_counts()
            status_data = [
                {"Statut": STATE_LABELS.get(state, state), "Produits": int(count)}
                for state, count in counts.items()
            ]
            donut = {
                "data": {"values": status_data},
                "mark": {"type": "arc", "innerRadius": 62, "outerRadius": 105, "cornerRadius": 4},
                "encoding": {
                    "theta": {"field": "Produits", "type": "quantitative"},
                    "color": {
                        "field": "Statut",
                        "type": "nominal",
                        "scale": {
                            "domain": ["Rupture", "Critique", "À commander", "Surstock", "Normal"],
                            "range": ["#d94f45", "#ef9b42", "#e7bd54", "#8e78c8", "#35a987"],
                        },
                        "legend": {"title": None, "orient": "right"},
                    },
                    "tooltip": ["Statut", "Produits"],
                },
                "view": {"stroke": None},
            }
            st.vega_lite_chart(donut, width="stretch", height=280, theme="streamlit")
        else:
            st.info("Aucune donnée de stock disponible.")

    lower_left, lower_right = st.columns([1.25, 1], gap="medium")
    with lower_left, st.container(border=True):
        st.markdown('<div class="panel-title">Produits à surveiller</div>', unsafe_allow_html=True)
        st.markdown('<div class="panel-subtitle">Stocks nécessitant une vérification ou une commande</div>', unsafe_allow_html=True)
        at_risk = pd.DataFrame(stock_rows)
        if not at_risk.empty:
            at_risk = at_risk[at_risk["etat"].isin(["rupture", "critique", "a_commander"])]
            if search.strip() and not at_risk.empty:
                term = search.strip().casefold()
                matches = at_risk["reference"].fillna("").astype(str).str.casefold().str.contains(term)
                matches |= at_risk["designation"].fillna("").astype(str).str.casefold().str.contains(term)
                at_risk = at_risk[matches]
        if at_risk.empty:
            st.success("Aucun produit à risque pour le moment.")
        else:
            at_risk = at_risk[["reference", "designation", "stock_actuel", "etat"]].copy()
            at_risk["etat"] = at_risk["etat"].map(lambda value: STATE_LABELS.get(value, value))
            at_risk = at_risk.rename(
                columns={
                    "reference": "Référence",
                    "designation": "Produit",
                    "stock_actuel": "Stock",
                    "etat": "Statut",
                }
            )
            st.dataframe(at_risk, width="stretch", hide_index=True)

    with lower_right, st.container(border=True):
        st.markdown('<div class="panel-title">Derniers mouvements</div>', unsafe_allow_html=True)
        st.markdown('<div class="panel-subtitle">Activité récente enregistrée dans le système</div>', unsafe_allow_html=True)
        if movement_rows:
            movements = pd.DataFrame(movement_rows)
            movements["type"] = movements["type"].map(lambda value: MOVEMENT_LABELS.get(value, value))
            movements["date_mouvement"] = pd.to_datetime(movements["date_mouvement"]).dt.strftime("%d/%m/%Y")
            movements = movements[["reference_produit", "type", "quantite", "date_mouvement"]].rename(
                columns={
                    "reference_produit": "Référence",
                    "type": "Mouvement",
                    "quantite": "Quantité",
                    "date_mouvement": "Date",
                }
            )
            st.dataframe(movements, width="stretch", hide_index=True)
        else:
            st.info("Aucun mouvement récent.")

    if health.get("status") != "ok":
        st.warning("L'API répond, mais son état est inattendu.")
except ApiError as exc:
    st.error(str(exc))
    st.caption("Vérifiez que FastAPI et PostgreSQL sont démarrés et que STOCK_API_URL pointe vers la bonne adresse.")
