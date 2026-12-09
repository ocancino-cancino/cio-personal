"""Pestaña «Panel»."""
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
    _agenda(mode)
    with st.expander("Descargar informe en PDF para cliente", expanded=False):
        from cio_app import report_pdf as RP, macro as MC
        c1, c2 = st.columns([2, 1])
        cli = c1.text_input("Nombre del cliente (opcional)", key="pdf_cli")
        inc = c2.multiselect("Activos a incluir", list(MC.ASSETS), default=["cobre", "usdclp"], format_func=lambda k: MC.ASSETS[k]["name"], key="pdf_assets")
        use_ai = st.toggle("Redactar el resumen ejecutivo con Claude", value=False, disabled=not ai.available(),
                           help="Requiere ANTHROPIC_API_KEY. Sin ella, el resumen se redacta automáticamente con los datos del portafolio.")
        if st.button("Generar informe PDF", type="primary"):
            with st.spinner("Preparando el informe…"):
                try:
                    assets = [MC.analyze(k, mode) for k in inc]
                    txt = None
                    if use_ai:
                        try:
                            txt = ai.client_summary(R)
                        except Exception as e:
                            st.warning(f"Claude no disponible ({e}); se usa el resumen automático.")
                    st.session_state["pdf"] = RP.build(R, cli.strip(), assets, ai_text=txt)
                except Exception as e:
                    st.error(f"No se pudo generar el informe: {e}")
        if st.session_state.get("pdf"):
            st.download_button("Descargar PDF", st.session_state["pdf"], file_name=f"informe_portafolio_{R.asof}{('_' + st.session_state.get('pdf_cli','').strip().replace(' ', '_')) if st.session_state.get('pdf_cli') else ''}.pdf",
                               mime="application/pdf")
            st.caption("Incluye: resumen ejecutivo, contexto de mercado, cómo está construido el portafolio y para qué sirve cada parte, cambios propuestos con su fundamento, "
                       "oportunidades tácticas, pruebas de estrés explicadas, análisis de los activos elegidos, oportunidades destacadas, glosario y aviso legal.")
    if R.macro:
        cols = st.columns(len(R.macro))
        for col, (k, v) in zip(cols, R.macro.items()):
            col.metric(k, f"{v['last']:,.2f}", f"{v['chg1m']*100:+.1f}% 1m" if v["chg1m"] is not None else None, delta_color="off")
    st.subheader("Memo al comité")
    st.markdown(f'<div class="memo">{R.memo}</div>', unsafe_allow_html=True)
    if ai.available() and len(R.trades):
        if st.button("Pedir a Claude un análisis crítico de los cambios"):
            with st.spinner("Claude está analizando…"):
                try:
                    st.markdown(ai.committee_memo(R))
                except Exception as e:
                    st.error(f"No se pudo consultar a Claude: {e}")
    mp = R.metrics.get("market_params") or {}
    if mp:
        with st.expander("Parámetros de mercado usados en este cálculo", expanded=any(v.get("aviso") for v in mp.values())):
            lbl = {"RISK_FREE": "Tasa libre de riesgo (Treasury 10A)", "FED_HAWKISH": "Fed con sesgo alcista", "CHILE_TPM": "TPM Chile"}
            rows = [{"Parámetro": lbl.get(k, k), "Valor": (f"{v['valor']*100:.2f}%" if k == "RISK_FREE" else ("Sí" if v["valor"] else "No") if k == "FED_HAWKISH" else f"{v['valor']:.2f}%"),
                     "Fuente": v["fuente"], "Fecha": v["fecha"] or "—", "Aviso": v["aviso"] or ""} for k, v in mp.items()]
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
            st.caption("En modo en vivo se actualizan solos (FRED y mindicador.cl). Si una fuente falla se usa el valor de config.py.")
    st.subheader("Gatillos detectados")
    for t in R.triggers or ["Ninguno: mantener también es una decisión."]:
        st.write("• " + t)


def _agenda(mode: str) -> None:
    """Resumen de la semana: próximos eventos de alta importancia y lo que descuenta el mercado para la Fed."""
    from cio_app.ui import calendario, fed
    from cio_app import econ_calendar as EC, fedwatch as FW
    try:
        up = EC.upcoming(calendario.load(mode)["table"], min_impact=3, n=4)
        b = fed.load(mode)
    except Exception:
        return
    with st.container(border=True):
        st.markdown("**Agenda de la semana** · " + FW.summary(b))
        if len(up):
            st.caption("  ·  ".join(f"{calendario._day_title(r['Fecha']).split(' de ')[0]} {r['Hora']} {EC.FLAG.get(r['Moneda'], '')} {r['Evento']}"
                                   for _, r in up.iterrows()) + "  →  detalle en «Calendario económico» y «Barómetro Fed».")
