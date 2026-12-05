"""Pestaña «Señales de compra/venta»."""
from __future__ import annotations
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from cio_app import config as K, engine, store, ai, data
from cio_app import watch as W
from cio_app import ledger
from cio_app.analytics import analyze_stock, WEIGHTS

FMT = {"Precio": "{:.2f}", "Valor intrínseco": "{:.2f}", "Upside base": "{:+.0%}", "CAGR esperado 3a": "{:.1%}", "Score": "{:.0f}", "Entrada ≤": "{:.2f}", "Venta ≥": "{:.2f}"}


def render(ctx):
    R, mode, holdings, profile = ctx.R, ctx.mode, ctx.holdings, ctx.profile
    a, cm, _al_tab, fmt = R.metrics["after"], R.caza_metrics, ctx.price_alerts, FMT
    fmt = {"Precio": "{:.2f}", "Valor intrínseco": "{:.2f}", "Upside base": "{:+.0%}", "CAGR esperado 3a": "{:.1%}", "Score": "{:.0f}", "Entrada ≤": "{:.2f}", "Venta ≥": "{:.2f}"}
    st.subheader("Oportunidades de compra")
    buys = R.screener[R.screener["Acción"].str.startswith("COMPRAR")] if len(R.screener) else R.screener
    st.dataframe(buys.style.format(fmt, na_rep="N/D"), hide_index=True, width="stretch") if len(buys) else st.info("Sin oportunidades que cumplan los umbrales. No se fuerzan compras.")
    st.subheader("Señales de venta en tu cartera")
    sells = R.screener[(R.screener["En cartera"]) & (R.screener["Acción"].str.startswith("VENDER"))] if len(R.screener) else R.screener
    st.dataframe(sells.style.format(fmt, na_rep="N/D"), hide_index=True, width="stretch") if len(sells) else st.success("Ninguna acción de tu cartera tiene señal de venta.")
    st.caption("Compra: precio ≤ valor intrínseco × (1 − margen exigido) y score ≥ 75 (alta convicción: score ≥ 82 y margen +10 pp). "
               "Venta: precio > valor intrínseco +20%, score < 55 (reducir) o < 45 (salir). Nunca se vende solo porque bajó el precio.")
    hist = store.load_alert_history()
    if len(hist):
        st.subheader("¿Aciertan las señales? (vs S&P 500)")
        st.caption("Para cada alerta guardada en modo en vivo: retorno relativo al S&P 500 a 21, 63 y 126 días hábiles (≈1, 3 y 6 meses). "
                   "Una compra acierta si le gana al S&P; una venta acierta si el S&P le gana a la acción. Con pocas alertas medidas, el porcentaje no es concluyente.")
        if st.button("Medir acierto de las señales"):
            with st.spinner("Descargando historia de precios…"):
                st.session_state["sig_track"] = ledger.signals_hit_rate(hist, data.Market(mode).history_long(sorted(set(hist["Ticker"].astype(str))) + ["SPY"], years=3))
        tr = st.session_state.get("sig_track")
        if tr is not None:
            det, summ = tr
            if len(summ):
                st.dataframe(summ.style.format({c: "{:.0%}" for c in summ.columns if c.startswith("Acierto")} | {c: "{:+.1%}" for c in summ.columns if c.startswith("Rel.")}, na_rep="—"),
                             hide_index=True, width="stretch")
                with st.expander(f"Detalle ({len(det)} alertas)"):
                    st.dataframe(det.style.format({c: "{:+.1%}" for c in det.columns if c.startswith("Rel.")}, na_rep="—"), hide_index=True, width="stretch")
            else:
                st.info("Aún no hay alertas con historia suficiente para medir.")
        st.subheader("Historial de alertas (modo en vivo)")
        st.dataframe(hist.sort_values("fecha", ascending=False), hide_index=True, width="stretch")
