"""Pestaña «Alertas de precio»."""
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
    st.subheader("Alertas de precio")
    st.caption("Se revisan cada vez que abres o recargas la app (precios cada 15 min) y en `python run.py --alertas`, que puedes programar para recibir un email. Cada alerta suena una sola vez.")
    with st.form("new_alert", clear_on_submit=True):
        a1, a2, a3, a4 = st.columns([1, 1.4, 1, 2])
        at_t = a1.text_input("Ticker", placeholder="NVDA, HG=F, CLP=X")
        at_k = a2.selectbox("Tipo", list(W.TIPOS), format_func=W.TIPOS.get)
        at_l = a3.number_input("Nivel (precio, o % si es variación diaria)", min_value=0.0, step=0.5)
        at_n = a4.text_input("Nota")
        if st.form_submit_button("Agregar alerta") and at_t and at_l > 0:
            W.add_alert(at_t, at_k, at_l, at_n); st.rerun()
    if len(R.caza_trades) and st.button("Crear alertas de stop y objetivo para las compras tácticas propuestas"):
        n = W.alerts_from_caza(R.caza_trades); st.success(f"{n} alertas creadas."); st.rerun()
    if len(_al_tab):
        v = _al_tab.copy(); v["Tipo"] = v["tipo"].map(W.TIPOS); v["Estado"] = v.apply(lambda r: "Activa" if r["activa"] else f"Sonó {r['disparada']}", axis=1)
        st.dataframe(v[["ticker", "Tipo", "nivel", "precio_actual", "distancia", "Estado", "nota", "creada", "id"]].rename(columns={"ticker": "Ticker", "nivel": "Nivel", "precio_actual": "Precio actual", "distancia": "Distancia", "nota": "Nota", "creada": "Creada"})
                     .style.format({"Nivel": "{:,.2f}", "Precio actual": "{:,.2f}", "Distancia": "{:+.1%}"}, na_rep="N/D"), hide_index=True, width="stretch")
        d1, d2 = st.columns([2, 1])
        del_id = d1.selectbox("Eliminar alerta", [""] + list(v["id"]), format_func=lambda i: "" if not i else f"{i} · {v.set_index('id').loc[i, 'ticker']} {v.set_index('id').loc[i, 'Tipo']} {v.set_index('id').loc[i, 'nivel']}")
        if d2.button("Eliminar") and del_id:
            W.delete_alert(del_id); st.rerun()
    else:
        st.info("Aún no tienes alertas. Agrega una arriba o créalas automáticamente desde las compras tácticas.")
