"""État des stocks : consultation, filtres et niveaux de risque (F5, F12)."""

import pandas as pd
import streamlit as st

from services.api_client import ApiError, get_stock_state
from services.ui import (
    STATE_COLORS,
    STATE_LABELS,
    apply_theme,
    as_float,
    ensure_authenticated,
    format_money,
    label_for,
    page_header,
    panel_title,
    render_sidebar,
    show_flash,
)


st.set_page_config(page_title="Stocks | Stock Manager AI", layout="wide")
apply_theme()
ensure_authenticated()
render_sidebar()
page_header(
    "État des stocks",
    "Analysez les quantités disponibles et filtrez les produits selon leur niveau de risque.",
    "GESTION DE STOCK",
)
show_flash()

try:
    stock = get_stock_state()
except ApiError as exc:
    st.error(str(exc))
    st.stop()

if not stock:
    st.info("Aucun produit en stock à afficher.")
    st.stop()

dataframe = pd.DataFrame(stock)
states = sorted(dataframe["etat"].dropna().astype(str).unique()) if "etat" in dataframe else []

filter_columns = st.columns([1.5, 1, 1, 1.2])
selected = filter_columns[0].multiselect(
    "États à afficher",
    states,
    default=states,
    format_func=lambda value: label_for(STATE_LABELS, value),
)
filtered = dataframe.copy()
if "etat" in filtered:
    filtered = filtered[filtered["etat"].astype(str).isin(selected)]

if "categorie" in filtered:
    category_values = sorted({str(value) for value in filtered["categorie"].dropna()})
    selected_category = filter_columns[1].selectbox(
        "Catégorie", ["Toutes"] + category_values, key="stocks_category"
    )
    if selected_category != "Toutes":
        filtered = filtered[filtered["categorie"].astype(str) == selected_category]
else:
    filter_columns[1].caption("")

if "fournisseur" in filtered:
    supplier_values = sorted({str(value) for value in filtered["fournisseur"].dropna()})
    selected_supplier = filter_columns[2].selectbox(
        "Fournisseur", ["Tous"] + supplier_values, key="stocks_supplier"
    )
    if selected_supplier != "Tous":
        filtered = filtered[filtered["fournisseur"].astype(str) == selected_supplier]
else:
    filter_columns[2].caption("")

search_term = filter_columns[3].text_input(
    "Recherche", placeholder="Référence ou désignation", key="stocks_search"
)
if search_term.strip() and not filtered.empty:
    term = search_term.strip().casefold()
    mask = filtered["reference"].fillna("").astype(str).str.casefold().str.contains(term)
    if "designation" in filtered:
        mask |= filtered["designation"].fillna("").astype(str).str.casefold().str.contains(term)
    filtered = filtered[mask]

if filtered.empty:
    st.info("Aucun produit ne correspond à ces filtres.")
    st.stop()

stock_value = 0.0
if "valeur_stock" in filtered:
    stock_value = sum(as_float(value) for value in filtered["valeur_stock"])
elif "stock_actuel" in filtered and "prix_unitaire" in filtered:
    stock_value = sum(
        as_float(row.get("stock_actuel")) * as_float(row.get("prix_unitaire"))
        for row in filtered.to_dict("records")
    )

metrics = st.columns(5)
metrics[0].metric("Produits affichés", f"{len(filtered):,}")
metrics[1].metric(
    "Valeur du stock",
    format_money(stock_value, "MAD"),
)
if "etat" in filtered:
    metrics[2].metric("Ruptures", f"{int((filtered['etat'] == 'rupture').sum()):,}")
    metrics[3].metric("Critiques", f"{int((filtered['etat'] == 'critique').sum()):,}")
    metrics[4].metric("À commander", f"{int((filtered['etat'] == 'a_commander').sum()):,}")
else:
    metrics[2].metric("Ruptures", "0")
    metrics[3].metric("Critiques", "0")
    metrics[4].metric("À commander", "0")

chart_left, chart_right = st.columns([1.3, 1])
with chart_left, st.container(border=True):
    panel_title("Répartition par état", "Nombre de produits actifs par niveau de vigilance")
    if "etat" in filtered:
        counts = filtered["etat"].value_counts()
        chart_df = pd.DataFrame(
            {
                "État": [label_for(STATE_LABELS, state) for state in counts.index],
                "Produits": [int(value) for value in counts.values],
            }
        )
        st.bar_chart(chart_df, x="État", y="Produits", color="#2583c5", height=260)
    else:
        st.info("État indisponible.")

with chart_right, st.container(border=True):
    panel_title("Stock disponible", "Quantité actuelle des produits affichés")
    if "stock_actuel" in filtered and "designation" in filtered:
        chart_df = filtered[["designation", "stock_actuel"]].rename(
            columns={"designation": "Produit", "stock_actuel": "Quantité"}
        )
        chart_df = chart_df.sort_values("Quantité", ascending=True).head(10)
        st.bar_chart(chart_df, x="Produit", y="Quantité", horizontal=True, color="#19a896", height=260)
    else:
        st.info("Quantités indisponibles.")

st.markdown('<div class="page-eyebrow">DÉTAIL DES PRODUITS</div>', unsafe_allow_html=True)
st.caption(f"{len(filtered)} produit(s) correspondant(s)")

column_labels = {
    "id": "ID",
    "reference": "Référence",
    "designation": "Désignation",
    "categorie": "Catégorie",
    "fournisseur": "Fournisseur",
    "stock_actuel": "Stock actuel",
    "stock_securite": "Stock sécurité",
    "point_commande": "Point de commande",
    "stock_max": "Stock max",
    "valeur_stock": "Valeur stock",
    "etat": "État",
}
column_config = {key: label for key, label in column_labels.items() if key in filtered.columns}
st.dataframe(filtered, width="stretch", hide_index=True, column_config=column_config)

if "etat" in filtered:
    at_risk = filtered[filtered["etat"].isin(["rupture", "critique", "a_commander"])]
    if not at_risk.empty:
        st.caption(
            f"⚠️ {len(at_risk)} produit(s) nécessitent une action de réapprovisionnement "
            "(voir Alertes et Recommandations)."
        )
    else:
        st.success("Aucun produit à risque dans la sélection.")
