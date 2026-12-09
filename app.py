"""
CIO Personal · app estilo WarrenAI para gestión dinámica de portafolio.
Ejecutar:  streamlit run app.py

Esta es solo la interfaz (Streamlit). La lógica vive en cio_app/ y se puede usar sin Streamlit
(cio_app/service.py y la API REST de api.py). Cada pestaña es un módulo en cio_app/ui/.
"""
import io, os
import pandas as pd
import streamlit as st
from cio_app import config as K, engine, store, ai, data
from cio_app import watch as W
from cio_app.ui import common, panel, portfolio, performance, ranking, assets, price_alerts, thesis, caza, alpha, signals, screener, ficha, positions, log
from cio_app.ui import calendario, fed, noticias

st.set_page_config(page_title="CIO Personal", layout="wide")
st.markdown("""<style>
.block-container{padding-top:1.4rem;max-width:1400px}
div[data-testid="stMetricValue"]{font-size:1.6rem}
.badge{display:inline-block;padding:4px 12px;border-radius:999px;font-weight:600;font-size:.9rem}
.b-red{background:#fde2e1;color:#9b1c1c}.b-green{background:#dcfce7;color:#166534}.b-amber{background:#fef3c7;color:#92400e}
.memo{background:rgba(127,127,127,.08);border-left:4px solid #ff4f00;padding:14px 18px;border-radius:6px;white-space:pre-wrap;line-height:1.55}
</style>""", unsafe_allow_html=True)

_migr = store.migrate()
if _migr:
    st.toast("Datos migrados de CSV a la base SQLite: " + ", ".join(_migr))

# ---------------------------------------------------------------- Barra lateral
with st.sidebar:
    st.header("Configuración")
    mode_lbl = st.radio("Datos de mercado", ["En vivo (Yahoo Finance)", "Demo (simulados)"], index=1 if os.environ.get("CIO_DEFAULT_MODE") == "demo" else 0)
    mode = "live" if mode_lbl.startswith("En vivo") else "demo"
    perfiles = list(K.PROFILES)
    _p0 = store.get_setting("perfil", "moderado")
    profile = st.selectbox("Perfil de riesgo", perfiles, index=perfiles.index(_p0) if _p0 in perfiles else 1, format_func=lambda x: K.PROFILE_NAMES[x])
    _b0 = store.get_setting("moneda", "USD")
    base = st.selectbox("Moneda para mostrar", ["USD", "CLP"], index=["USD", "CLP"].index(_b0) if _b0 in ("USD", "CLP") else 0,
                        help="El motor trabaja en USD. En CLP los montos se muestran al tipo de cambio del día y la rentabilidad se calcula en pesos (incluye el efecto del dólar).")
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
        store.set_settings(perfil=profile, capital=capital, moneda=base); st.success("Guardado")
    if st.button("Actualizar datos de mercado"):
        data.clear_cache(); st.cache_data.clear(); st.rerun()
    st.caption("Precios: " + ("Twelve Data + Yahoo" if K.PRICE_PROVIDER == "twelvedata" else "Yahoo Finance"))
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

_al_tab, _fired = W.check_alerts(mode)
ctx = common.Ctx(R=R, mode=mode, holdings=holdings, profile=profile, price_alerts=_al_tab, base=base, usdclp=R.metrics.get("usdclp"))

# ---------------------------------------------------------------- Encabezado
st.title("CIO Personal")
n_buy = int(R.alerts["Acción"].str.startswith("COMPRAR").sum()) if len(R.alerts) else 0
n_sell = int(R.alerts["Acción"].str.startswith("VENDER").sum()) if len(R.alerts) else 0
badge = ('<span class="badge b-red">Rebalanceo requerido</span>' if R.rebalance_needed else
         '<span class="badge b-amber">Aporte por asignar</span>' if len(R.trades) else '<span class="badge b-green">Portafolio en rango</span>')
st.markdown(f"Perfil **{K.PROFILE_NAMES[R.profile]}** · precios descargados: {data.last_download_time() or R.asof} (se renuevan cada {K.PRICE_TTL_MIN} min al abrir o recargar) · {badge}", unsafe_allow_html=True)
c = st.columns(6)
a = R.metrics["after"]; cm = R.caza_metrics
c[0].metric("Valor del portafolio", ctx.money(R.metrics["total_current"]) if R.metrics["total_current"] else "Sin posiciones")
c[1].metric("Retorno esperado total", f"{R.metrics['total_er']:.1f}% anual", f"rango {R.metrics['total_er_low']:.1f}%–{R.metrics['total_er']:.1f}%", delta_color="off",
            help=f"Core {a['exp_return']:.1f}% + caza {cm['er']:.1f}% (acierto supuesto {K.CAZA_HIT_RATE*100:.0f}%; {cm['er_low']:.1f}% con 35%). Estimación propia, no promesa.")
c[2].metric("Retorno core", f"{a['exp_return']:.1f}%", f"satélite {R.metrics['sat_er']:.1f}%" if R.metrics.get("sat_er") else None, delta_color="off")
c[3].metric("Renta variable objetivo", f"{a['equity']:.0f}%")
c[4].metric("Compras (valor + caza)", n_buy + cm.get("n_buy", 0))
c[5].metric("Ventas / salidas", n_sell + cm.get("n_exit", 0))

for _m in _fired:
    st.toast("Alerta: " + _m)
if _fired:
    st.error("Alertas de precio activadas: " + " | ".join(_fired))

PAGES = [("Panel", panel), ("Calendario económico", calendario), ("Barómetro Fed", fed), ("Noticias", noticias),
         ("Portafolio y rebalanceo", portfolio), ("Transacciones y rentabilidad", performance), ("Ranking de mercado", ranking),
         ("Análisis de activos", assets), ("Alertas de precio", price_alerts), ("Tesis y catalizadores", thesis), ("Caza de oportunidades", caza),
         ("Estrategia Alpha", alpha), ("Señales de compra/venta", signals), ("Screener", screener), ("Ficha de acción", ficha),
         ("Mis posiciones", positions), ("Registro", log)]
for tab, (_, page) in zip(st.tabs([p[0] for p in PAGES]), PAGES):
    with tab:
        page.render(ctx)
