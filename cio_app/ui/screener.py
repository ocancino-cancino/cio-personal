"""Pestaña «Screener»."""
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
    scr = R.screener
    f1, f2, f3 = st.columns(3)
    secs = f1.multiselect("Sector", sorted(scr["Sector"].dropna().unique()) if len(scr) else [])
    cats = f2.multiselect("Categoría", [c for c in ["Compra potencial de alta convicción", "Compra potencial", "Compra gradual", "Mantener", "Esperar mejor precio", "Reducir exposición", "Evitar"]])
    mins = f3.slider("Score mínimo", 0, 100, 0)
    v = scr.copy()
    if secs: v = v[v["Sector"].isin(secs)]
    if cats: v = v[v["Categoría"].isin(cats)]
    v = v[v["Score"] >= mins]
    st.dataframe(v.style.format(fmt, na_rep="N/D").background_gradient(subset=["Score"], cmap="RdYlGn", vmin=40, vmax=90), hide_index=True, width="stretch", height=560)
    st.caption("Universo editable en cio_app/config.py (STOCK_UNIVERSE). Score: Valoración 20 · Crecimiento 20 · Calidad 15 · Ventajas competitivas* 15 · FCF 10 · Catalizadores* 10 · Riesgo 10. "
               "*Aproximados con márgenes, ROE y consenso: complementar con análisis cualitativo.")
