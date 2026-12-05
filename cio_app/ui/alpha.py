"""Pestaña «Estrategia Alpha»."""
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
    st.subheader("Estrategia Alpha: 20 acciones, equiponderada, rebalanceo mensual")
    st.caption("Es el tipo de estrategia que explica los resultados de ProPicks y Alpha Picks: 100% acciones, concentrada, que rota cada mes hacia las de mejor ranking multifactor "
               "(Momentum 25 · Revisiones 20 · Calidad 20 · Valor 20 · Crecimiento 15). Úsala como satélite o como cartera completa del perfil Máximo crecimiento.")
    sel = R.alpha_sel
    if sel and len(sel["picks"]):
        c1, c2, c3 = st.columns(3)
        c1.metric("Acciones", len(sel["picks"])); c2.metric("Entran este mes", len(sel["enter"])); c3.metric("Salen este mes", len(sel["exit"]))
        if sel["enter"] or sel["exit"]:
            st.markdown("**Cambios del mes**")
            st.dataframe(pd.DataFrame([{"Acción": "ENTRA", **e} for e in sel["enter"]] + [{"Acción": "SALE", **x} for x in sel["exit"]]), hide_index=True, width="stretch",
                         column_config={"Sustento": st.column_config.TextColumn(width="large")})
        pk = sel["picks"][["Rank", "Ticker", "Empresa", "Sector", "Precio", "Score Alpha", "Momentum", "Revisiones", "Calidad", "Valor", "Crecimiento", "Peso %", "Sustento"]]
        st.dataframe(pk.style.format({"Precio": "{:.2f}", "Score Alpha": "{:.0f}", "Momentum": "{:.0f}", "Revisiones": "{:.0f}", "Calidad": "{:.0f}", "Valor": "{:.0f}", "Crecimiento": "{:.0f}", "Peso %": "{:.1f}"})
                     .background_gradient(subset=["Momentum", "Revisiones", "Calidad", "Valor", "Crecimiento"], cmap="RdYlGn", vmin=0, vmax=100), hide_index=True, width="stretch", height=520)
        st.caption("Para seguirla: registra sus acciones en 'Mis posiciones' con estrategia = alpha. Cada mes la app te dirá cuáles entran y salen. Una acción en cartera se mantiene mientras siga en el top 40 (menos rotación y costos).")
    st.markdown("### Backtest contra el S&P 500")
    b1, b2, b3 = st.columns(3)
    yrs = b1.slider("Años", 3, 12, 10)
    rf = b2.toggle("Filtro de régimen (bajo MM200 del S&P: 30% invertido)", value=True)
    if b3.button("Correr backtest"):
        with st.spinner("Descargando historia y simulando… (puede tardar 1–2 minutos la primera vez)"):
            st.session_state["bt"] = engine.run_backtest(mode, rf, yrs)
    bt = st.session_state.get("bt")
    if bt:
        if not bt.get("ok"):
            st.error(bt.get("msg"))
        else:
            if mode == "demo":
                st.warning("Backtest sobre datos SIMULADOS: los números no significan nada; solo prueban que el motor funciona.")
            S, B = bt["strategy"], bt["bench"]
            m = st.columns(5)
            m[0].metric("CAGR estrategia", f"{S['CAGR']*100:.1f}%", f"{bt['excess_cagr']*100:+.1f} pp vs S&P")
            m[1].metric("CAGR S&P 500", f"{B['CAGR']*100:.1f}%")
            m[2].metric("Máx. caída", f"{S['Máx. caída']*100:.0f}%", f"S&P {B['Máx. caída']*100:.0f}%", delta_color="off")
            m[3].metric("Sharpe", f"{S['Sharpe']:.2f}", f"S&P {B['Sharpe']:.2f}", delta_color="off")
            m[4].metric("Meses ganando al S&P", f"{bt['hit_months']*100:.0f}%")
            fig = go.Figure([go.Scatter(x=bt["curve"].index, y=bt["curve"][c], name=c) for c in bt["curve"].columns])
            fig.update_layout(height=380, yaxis_type="log", margin=dict(t=10, b=10, l=10, r=10), legend=dict(orientation="h"))
            st.plotly_chart(fig, width="stretch")
            st.caption(f"{bt['months']} meses · universo {bt['universe']} acciones · rotación mensual {bt['turnover']*100:.0f}% · exposición promedio {bt['avg_exposure']*100:.0f}% · "
                       f"peor 12m relativo {bt['worst_12m_rel']*100:+.0f} pp, mejor {bt['best_12m_rel']*100:+.0f} pp. Costos: 10 pb por lado.")
            st.info("Cómo leerlo: el backtest usa solo factores de precio (momentum 12-1, baja volatilidad, cercanía al máximo de 52 semanas), porque yfinance no entrega fundamentales históricos. "
                    "Tiene sesgo de supervivencia: usa las acciones que existen HOY, lo que infla el resultado. Si aun así no supera al S&P de forma consistente, no hay ventaja real. "
                    "Lo mismo vale para cualquier backtest publicitado, incluido el de ProPicks.")
