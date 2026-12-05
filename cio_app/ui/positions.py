"""Pestaña «Mis posiciones»."""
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
    st.subheader("Mis posiciones")
    st.caption("Registra cada instrumento con su cantidad, su costo medio y el broker donde está. Las acciones que no están en la lista de fondos se tratan como satélite.")
    ed = st.data_editor(holdings if len(holdings) else pd.DataFrame([{"ticker": "", "shares": 0.0, "avg_cost": 0.0, "broker": "", "estrategia": "core", "fecha_entrada": ""}]),
                        num_rows="dynamic", width="stretch", column_config={"ticker": "Ticker", "shares": st.column_config.NumberColumn("Cantidad", min_value=0.0),
                                                                            "avg_cost": st.column_config.NumberColumn("Costo medio USD", min_value=0.0), "broker": "Broker",
                                                                            "estrategia": st.column_config.SelectboxColumn("Estrategia", options=["core", "caza", "alpha"], default="core"),
                                                                            "fecha_entrada": st.column_config.TextColumn("Fecha entrada (AAAA-MM-DD)")})
    if st.button("Guardar posiciones"):
        store.save_holdings(ed); st.cache_data.clear(); store.append_log("Posiciones", f"Actualizadas ({len(ed)} filas)"); st.success("Guardado"); st.rerun()
    if len(R.current):
        cur = R.current.drop(columns=["_class"]).copy()
        cur["G/P %"] = (cur["Precio"] / cur["Costo medio"] - 1).where(cur["Costo medio"] > 0)
        cur = cur.rename(columns={"Precio": "Precio USD", "Valor": "Valor USD", "Costo medio": "Costo medio USD"})
        fmt_p = {"Precio USD": "{:.2f}", "Valor USD": "{:,.0f}", "Peso actual %": "{:.1f}", "Costo medio USD": "{:.2f}", "G/P %": "{:+.1%}"}
        if ctx.base == "CLP" and ctx.usdclp:
            cur.insert(cur.columns.get_loc("Valor USD") + 1, "Valor CLP", cur["Valor USD"] * ctx.usdclp)
            fmt_p["Valor CLP"] = "{:,.0f}"
        st.dataframe(cur.style.format(fmt_p, na_rep="—"), hide_index=True, width="stretch")
        st.caption("Precios convertidos a USD (las acciones .SN cotizan en CLP y se convierten con el USD/CLP del día"
                   + (f": {ctx.usdclp:,.1f}" if ctx.usdclp else "") + "). Para registrar compras y ventas con fecha y medir tu rentabilidad real, usa «Transacciones y rentabilidad».")
