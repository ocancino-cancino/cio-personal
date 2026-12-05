"""Pestaña «Tesis y catalizadores»."""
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
    st.subheader("Tesis de inversión y calendario de catalizadores")
    st.caption("Registra por qué compraste cada posición, qué la invalidaría y a qué precio. La app revisa cada día si la tesis sigue vigente y te avisa de los próximos resultados.")
    th = W.load_thesis()
    ed_t = st.data_editor(th if len(th) else pd.DataFrame([{c: None for c in W.T_COLS}]), num_rows="dynamic", width="stretch", key="thesis_ed",
                          column_config={"ticker": "Ticker", "fecha": "Fecha", "precio_ref": st.column_config.NumberColumn("Precio ref."),
                                         "conviccion": st.column_config.SelectboxColumn("Convicción", options=["Alta", "Media", "Baja"]),
                                         "tesis": st.column_config.TextColumn("Tesis", width="large"), "catalizadores": st.column_config.TextColumn("Catalizadores", width="medium"),
                                         "invalidacion": st.column_config.TextColumn("Qué la invalida", width="medium"),
                                         "precio_invalidacion": st.column_config.NumberColumn("Precio de invalidación"), "objetivo": st.column_config.NumberColumn("Objetivo")})
    if st.button("Guardar tesis"):
        W.save_thesis(ed_t); store.append_log("Tesis", f"Actualizadas ({len(ed_t)} filas)"); st.success("Guardado"); st.rerun()
    hold_t = [t for t in holdings["ticker"] if t not in engine.FUND_CLASS] if len(holdings) else []
    stt, cal = W.thesis_status(mode, R.stocks, hold_t)
    if len(stt):
        st.markdown("**Estado automático de las tesis**")
        st.dataframe(stt.style.format({"Precio ref.": "{:,.2f}", "Precio": "{:,.2f}", "Desde ref.": "{:+.1%}", "Objetivo": "{:,.2f}", "Invalidación": "{:,.2f}", "Score actual": "{:.0f}"}, na_rep="—")
                     .map(lambda x: "color:#b91c1c;font-weight:600" if x != "Tesis vigente" else "color:#15803d", subset=["Estado"]), hide_index=True, width="stretch")
    st.markdown("**Próximos resultados (tesis y posiciones)**")
    if len(cal):
        st.dataframe(cal.style.map(lambda d: "color:#b91c1c;font-weight:600" if isinstance(d, (int, float)) and d <= 14 else "", subset=["Días"]), hide_index=True, width="stretch")
        st.caption("Fechas de Yahoo Finance: confírmalas en la página de inversionistas de cada empresa. Si mantienes una posición durante los resultados, un stop no protege de un salto de precio en la apertura.")
    else:
        st.info("Sin fechas de resultados disponibles para tus tesis o posiciones.")
