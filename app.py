"""
CIO Personal · app estilo WarrenAI para gestión dinámica de portafolio.
Ejecutar:  streamlit run app.py
"""
import io
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from cio_app import config as K, engine, store, ai, data
from cio_app.analytics import analyze_stock, WEIGHTS

st.set_page_config(page_title="CIO Personal", layout="wide")
st.markdown("""<style>
.block-container{padding-top:1.4rem;max-width:1400px}
div[data-testid="stMetricValue"]{font-size:1.6rem}
.badge{display:inline-block;padding:4px 12px;border-radius:999px;font-weight:600;font-size:.9rem}
.b-red{background:#fde2e1;color:#9b1c1c}.b-green{background:#dcfce7;color:#166534}.b-amber{background:#fef3c7;color:#92400e}
.memo{background:rgba(127,127,127,.08);border-left:4px solid #ff4f00;padding:14px 18px;border-radius:6px;white-space:pre-wrap;line-height:1.55}
</style>""", unsafe_allow_html=True)

# ---------------------------------------------------------------- Sidebar
with st.sidebar:
    st.header("Configuración")
    mode_lbl = st.radio("Datos de mercado", ["En vivo (Yahoo Finance)", "Demo (simulados)"], index=0)
    mode = "live" if mode_lbl.startswith("En vivo") else "demo"
    perfiles = list(K.PROFILES)
    _p0 = store.get_setting("perfil", "moderado")
    profile = st.selectbox("Perfil de riesgo", perfiles, index=perfiles.index(_p0) if _p0 in perfiles else 1, format_func=lambda x: K.PROFILE_NAMES[x])
    capital = st.number_input("Capital inicial (si no tienes posiciones), USD", min_value=0.0, value=float(store.get_setting("capital", 100000.0)), step=5000.0)
    new_cash = st.number_input("Nuevo aporte a invertir, USD", min_value=0.0, value=0.0, step=500.0)
    st.markdown("**Caza de oportunidades** (capital adicional)")
    caza_auto = st.toggle(f"Automático: {K.CAZA_DEFAULT_PCT[profile]}% del portafolio", value=True)
    caza_capital = None if caza_auto else st.number_input("Capital para caza, USD", min_value=0.0, value=float(store.get_setting("caza", 15000.0)), step=1000.0)
    st.markdown("**Fundamentales oficiales (SEC)**")
    sec_ua = st.text_input("Tu nombre y email (lo exige la SEC)", value=store.get_setting("sec_ua", ""), placeholder="Nombre Apellido tu@email.com",
                           help="La SEC pide identificar a quien consulta sus datos. Solo se envía en la cabecera de las consultas a sec.gov.")
    if sec_ua != store.get_setting("sec_ua", ""):
        store.set_settings(sec_ua=sec_ua.strip()); st.cache_data.clear()
    st.caption("SEC: " + ("activa (fuente primaria para empresas de EE.UU.)" if "@" in sec_ua else "inactiva: se usan datos de Yahoo"))
    if st.button("Guardar preferencias"):
        store.set_settings(perfil=profile, capital=capital); st.success("Guardado")
    if st.button("Actualizar datos de mercado"):
        data.clear_cache(); st.cache_data.clear(); st.rerun()
    st.caption("Claude: " + ("conectado" if ai.available() else "no configurado (opcional, ver README)"))
    st.caption("IPS vivo v1 · 30-nov-2026. Todas las órdenes requieren tu aprobación.")

holdings = store.load_holdings()
data.purge_old_cache()


@st.cache_data(show_spinner=False, ttl=K.PRICE_TTL_MIN * 60)
def compute(profile, hold_csv, new_cash, mode, capital, caza_capital):
    h = pd.read_csv(io.StringIO(hold_csv)) if hold_csv else None
    return engine.run(profile, h, new_cash, mode, capital, caza_capital)


with st.spinner("Descargando datos, valorizando y evaluando el portafolio…"):
    try:
        R = compute(profile, holdings.to_csv(index=False) if len(holdings) else "", new_cash, mode, capital, caza_capital)
    except RuntimeError as e:
        st.error(str(e)); st.stop()

if mode == "demo":
    st.warning("MODO DEMO: precios y fundamentales SIMULADOS. No uses estas cifras para decidir.")
if R.errors and mode == "live":
    with st.expander(f"Avisos de datos ({len(R.errors)})"):
        st.write(R.errors[:60])

# ---------------------------------------------------------------- Encabezado
st.title("CIO Personal")
n_buy = int(R.alerts["Acción"].str.startswith("COMPRAR").sum()) if len(R.alerts) else 0
n_sell = int(R.alerts["Acción"].str.startswith("VENDER").sum()) if len(R.alerts) else 0
badge = ('<span class="badge b-red">Rebalanceo requerido</span>' if R.rebalance_needed else
         '<span class="badge b-amber">Aporte por asignar</span>' if len(R.trades) else '<span class="badge b-green">Portafolio en rango</span>')
st.markdown(f"Perfil **{K.PROFILE_NAMES[R.profile]}** · precios descargados: {data.last_download_time() or R.asof} (se renuevan cada {K.PRICE_TTL_MIN} min al abrir o recargar) · {badge}", unsafe_allow_html=True)
c = st.columns(6)
a = R.metrics["after"]; cm = R.caza_metrics
c[0].metric("Valor del portafolio", f"USD {R.metrics['total_current']:,.0f}" if R.metrics["total_current"] else "Sin posiciones")
c[1].metric("Retorno esperado total", f"{R.metrics['total_er']:.1f}% anual", f"rango {R.metrics['total_er_low']:.1f}%–{R.metrics['total_er']:.1f}%", delta_color="off",
            help=f"Core {a['exp_return']:.1f}% + caza {cm['er']:.1f}% (acierto supuesto {K.CAZA_HIT_RATE*100:.0f}%; {cm['er_low']:.1f}% con 35%). Estimación propia, no promesa.")
c[2].metric("Retorno core", f"{a['exp_return']:.1f}%", f"satélite {R.metrics['sat_er']:.1f}%" if R.metrics.get("sat_er") else None, delta_color="off")
c[3].metric("Renta variable objetivo", f"{a['equity']:.0f}%")
c[4].metric("Compras (valor + caza)", n_buy + cm.get("n_buy", 0))
c[5].metric("Ventas / salidas", n_sell + cm.get("n_exit", 0))

from cio_app import watch as W
_al_tab, _fired = W.check_alerts(mode)
for _m in _fired:
    st.toast("Alerta: " + _m)
if _fired:
    st.error("Alertas de precio activadas: " + " | ".join(_fired))
tabs = st.tabs(["Panel", "Portafolio y rebalanceo", "Ranking de mercado", "Análisis de activos", "Alertas de precio", "Tesis y catalizadores", "Caza de oportunidades", "Estrategia Alpha", "Señales de compra/venta", "Screener", "Ficha de acción", "Mis posiciones", "Registro"])

# ---------------------------------------------------------------- Panel
with tabs[0]:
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
    st.subheader("Gatillos detectados")
    for t in R.triggers or ["Ninguno: mantener también es una decisión."]:
        st.write("• " + t)

# ---------------------------------------------------------------- Portafolio
with tabs[1]:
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
        st.dataframe(R.trades.style.format({"Monto USD": "{:,.0f}", "Unidades aprox.": "{:,.2f}", "Peso actual %": "{:.1f}", "Peso objetivo %": "{:.1f}"})
                     .map(lambda v: "color:#b91c1c;font-weight:600" if v in ("SALE", "REDUCE") else ("color:#15803d;font-weight:600" if v in ("ENTRA", "AUMENTA") else ""), subset=["Acción"]),
                     width="stretch", hide_index=True, column_config={"Sustento": st.column_config.TextColumn(width="large")})
        st.caption(f"Rotación total USD {R.metrics['turnover']:,.0f} · costo estimado USD {R.metrics['est_cost']:,.0f} + impuestos sobre ganancias realizadas. "
                   "Para renta variable nueva se sugiere entrar en 3 tramos (40/30/30).")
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

# ---------------------------------------------------------------- Ranking de mercado
with tabs[2]:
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

# ---------------------------------------------------------------- Análisis de activos
with tabs[3]:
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

# ---------------------------------------------------------------- Alertas de precio
with tabs[4]:
    st.subheader("Alertas de precio")
    st.caption("Se revisan cada vez que abres o recargas la app (precios cada 15 min) y en `python run.py --alertas`, que puedes programar para recibir un email. Cada alerta suena una sola vez.")
    with st.form("new_alert", clear_on_submit=True):
        a1, a2, a3, a4 = st.columns([1, 1.4, 1, 2])
        at_t = a1.text_input("Ticker", placeholder="NVDA, HG=F, CLP=X")
        at_k = a2.selectbox("Tipo", list(W.TIPOS), format_func=W.TIPOS.get)
        at_l = a3.number_input("Nivel (precio, o % si es variación diaria)", min_value=0.0, step=0.5)
        at_n = a4.text_input("Nota")
        if st.form_submit_button("Agregar alerta") and at_t and at_l > 0:
            W.add_alert(at_t, at_k, at_l, at_n); st.rerun()
    if len(R.caza_trades) and st.button("Crear alertas de stop y objetivo para las compras tácticas propuestas"):
        n = W.alerts_from_caza(R.caza_trades); st.success(f"{n} alertas creadas."); st.rerun()
    if len(_al_tab):
        v = _al_tab.copy(); v["Tipo"] = v["tipo"].map(W.TIPOS); v["Estado"] = v.apply(lambda r: "Activa" if r["activa"] else f"Sonó {r['disparada']}", axis=1)
        st.dataframe(v[["ticker", "Tipo", "nivel", "precio_actual", "distancia", "Estado", "nota", "creada", "id"]].rename(columns={"ticker": "Ticker", "nivel": "Nivel", "precio_actual": "Precio actual", "distancia": "Distancia", "nota": "Nota", "creada": "Creada"})
                     .style.format({"Nivel": "{:,.2f}", "Precio actual": "{:,.2f}", "Distancia": "{:+.1%}"}, na_rep="N/D"), hide_index=True, width="stretch")
        d1, d2 = st.columns([2, 1])
        del_id = d1.selectbox("Eliminar alerta", [""] + list(v["id"]), format_func=lambda i: "" if not i else f"{i} · {v.set_index('id').loc[i, 'ticker']} {v.set_index('id').loc[i, 'Tipo']} {v.set_index('id').loc[i, 'nivel']}")
        if d2.button("Eliminar") and del_id:
            W.delete_alert(del_id); st.rerun()
    else:
        st.info("Aún no tienes alertas. Agrega una arriba o créalas automáticamente desde las compras tácticas.")

# ---------------------------------------------------------------- Tesis y catalizadores
with tabs[5]:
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

# ---------------------------------------------------------------- Caza de oportunidades
with tabs[6]:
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

# ---------------------------------------------------------------- Estrategia Alpha
with tabs[7]:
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

# ---------------------------------------------------------------- Alertas
with tabs[8]:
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
        st.subheader("Historial de alertas (modo en vivo)")
        st.dataframe(hist.sort_values("fecha", ascending=False), hide_index=True, width="stretch")

# ---------------------------------------------------------------- Screener
with tabs[9]:
    scr = R.screener
    f1, f2, f3 = st.columns(3)
    secs = f1.multiselect("Sector", sorted(scr["Sector"].dropna().unique()) if len(scr) else [])
    cats = f2.multiselect("Categoría", [c for c in ["Compra potencial de alta convicción", "Compra potencial", "Compra gradual", "Mantener", "Esperar mejor precio", "Reducir exposición", "Evitar"]])
    mins = f3.slider("Score mínimo", 0, 100, 0)
    v = scr.copy()
    if secs: v = v[v["Sector"].isin(secs)]
    if cats: v = v[v["Categoría"].isin(cats)]
    v = v[v["Score"] >= mins]
    st.dataframe(v.style.format(fmt, na_rep="N/D").background_gradient(subset=["Score"], cmap="RdYlGn", vmin=40, vmax=90), hide_index=True, width="stretch", height=560)
    st.caption("Universo editable en cio_app/config.py (STOCK_UNIVERSE). Score: Valoración 20 · Crecimiento 20 · Calidad 15 · Ventajas competitivas* 15 · FCF 10 · Catalizadores* 10 · Riesgo 10. "
               "*Aproximados con márgenes, ROE y consenso: complementar con análisis cualitativo.")

# ---------------------------------------------------------------- Ficha
with tabs[10]:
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
            st.caption(f"Método: {vl['method']} · WACC {vl['wacc']*100:.1f}% · crecimiento base {vl['growth']*100:.1f}% · terminal {K.TERMINAL_GROWTH*100:.1f}%. Rangos, no precisión.")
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

# ---------------------------------------------------------------- Posiciones
with tabs[11]:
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
        st.dataframe(cur.style.format({"Precio": "{:.2f}", "Valor": "{:,.0f}", "Peso actual %": "{:.1f}", "Costo medio": "{:.2f}", "G/P %": "{:+.1%}"}, na_rep="—"), hide_index=True, width="stretch")

# ---------------------------------------------------------------- Registro
with tabs[12]:
    st.subheader("Registro de decisiones")
    with st.form("log"):
        d1, d2 = st.columns([2, 3]); det = d1.text_input("Decisión"); sus = d2.text_input("Sustento / supuestos")
        if st.form_submit_button("Registrar") and det:
            store.append_log("Decisión manual", det, sus); st.success("Registrado")
    st.dataframe(store.load_log(), hide_index=True, width="stretch")
