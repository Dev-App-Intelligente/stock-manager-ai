"""Consultation et filtrage des états de stock."""

import pandas as pd
import streamlit as st

from services.api_client import ApiError, get_stock_state
from services.ui import apply_theme, page_header


st.set_page_config(page_title="Stocks | Stock Manager AI", layout="wide")
apply_theme()
page_header("État des stocks", "Analysez les quantités disponibles et filtrez les produits selon leur niveau de risque.", "GESTION DE STOCK")

try:
    stock = get_stock_state()
    if not stock:
        st.info("Aucun produit en stock à afficher.")
    else:
        dataframe = pd.DataFrame(stock)
        states = sorted(dataframe["etat"].dropna().unique()) if "etat" in dataframe else []
        selected = st.multiselect("États à afficher", states, default=states)
        filtered = dataframe[dataframe["etat"].isin(selected)] if "etat" in dataframe else dataframe
        st.caption(f"{len(filtered)} produit(s) correspondant(s)")
        st.dataframe(filtered, width="stretch", hide_index=True)
except ApiError as exc:
    st.error(str(exc))
