"""Pestaña «Ficha de acción»."""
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
    opts = sorted(s["ticker"] for s in R.stocks)
    cc = st.columns([2, 2, 3])
    pick = cc[0].selectbox("Acción del universo", opts) if opts else None
    custom = cc[1].text_input("…u otro ticker (ej. AAPL, SQM)").strip().upper()
    sel = custom or pick
    an = next((s for s in R.stocks if s["ticker"] == sel), None)
    if sel and an is None:
        mk = data.Market(mode); h = mk.history([sel])
        if sel in h:
            an = analyze_stock(sel, h[sel], mk.info(sel, float(h[sel].iloc[-1])), held=sel in set(holdings["ticker"]))
            R.histories[sel] = h[sel]
        else:
            st.error(f"No se encontraron datos para {sel}.")
    if an:
        t, vl, sc, sg = an["tech"], an["val"], an["score"], an["signal"]
        st.markdown(f"### {an['name']} ({an['ticker']}) · {an['sector']}")
        color = "b-green" if sg["action"].startswith("COMPRAR") else "b-red" if sg["action"].startswith(("VENDER", "EVITAR")) else "b-amber"
        st.markdown(f'<span class="badge {color}">{sg["action"]}</span> &nbsp; {sg["category"]} · Score **{sc["total"]:.0f}/100**', unsafe_allow_html=True)
        st.caption("Fuente de fundamentales: " + str(an["info"].get("_fund_source", "Yahoo Finance")) + ("  ·  ⚠ " + "; ".join(an["info"].get("_fund_flags")) if an["info"].get("_fund_flags") else ""))
        m = st.columns(6)
        m[0].metric("Precio", f"{t['price']:.2f}")
        m[1].metric("Valor intrínseco", f"{vl['iv']:.2f}" if vl["iv"] else "N/D", f"{vl['upside']*100:+.0f}%" if vl["upside"] is not None else None)
        m[2].metric("Comprar bajo", f"{sg['entry']:.2f}" if sg["entry"] else "N/D")
        m[3].metric("Vender sobre", f"{sg['exit']:.2f}" if sg["exit"] else "N/D")
        m[4].metric("CAGR esperado 3a", f"{vl['cagr3y']*100:.1f}%" if vl["cagr3y"] is not None else "N/D")
        m[5].metric("Crec. implícito en precio", f"{vl['implied_growth']*100:.1f}%" if vl["implied_growth"] is not None else "N/D", help="Reverse DCF: crecimiento anual del FCF por 5 años que justifica el precio actual.")
        s = R.histories.get(an["ticker"])
        if s is not None:
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=s.index, y=s, name="Precio", line=dict(color="#111", width=1.6)))
            fig.add_trace(go.Scatter(x=s.index, y=s.rolling(50).mean(), name="MM50", line=dict(color="#86a2cc", width=1)))
            fig.add_trace(go.Scatter(x=s.index, y=s.rolling(200).mean(), name="MM200", line=dict(color="#ff4f00", width=1.2)))
            if sg["entry"]: fig.add_hline(y=sg["entry"], line_dash="dot", line_color="#15803d", annotation_text="Zona de compra")
            if sg["exit"]: fig.add_hline(y=sg["exit"], line_dash="dot", line_color="#b91c1c", annotation_text="Zona de venta")
            fig.update_layout(height=380, margin=dict(t=10, b=10, l=10, r=10), legend=dict(orientation="h"))
            st.plotly_chart(fig, width="stretch")
        g1, g2 = st.columns(2)
        with g1:
            st.markdown("**Desglose del score**")
            parts = pd.DataFrame([{"Factor": k, "Peso": WEIGHTS[k], "Puntaje": v} for k, v in sc["parts"].items()])
            st.dataframe(parts, hide_index=True, width="stretch", column_config={"Puntaje": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f")})
            st.markdown("**Por qué esta señal**: " + "; ".join(sg["why"]) + f". _{sg['timing']}._")
            if sc["flags"]: st.error("Alertas: " + "; ".join(sc["flags"]))
        with g2:
            st.markdown("**Escenarios de valoración (DCF)**")
            sce = vl["scenarios"]
            st.dataframe(pd.DataFrame([{"Escenario": n, "Valor por acción": sce[k], "Potencial": (sce[k] / t["price"] - 1) if sce[k] else None}
                                       for n, k in [("Bajista", "bear"), ("Base", "base"), ("Alcista", "bull")]]).style.format({"Valor por acción": "{:.2f}", "Potencial": "{:+.0%}"}, na_rep="N/D"),
                         hide_index=True, width="stretch")
            nd = vl.get("net_debt_ps") or 0
            st.caption(f"Método: {vl['method']} · WACC {vl['wacc']*100:.1f}% · crecimiento base {vl['growth']*100:.1f}% · terminal {K.TERMINAL_GROWTH*100:.1f}%. "
                       + (f"DCF ajustado por {'deuda neta' if nd > 0 else 'caja neta'} de {abs(nd):,.2f} por acción. " if vl.get("nd_adjusted") else "Sin ajuste por deuda neta (financiera o sin datos). ")
                       + "Rangos, no precisión.")
            info = an["info"]
            def g(k, pct=False, x=False):
                val = info.get(k)
                if val is None: return "N/D"
                return f"{val*100:.1f}%" if pct else (f"{val:.1f}x" if x else f"{val:,.2f}")
            st.dataframe(pd.DataFrame([["P/E", g("trailingPE", x=True)], ["Forward P/E", g("forwardPE", x=True)], ["P/B", g("priceToBook", x=True)],
                                       ["EV/EBITDA", g("enterpriseToEbitda", x=True)], ["FCF yield", f"{sc['fcf_yield']*100:.1f}%" if sc["fcf_yield"] is not None else "N/D"],
                                       ["ROE", g("returnOnEquity", True)], ["Margen operacional", g("operatingMargins", True)], ["Crec. ingresos", g("revenueGrowth", True)],
                                       ["Crec. utilidades", g("earningsGrowth", True)], ["Deuda/Patrimonio", g("debtToEquity")], ["Deuda neta/EBITDA", f"{sc['nd_ebitda']:.1f}x" if sc["nd_ebitda"] is not None else "N/D"],
                                       ["Beta", g("beta")], ["Precio objetivo consenso", g("targetMeanPrice")]], columns=["Indicador", "Valor"]), hide_index=True, width="stretch")
        cs = R.catalysts.get(an["ticker"])
        if cs:
            st.markdown(f"**Catalizadores: {cs['total']:.0f}/100** · próximos resultados {cs.get('next_earnings') or 'N/D'}")
            cc1, cc2 = st.columns(2)
            cc1.dataframe(pd.DataFrame([{"Factor": k2, "Puntaje": v2, "Detalle": cs["desc"][k2]} for k2, v2 in cs["parts"].items()]), hide_index=True, width="stretch",
                          column_config={"Puntaje": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f")})
            with cc2:
                for n in cs["news"][:8]:
                    st.markdown(f"- {n.get('date') or ''} · " + (f"[{n['title']}]({n['url']})" if n.get("url") else n["title"]))
        st.markdown("**Pregúntale al analista**")
        if ai.available():
            q = st.text_input("Pregunta sobre esta acción (vacío = tesis completa)")
            if st.button("Analizar con Claude"):
                with st.spinner("Analizando…"):
                    try: st.markdown(ai.stock_brief(an, q))
                    except Exception as e: st.error(f"Error: {e}")
        else:
            st.caption("Configura ANTHROPIC_API_KEY para conversar con Claude sobre cada acción (ver README).")
