"""Pestaña «Análisis de activos»."""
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
    from cio_app import macro as MC
    from plotly.subplots import make_subplots
    st.subheader("Análisis técnico y fundamental de activos base")
    st.caption("Cobre y USD/CLP como base, más metales, petróleo, litio, dólar global, tasas e índices. Precios: Yahoo Finance · macro: FRED. "
               "El cobre se muestra en USD/t con el futuro COMEX como referencia diaria y el precio mensual del FMI (base LME) para medir la diferencia COMEX–LME.")

    @st.cache_data(show_spinner=False, ttl=K.PRICE_TTL_MIN * 60)
    def _sum(mode):
        return MC.summary(mode)

    @st.cache_data(show_spinner=False, ttl=K.PRICE_TTL_MIN * 60)
    def _an(key, mode):
        return MC.analyze(key, mode)

    with st.spinner("Calculando el tablero de activos…"):
        sm = _sum(mode)
    if len(sm):
        show = sm.drop(columns=[c for c in ["_key"] if c in sm])
        st.dataframe(show.style.format({"Precio": "{:,.2f}", "1 mes": "{:+.1%}", "3 meses": "{:+.1%}", "12 meses": "{:+.1%}", "RSI": "{:.0f}", "Vs valor justo": "{:+.1%}"}, na_rep="N/D")
                     .map(lambda v: "color:#15803d;font-weight:600" if str(v).startswith("Alcista") else ("color:#b91c1c;font-weight:600" if str(v).startswith("Bajista") else ""), subset=["Técnico"]),
                     hide_index=True, width="stretch")
    key = st.selectbox("Activo a analizar", list(MC.ASSETS), format_func=lambda k: MC.ASSETS[k]["name"])
    A = _an(key, mode)
    if not A["ok"]:
        st.error(A["msg"])
    else:
        T = A["tech"]
        st.markdown(f"### {A['name']}")
        st.markdown(f"**{A['verdict']}** · dato al {A['asof']}")
        c = st.columns(6)
        c[0].metric("Precio", f"{T['price']:,.2f}", f"{T['ret1m']*100:+.1f}% 1m" if T["ret1m"] is not None else None)
        c[1].metric("Técnico", T["label"])
        c[2].metric("RSI 14", f"{T['rsi']:.0f}")
        c[3].metric("Soporte", f"{T['sup'][0]:,.2f}" if T["sup"] else "N/D", f"{T['sup'][1]:,.2f}" if len(T["sup"]) > 1 else None, delta_color="off")
        c[4].metric("Resistencia", f"{T['res'][0]:,.2f}" if T["res"] else "N/D", f"{T['res'][1]:,.2f}" if len(T["res"]) > 1 else None, delta_color="off")
        fv = A["fv"]
        c[5].metric("Valor justo (modelo)", f"{fv['fair']:,.2f}" if fv else "N/D", f"precio {fv['gap']*100:+.1f}%" if fv else None, delta_color="off")
        s = A["series"].tail(400); ser = T["series"]
        fig = make_subplots(rows=3, cols=1, shared_xaxes=True, row_heights=[0.6, 0.2, 0.2], vertical_spacing=0.03)
        fig.add_trace(go.Scatter(x=s.index, y=s, name="Precio", line=dict(color="#111", width=1.6)), 1, 1)
        for n, col in [(50, "#86a2cc"), (200, "#ff4f00")]:
            fig.add_trace(go.Scatter(x=s.index, y=A["series"].rolling(n).mean().reindex(s.index), name=f"MM{n}", line=dict(color=col, width=1.2)), 1, 1)
        fig.add_trace(go.Scatter(x=s.index, y=ser["bb_up"].reindex(s.index), name="Bollinger", line=dict(color="#bbb", width=0.8, dash="dot")), 1, 1)
        fig.add_trace(go.Scatter(x=s.index, y=ser["bb_lo"].reindex(s.index), showlegend=False, line=dict(color="#bbb", width=0.8, dash="dot")), 1, 1)
        for y in T["sup"]: fig.add_hline(y=y, line_dash="dash", line_color="#15803d", opacity=0.6, row=1, col=1)
        for y in T["res"]: fig.add_hline(y=y, line_dash="dash", line_color="#b91c1c", opacity=0.6, row=1, col=1)
        fig.add_trace(go.Scatter(x=s.index, y=ser["rsi"].reindex(s.index), name="RSI", line=dict(color="#7c3aed", width=1)), 2, 1)
        fig.add_hline(y=70, line_dash="dot", line_color="#b91c1c", row=2, col=1); fig.add_hline(y=30, line_dash="dot", line_color="#15803d", row=2, col=1)
        fig.add_trace(go.Bar(x=s.index, y=(ser["macd"] - ser["macd_sig"]).reindex(s.index), name="MACD hist.", marker_color="#9aa0a6"), 3, 1)
        fig.add_trace(go.Scatter(x=s.index, y=ser["macd"].reindex(s.index), name="MACD", line=dict(color="#111", width=1)), 3, 1)
        fig.add_trace(go.Scatter(x=s.index, y=ser["macd_sig"].reindex(s.index), name="Señal", line=dict(color="#ff4f00", width=1)), 3, 1)
        fig.update_layout(height=620, margin=dict(t=10, b=10, l=10, r=10), legend=dict(orientation="h"))
        st.plotly_chart(fig, width="stretch")
        st.markdown("**Lectura técnica:** " + "; ".join(T["why"]) + f". ATR aprox. {T['atr']:,.2f} · rango 52 semanas {T['lo52']:,.2f}–{T['hi52']:,.2f}.")
        g1, g2 = st.columns(2)
        with g1:
            st.markdown("**Drivers fundamentales**")
            st.dataframe(A["drivers"].style.format({"Corr 3m": "{:+.2f}", "Corr 1a": "{:+.2f}", "Beta 1a": "{:+.2f}", "Ret 3m driver": "{:+.1%}"}, na_rep="N/D"), hide_index=True, width="stretch")
            for n in A["notes"]:
                st.write("• " + n)
        with g2:
            if fv:
                st.markdown(f"**Precio vs valor justo** (R² {fv['r2']:.2f})")
                f2 = go.Figure([go.Scatter(x=fv["hist"].index, y=fv["hist"][cc], name=cc) for cc in fv["hist"].columns])
                f2.update_layout(height=300, margin=dict(t=10, b=10, l=10, r=10), legend=dict(orientation="h"))
                st.plotly_chart(f2, width="stretch")
                st.caption("Variables del modelo: " + ", ".join(k for k in fv["coef"] if k != "const") + ". Un desvío mayor a ±1 desviación estándar sugiere que el precio se alejó de sus fundamentos.")
            ex = A["extra"]
            if key == "cobre" and "lme_daily" in ex:
                k4 = st.columns(3)
                k4[0].metric("LME contado", f"{ex['lme_cash']:,.0f}", f"3 meses {ex['lme_m3']:,.0f}", delta_color="off")
                k4[1].metric("Inventarios LME (t)", f"{ex['lme_stock']:,.0f}", f"{ex['stock_chg1m']*100:+.1f}% 1m" if ex.get("stock_chg1m") is not None else None, delta_color="inverse")
                k4[2].metric("COMEX vs LME", f"{ex['comex_spread']*100:+.1f}%" if ex.get("comex_spread") is not None else "N/D")
                ld = ex["lme_daily"]
                f4 = make_subplots(specs=[[{"secondary_y": True}]])
                f4.add_trace(go.Bar(x=ld.index, y=ld["stock"], name="Inventarios LME (t)", marker_color="#d6d8dc"), secondary_y=True)
                f4.add_trace(go.Scatter(x=ld.index, y=ld["cash"], name="LME contado (USD/t)", line=dict(color="#ff4f00", width=1.5)), secondary_y=False)
                f4.update_layout(height=280, margin=dict(t=10, b=10, l=10, r=10), legend=dict(orientation="h"))
                st.plotly_chart(f4, width="stretch")
            elif key == "cobre" and "lme_series" in ex:
                st.markdown(f"**Referencia LME (FMI mensual)** · último {ex['lme_month']}: USD {ex['lme_value']:,.0f}/t" + (f" · COMEX vs LME {ex['comex_vs_lme']*100:+.1f}%" if ex.get("comex_vs_lme") is not None else ""))
                f3 = go.Figure([go.Scatter(x=ex["lme_series"].index, y=ex["lme_series"], name="FMI (base LME)", line=dict(color="#ff4f00")),
                                go.Scatter(x=A["series"].resample("ME").mean().tail(36).index, y=A["series"].resample("ME").mean().tail(36), name="COMEX promedio mensual", line=dict(color="#111"))])
                f3.update_layout(height=260, margin=dict(t=10, b=10, l=10, r=10), legend=dict(orientation="h"))
                st.plotly_chart(f3, width="stretch")
            if key == "usdclp" and "diff" in ex:
                k3 = st.columns(3); k3[0].metric("TPM Chile", f"{ex['tpm']:.2f}%"); k3[1].metric("Fed funds", f"{ex['fed']:.2f}%"); k3[2].metric("Diferencial", f"{ex['diff']:+.2f} pp")
        if A["errors"]:
            with st.expander("Avisos de datos"):
                st.write(A["errors"])
