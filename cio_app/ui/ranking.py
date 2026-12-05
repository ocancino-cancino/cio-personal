"""Pestaña «Ranking de mercado»."""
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
    from cio_app import screen as SCR
    st.subheader("Ranking de mercado: EE.UU., Chile y ETFs")
    st.caption("Ordena acciones y ETFs por score y les asigna una señal. Cada fila muestra la fecha de su último precio y las alertas de calidad del dato: no operes sobre filas con alertas sin verificar el precio en tu broker.")
    c1, c2, c3 = st.columns([2, 1, 1])
    mk = c1.multiselect("Mercados", ["us", "cl", "etf"], default=["us", "cl", "etf"], format_func={"us": "EE.UU. (S&P 500 + universo)", "cl": "Chile (Bolsa de Santiago)", "etf": "ETFs"}.get)
    dn = c2.number_input("Acciones a analizar a fondo", 40, 600, 160, 20, help="Se descargan precios de todo el universo y fundamentales de las de mejor y peor momentum. Más = más lento la primera vez.")
    if c3.button("Correr screener", type="primary"):
        with st.spinner("Descargando precios y fundamentales… (la primera vez puede tardar varios minutos; luego queda en caché por el día)"):
            st.session_state["scr"] = SCR.run_screen(mode, tuple(mk), int(dn))
    sr = st.session_state.get("scr")
    if sr:
        tb = sr["table"]
        st.caption(f"Datos al {sr['asof']} · universo {sr['n_universe']} · analizadas a fondo {sr['n_deep']} acciones · USD/CLP {sr['clp']:.1f}" if sr.get("clp") else f"Datos al {sr['asof']}")
        if sr["mode"] == "demo":
            st.warning("DATOS SIMULADOS: los precios y sectores no son reales.")
        if len(tb):
            f1, f2, f3 = st.columns(3)
            fm = f1.multiselect("Filtrar mercado", sorted(tb["Mercado"].unique()))
            fs = f2.multiselect("Filtrar señal", ["COMPRAR", "COMPRAR POR TRAMOS", "MANTENER", "ESPERAR", "VENDER / REDUCIR", "VENTA CORTA (candidata)", "EVITAR"])
            only_ok = f3.toggle("Ocultar filas con alertas de datos", value=False)
            v = tb.copy()
            if fm: v = v[v["Mercado"].isin(fm)]
            if fs: v = v[v["Señal"].isin(fs)]
            if only_ok: v = v[v["Alertas de datos"] == ""]
            fmt2 = {"Precio": "{:,.2f}", "Precio USD": "{:,.2f}", "Score": "{:.0f}", "Momentum 12-1m": "{:+.0%}", "Ret 3m": "{:+.0%}", "Valor intrínseco": "{:,.2f}", "Upside": "{:+.0%}"}
            colr = lambda x: ("color:#15803d;font-weight:600" if str(x).startswith("COMPRAR") else "color:#b91c1c;font-weight:600" if str(x).startswith(("VENDER", "VENTA CORTA")) else "color:#92400e" if x == "EVITAR" else "")
            st.dataframe(v.style.format(fmt2, na_rep="N/D").map(colr, subset=["Señal"]).background_gradient(subset=["Score"], cmap="RdYlGn", vmin=20, vmax=85),
                         hide_index=True, width="stretch", height=520, column_config={"Sustento": st.column_config.TextColumn(width="large")})
            a1, a2, a3 = st.columns(3)
            a1.metric("Para comprar", int(v["Señal"].str.startswith("COMPRAR").sum()))
            a2.metric("Para vender / reducir", int((v["Señal"] == "VENDER / REDUCIR").sum()))
            a3.metric("Candidatas a venta corta", int(v["Señal"].str.startswith("VENTA CORTA").sum()))
            st.error("Venta corta: la pérdida potencial es ilimitada, hay costo de préstamo de acciones y requiere cuenta con margen. "
                     "Tu IPS actual prohíbe el margen, así que estas filas son solo informativas hasta que apruebes una enmienda. "
                     "Criterio de candidata: score ≤ 40, bajo su MM200, momentum 12-1m < -5%, precio > 15% sobre su valor intrínseco y capitalización ≥ USD 2.000M.")
        if sr["missing"]:
            with st.expander(f"Sin datos ({len(sr['missing'])} tickers)"):
                st.write(", ".join(sr["missing"]))
