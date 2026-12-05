"""Pestaña «Caza de oportunidades»."""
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
    st.subheader("Caza de oportunidades: catalizadores con entrada, objetivo y stop")
    st.caption("Capital ADICIONAL al portafolio core. Busca revisiones de estimaciones al alza, sorpresas en resultados, upgrades y alzas de precio objetivo, momentum, noticias y compras de insiders. "
               "Cada idea exige calidad fundamental mínima, R/R ≥ 2 y precio sobre su MM50.")
    k = st.columns(4)
    k[0].metric("Capital para caza", f"USD {cm['budget']:,.0f}")
    k[1].metric("Invertido tras órdenes", f"USD {cm['invested']:,.0f}")
    k[2].metric("Retorno esperado sleeve", f"{cm['er']:.1f}%", f"{cm['er_low']:.1f}% con 35% de acierto", delta_color="off")
    k[3].metric("Ideas analizadas", len(R.caza_ideas))
    ctr = R.caza_trades
    st.markdown("**Órdenes tácticas**")
    if len(ctr):
        st.dataframe(ctr.style.format({"Monto USD": "{:,.0f}", "Objetivo": "{:.2f}", "Stop": "{:.2f}"})
                     .map(lambda v: "color:#15803d;font-weight:600" if v == "COMPRA TÁCTICA" else ("color:#b91c1c;font-weight:600" if str(v).startswith(("VENDER", "TOMAR")) else ""), subset=["Acción"]),
                     hide_index=True, width="stretch", column_config={"Sustento": st.column_config.TextColumn(width="large")})
        if st.button("Aprobar y registrar órdenes tácticas"):
            for t in ctr.to_dict("records"):
                store.append_log("Caza aprobada", f"{t['Acción']} {t['Ticker']} USD {t['Monto USD']:,.0f} · objetivo {t['Objetivo']:.2f} · stop {t['Stop']:.2f}", t["Sustento"])
            st.success("Registradas. Al comprar, agrégalas en 'Mis posiciones' con estrategia = caza y la fecha de entrada.")
    else:
        st.info("Hoy ninguna idea cumple todos los filtros. No se fuerzan entradas: el capital queda como munición.")
    ci = R.caza_ideas
    if len(ci):
        flt = st.multiselect("Filtrar por acción", ["COMPRA TÁCTICA", "MANTENER", "TOMAR UTILIDAD 50%", "VENDER", "VIGILAR", "DESCARTAR"], default=["COMPRA TÁCTICA", "MANTENER", "TOMAR UTILIDAD 50%", "VENDER", "VIGILAR"])
        v = ci[ci["Acción"].isin(flt)] if flt else ci
        st.dataframe(v.style.format({"Precio": "{:.2f}", "Catalizadores": "{:.0f}", "Calidad": "{:.0f}", "Objetivo": "{:.2f}", "Stop": "{:.2f}", "R/R": "{:.1f}",
                                     "Potencial": "{:+.0%}", "Riesgo al stop": "{:.0%}", "Esperado por operación": "{:+.1%}"}, na_rep="N/D")
                     .background_gradient(subset=["Catalizadores"], cmap="RdYlGn", vmin=35, vmax=85), hide_index=True, width="stretch", height=460)
        st.markdown("**Noticias de las ideas principales**")
        for t in list(v["Ticker"])[:8]:
            cs = R.catalysts.get(t)
            if cs and cs["news"]:
                with st.expander(f"{t} · catalizadores {cs['total']:.0f} · próximos resultados {cs.get('next_earnings') or 'N/D'}"):
                    for n in cs["news"][:8]:
                        st.markdown(f"- {n.get('date') or ''} · " + (f"[{n['title']}]({n['url']})" if n.get("url") else n["title"]) + (f" · _{n.get('source')}_" if n.get("source") else ""))
    st.caption(f"Reglas de salida: stop inicial {K.CAZA_STOP_RANGE[0]*100:.0f}–{K.CAZA_STOP_RANGE[1]*100:.0f}% según volatilidad · al objetivo vender 50% y subir stop al costo · stop móvil cuando la ganancia supera 2× el stop · "
               f"vender si el catalizador cae bajo 45 · stop de tiempo {K.CAZA_TIME_STOP_DAYS} días. Retorno esperado = acierto × potencial − (1 − acierto) × stop, × {K.CAZA_TRADES_PER_YEAR} rotaciones/año (supuestos).")
