"""Tableau de bord de pilotage des stocks."""

import pandas as pd
import streamlit as st

from services.api_client import (
    ApiError,
    get_health,
    get_m4_health,
    get_m4_kpis,
    get_recent_movements,
    get_stock_state,
    get_stock_summary,
)
from services.ui import (
    MOVEMENT_LABELS,
    ROLE_LABELS,
    STATE_COLORS,
    STATE_LABELS,
    apply_theme,
    brand_lockup,
    current_user,
    ensure_authenticated,
    format_money,
    format_number,
    label_for,
    logout,
    notification_icon,
    refresh_icon,
    show_flash,
)


st.set_page_config(page_title="Tableau de bord | Stock Manager AI", layout="wide")
apply_theme()
ensure_authenticated()
show_flash()

with st.sidebar:
    st.markdown(brand_lockup(), unsafe_allow_html=True)
    st.caption("Gestion intelligente des stocks")
    st.divider()
    user = current_user()
    if user:
        name = str(user.get("nom") or "Utilisateur")
        role = ROLE_LABELS.get(str(user.get("role")), str(user.get("role") or ""))
        initials = "".join(part[0] for part in name.split()[:2]).upper() or "U"
        st.markdown(
            f'<div class="sidebar-user"><span class="profile-avatar">{initials}</span>'
            f"<span><strong>{name}</strong><br><small>{role}</small></span></div>",
            unsafe_allow_html=True,
        )
    else:
        st.caption("Vue opérationnelle du catalogue et des mouvements.")
    refresh_icon_column, refresh_button_column = st.columns([0.35, 2.65], vertical_alignment="center")
    with refresh_icon_column:
        st.markdown(refresh_icon(), unsafe_allow_html=True)
    with refresh_button_column:
        if st.button("Actualiser", width="stretch"):
            st.rerun()
    if user and st.button("Se déconnecter", key="home_logout", width="stretch"):
        logout()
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
    if user:
        name = str(user.get("nom") or "Utilisateur")
        role = ROLE_LABELS.get(str(user.get("role")), str(user.get("role") or ""))
        initials = "".join(part[0] for part in name.split()[:2]).upper() or "U"
        user_html = (
            f'<div class="profile-chip"><span class="profile-avatar">{initials}</span>'
            f"<span>{name}<br><small>{role}</small></span></div>"
        )
    else:
        user_html = (
            '<div class="profile-chip"><span class="profile-avatar">SM</span>'
            "<span>Stock Manager<br><small>Accès local</small></span></div>"
        )
    st.markdown(user_html, unsafe_allow_html=True)

st.markdown('<div class="page-eyebrow">VUE OPÉRATIONNELLE</div>', unsafe_allow_html=True)

try:
    health = get_health()
    summary = get_stock_summary()
    stock_rows = get_stock_state()
    movement_rows = get_recent_movements(limit=6)
except ApiError as exc:
    st.error(str(exc))
    st.caption(
        "Vérifiez que FastAPI M1 et PostgreSQL sont démarrés et que STOCK_API_URL pointe vers la bonne adresse."
    )
    st.stop()

# Le moteur M4 est optionnel : le tableau de bord reste utilisable si l'API M4 est arrêtée.
m4_kpis = None
m4_health = None
m4_error = None
try:
    m4_health = get_m4_health()
    m4_kpis = get_m4_kpis()
except ApiError as exc:
    m4_error = str(exc)

stock_df = pd.DataFrame(stock_rows)
if not stock_df.empty:
    if search.strip():
        term = search.strip().casefold()
        searchable = stock_df["reference"].fillna("").astype(str).str.casefold().str.contains(term)
        if "designation" in stock_df:
            searchable |= stock_df["designation"].fillna("").astype(str).str.casefold().str.contains(term)
        stock_df = stock_df[searchable]

    filter_columns = st.columns([1.4, 1, 1])
    if "etat" in stock_df:
        state_values = list(dict.fromkeys(stock_df["etat"].dropna().astype(str)))
        selected_states = filter_columns[0].multiselect(
            "État du stock",
            options=state_values,
            default=state_values,
            format_func=lambda value: STATE_LABELS.get(value, value),
        )
        stock_df = stock_df[stock_df["etat"].astype(str).isin(selected_states)]
    if "categorie" in stock_df:
        category_values = sorted({str(value) for value in stock_df["categorie"].dropna()})
        selected_category = filter_columns[1].selectbox("Catégorie", ["Toutes"] + category_values)
        if selected_category != "Toutes":
            stock_df = stock_df[stock_df["categorie"].astype(str) == selected_category]
    if "fournisseur" in stock_df:
        supplier_values = sorted({str(value) for value in stock_df["fournisseur"].dropna()})
        selected_supplier = filter_columns[2].selectbox("Fournisseur", ["Tous"] + supplier_values)
        if selected_supplier != "Tous":
            stock_df = stock_df[stock_df["fournisseur"].astype(str) == selected_supplier]

active_alerts = sum(
    int(summary.get(key, 0) or 0)
    for key in ("nb_rupture", "nb_critique", "nb_a_commander")
)

kpis = st.columns(4, gap="medium")
kpis[0].metric("Produits actifs", f"{summary.get('nb_produits', 0):,}", help="Nombre de produits suivis")
kpis[1].metric(
    "Alertes à traiter",
    f"{active_alerts:,}",
    help="Ruptures, stocks critiques et produits à commander",
)
kpis[2].metric(
    "Valeur du stock",
    f"{summary.get('valeur_totale', 0):,.0f}",
    help="Valeur calculée par le backend",
)
kpis[3].metric(
    "À réapprovisionner",
    f"{summary.get('nb_a_commander', 0):,}",
    help="Produits au point de commande",
)

if m4_kpis:
    st.markdown('<div class="dashboard-section-gap"></div>', unsafe_allow_html=True)
    m4_columns = st.columns(4, gap="medium")
    m4_columns[0].metric("Alertes Stock Intelligence", format_number(m4_kpis.get("active_alerts", 0)))
    m4_columns[1].metric(
        "Ruptures (M4)",
        format_number(m4_kpis.get("products_rupture", 0)),
        help="Produits en rupture selon le moteur M4",
    )
    m4_columns[2].metric(
        "Commandes en attente",
        format_number(m4_kpis.get("pending_recommendations", 0)),
    )
    m4_columns[3].metric(
        "Montant à commander",
        format_money(m4_kpis.get("pending_order_value", 0)),
    )
    source = (m4_health or {}).get("source", "inconnue")
    source_labels = {"postgresql": "PostgreSQL"}
    source_label = source_labels.get(str(source), str(source))
    as_of = (m4_health or {}).get("as_of")
    caption = f"Moteur Stock Intelligence : source `{source_label}`"
    if as_of:
        caption += f" — situation au {as_of}"
    if m4_health and m4_health.get("products") is not None:
        caption += f" — {format_number(m4_health.get('products'))} produits analysés"
    st.caption(caption)
elif m4_error:
    st.caption(f"Moteur Stock Intelligence indisponible : {m4_error}")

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
    if not stock_df.empty and "etat" in stock_df:
        counts = stock_df["etat"].value_counts()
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
                        "range": [
                            STATE_COLORS["Rupture"],
                            STATE_COLORS["Critique"],
                            STATE_COLORS["À commander"],
                            STATE_COLORS["Surstock"],
                            STATE_COLORS["Normal"],
                        ],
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
    st.markdown(
        '<div class="panel-subtitle">Stocks nécessitant une vérification ou une commande</div>',
        unsafe_allow_html=True,
    )
    at_risk = stock_df.copy()
    if not at_risk.empty and "etat" in at_risk:
        at_risk = at_risk[at_risk["etat"].isin(["rupture", "critique", "a_commander"])]
    if at_risk.empty:
        if search.strip():
            st.info("Aucun produit à risque ne correspond à cette recherche.")
        else:
            st.success("Aucun produit à risque pour le moment.")
    else:
        at_risk = at_risk[["reference", "designation", "stock_actuel", "etat"]].copy()
        at_risk["etat"] = at_risk["etat"].map(lambda value: label_for(STATE_LABELS, value))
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
        movements["type"] = movements["type"].map(lambda value: label_for(MOVEMENT_LABELS, value))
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

if m4_kpis and m4_kpis.get("top_priorities"):
    st.markdown('<div class="dashboard-section-gap"></div>', unsafe_allow_html=True)
    with st.container(border=True):
        st.markdown('<div class="panel-title">Priorités Stock Intelligence</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="panel-subtitle">Produits classés par score de priorité par le moteur M4</div>',
            unsafe_allow_html=True,
        )
        priorities = pd.DataFrame(m4_kpis["top_priorities"]).rename(
            columns={
                "reference": "Référence",
                "designation": "Produit",
                "status": "Statut M4",
                "level": "Niveau",
                "priority_score": "Score",
                "stockout_date": "Rupture prévue",
            }
        )
        keep = [column for column in ["Référence", "Produit", "Statut M4", "Niveau", "Score", "Rupture prévue"] if column in priorities]
        st.dataframe(priorities[keep], width="stretch", hide_index=True)

if health.get("status") != "ok":
    st.warning("L'API répond, mais son état est inattendu.")
