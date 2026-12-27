"""Consultation des produits depuis l'API M1."""

import pandas as pd
import streamlit as st

from services.api_client import ApiError, get_products
from services.ui import apply_theme, page_header


st.set_page_config(page_title="Produits | Stock Manager AI", layout="wide")
apply_theme()
page_header("Catalogue produits", "Recherchez et consultez les références enregistrées dans le système.", "GESTION DE STOCK")

search = st.text_input("Recherche", placeholder="Référence ou désignation", help="La recherche est effectuée par le backend.")

try:
    products = get_products(recherche=search or None)
    if products:
        st.caption(f"{len(products)} produit(s) affiché(s)")
        st.dataframe(pd.DataFrame(products), width="stretch", hide_index=True)
    else:
        st.info("Aucun produit ne correspond à cette recherche.")
except ApiError as exc:
    st.error(str(exc))
