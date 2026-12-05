"""Pestaña «Portafolio y rebalanceo»."""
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
    left, right = st.columns([1, 1])
    with left:
        st.subheader("Asignación objetivo")
        tg = R.target
        fig = go.Figure(go.Pie(labels=tg["Ticker"], values=tg["Peso objetivo %"], hole=.55, sort=False, textinfo="label+percent"))
        fig.update_layout(height=360, margin=dict(t=10, b=10, l=10, r=10), showlegend=False)
        st.plotly_chart(fig, width="stretch")
    with right:
        st.subheader("Por clase de activo: actual vs objetivo")
        cur_cls = R.current.groupby("Clase")["Valor"].sum() / R.metrics["total_current"] * 100 if R.metrics["total_current"] else pd.Series(dtype=float)
        tgt_cls = pd.Series({K.CLASSES[k]: v for k, v in R.class_target.items() if v > 0.01})
        dfc = pd.DataFrame({"Actual %": cur_cls, "Objetivo %": tgt_cls}).fillna(0)
        fig2 = go.Figure([go.Bar(name="Actual", y=dfc.index, x=dfc["Actual %"], orientation="h", marker_color="#9aa0a6"),
                          go.Bar(name="Objetivo", y=dfc.index, x=dfc["Objetivo %"], orientation="h", marker_color="#ff4f00")])
        fig2.update_layout(barmode="group", height=360, margin=dict(t=10, b=10, l=10, r=10), legend=dict(orientation="h"))
        st.plotly_chart(fig2, width="stretch")

    st.subheader("Órdenes propuestas: qué entra, qué sale y por qué")
    if len(R.trades):
        st.dataframe(R.trades.style.format({"Monto USD": "{:,.0f}", "Unidades aprox.": "{:,.2f}", "Peso actual %": "{:.1f}", "Peso objetivo %": "{:.1f}",
                                            "Ganancia realizada est. USD": "{:+,.0f}", "Impuesto est. USD": "{:,.0f}"}, na_rep="—")
                     .map(lambda v: "color:#b91c1c;font-weight:600" if v in ("SALE", "REDUCE") else ("color:#15803d;font-weight:600" if v in ("ENTRA", "AUMENTA") else ""), subset=["Acción"]),
                     width="stretch", hide_index=True, column_config={"Sustento": st.column_config.TextColumn(width="large")})
        st.caption(f"Rotación total USD {R.metrics['turnover']:,.0f} · costo estimado USD {R.metrics['est_cost']:,.0f} · impuesto estimado sobre ganancias realizadas USD {R.metrics.get('est_tax', 0):,.0f} "
                   f"(acciones .SN con presencia bursátil: {K.TAX_RATE_CL_107*100:.0f}% único; resto: tu tasa marginal de Global Complementario, {K.TAX_MARGINAL_RATE*100:.0f}% en config.py). "
                   "Estimación en USD con tu costo medio: valida con tu asesor tributario. Para renta variable nueva se sugiere entrar en 3 tramos (40/30/30).")
        if "Impuesto est. USD" in R.trades:
            heavy = R.trades[(R.trades["Impuesto est. USD"].fillna(0) > R.trades["Monto USD"].abs() * K.TAX_WARN_PCT / 100)]
            for t in heavy.to_dict("records"):
                st.warning(f"{t['Ticker']}: vender cuesta unos USD {t['Impuesto est. USD']:,.0f} en impuestos estimados. "
                           "Considera rebalancear con aportes nuevos en vez de vender, o vender en otro año tributario.")
        if st.button("Aprobar y registrar estas órdenes"):
            for t in R.trades.itertuples():
                store.append_log("Orden aprobada", f"{t[1]} {t.Ticker} USD {t[4]:,.0f}", t.Sustento)
            st.success("Órdenes registradas. Ejecútalas en tus brokers y luego actualiza 'Mis posiciones'.")
    else:
        st.info("No hay órdenes: el portafolio está dentro de sus bandas y no hay señales que justifiquen cambios.")

    st.subheader("Pruebas de estrés")
    rows = []
    for n in K.STRESS:
        rows.append({"Escenario": n, "Actual %": (R.metrics["before"]["stress"][n] if R.metrics["before"] else None), "Objetivo %": a["stress"][n],
                     "Objetivo USD": a["stress"][n] / 100 * R.metrics["total_after"]})
    st.dataframe(pd.DataFrame(rows).style.format({"Actual %": "{:.1f}", "Objetivo %": "{:.1f}", "Objetivo USD": "{:,.0f}"}, na_rep="—"), hide_index=True, width="stretch")
    st.caption("Shocks por clase = supuestos propios del analista (config.py). Sirven para comparar, no para predecir.")

    st.subheader("Rotación de fondos por clase")
    if len(R.fund_table):
        ft = R.fund_table.drop(columns=["_class"])
        st.dataframe(ft.style.format({"Mom 12-1m": "{:+.1%}", "Ret 6m": "{:+.1%}", "Vol": "{:.1%}", "TER %": "{:.2f}", "Score": "{:.0f}"}, na_rep="N/D"),
                     hide_index=True, width="stretch")
        st.caption(f"Un fondo reemplaza al actual solo si su score lo supera por {K.FUND_SWITCH_MIN_GAP}+ puntos (evita rotación excesiva). TER aprox.: verificar con el emisor.")
    lev = R.regime
    st.subheader("Sleeve apalancado (UPRO)")
    st.write(f"S&P sobre MM200: **{'Sí' if lev['spx_above200'] else 'No'}** · VIX < 20: **{'Sí' if (lev['vix'] or 99) < 20 else 'No'}** · "
             f"Fed sin sesgo alcista: **{'No' if lev['fed_hawkish'] else 'Sí'}** → {'HABILITADO (solo perfil agresivo, 8%)' if lev['leverage_ok'] else 'NO habilitado: 0%'}")
