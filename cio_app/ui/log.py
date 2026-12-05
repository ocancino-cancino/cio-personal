"""Pestaña «Registro»."""
from __future__ import annotations
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from cio_app import config as K, engine, store, ai, data
from cio_app import watch as W
from cio_app.analytics import analyze_stock, WEIGHTS

FMT = {"Precio": "{:.2f}", "Valor intrínseco": "{:.2f}", "Upside base": "{:+.0%}", "CAGR esperado 3a": "{:.1%}", "Score": "{:.0f}", "Entrada ≤": "{:.2f}", "Venta ≥": "{:.2f}"}


def render(ctx):
    R, mode, holdings, profile = ctx.R, ctx.mode, ctx.holdings, ctx.profile
    a, cm, _al_tab, fmt = R.metrics["after"], R.caza_metrics, ctx.price_alerts, FMT
    st.subheader("Registro de decisiones")
    with st.form("log"):
        d1, d2 = st.columns([2, 3]); det = d1.text_input("Decisión"); sus = d2.text_input("Sustento / supuestos")
        if st.form_submit_button("Registrar") and det:
            store.append_log("Decisión manual", det, sus); st.success("Registrado")
    st.dataframe(store.load_log(), hide_index=True, width="stretch")
