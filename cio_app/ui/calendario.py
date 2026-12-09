"""Pestaña «Calendario económico» (estilo Investing)."""
from __future__ import annotations
from datetime import date, timedelta
import streamlit as st
from cio_app import config as K, econ_calendar as EC

DAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


@st.cache_data(show_spinner=False, ttl=900)
def load(mode: str) -> dict:
    return EC.calendar(mode)


def _day_title(d: str) -> str:
    x = date.fromisoformat(d)
    hoy = " · hoy" if x == date.today() else ""
    return f"{DAYS[x.weekday()].capitalize()} {x.day} de {MONTHS[x.month - 1]}{hoy}"


def render(ctx):
    st.subheader("Calendario económico")
    st.caption(f"Horas en {K.TIMEZONE}. Importancia: ★ baja · ★★ media · ★★★ alta (mueve mercados).")
    with st.spinner("Cargando calendario…"):
        res = load(ctx.mode)
    df = res["table"]
    for e in res["errors"]:
        st.warning(e)
    if not len(df):
        st.info("No hay eventos para mostrar.")
        return
    c1, c2, c3, c4 = st.columns([1.2, 1.2, 2.6, 1])
    semana = c1.selectbox("Semana", ["Esta semana", "Próxima semana", "Ambas"], key="cal_sem")
    imp = c2.selectbox("Importancia mínima", ["★", "★★", "★★★"], index=1, key="cal_imp")
    monedas = [m for m in K.CAL_COUNTRIES if m in set(df["Moneda"])] + sorted(set(df["Moneda"]) - set(K.CAL_COUNTRIES))
    sel = c3.multiselect("Países / monedas", monedas, default=[m for m in monedas if m in ("USD", "EUR", "CNY", "CLP")] or monedas,
                         format_func=lambda m: f"{EC.FLAG.get(m, '')} {EC.COUNTRY.get(m, m)}", key="cal_ctry")
    feriados = c4.toggle("Feriados", value=False, key="cal_hol")
    ws = date.fromisoformat(res["start"])
    a, b = {"Esta semana": (0, 6), "Próxima semana": (7, 13), "Ambas": (0, 13)}[semana]
    f = df[df["Moneda"].isin(sel) & df["Fecha"].between((ws + timedelta(days=a)).isoformat(), (ws + timedelta(days=b)).isoformat())]
    f = f[(f["_impact"] >= len(imp)) | (feriados & (f["_impact"] == 0))]
    nxt = EC.upcoming(f, min_impact=3, n=1)
    if len(nxt):
        r = nxt.iloc[0]
        st.info(f"Próximo evento de alta importancia: **{r['Evento']}** ({r['País']}) · {_day_title(r['Fecha'])}, {r['Hora']} h.")
    if not len(f):
        st.info("Ningún evento cumple los filtros.")
        return
    f = f.assign(Sorpresa=[EC.surprise(a, p) for a, p in zip(f["Actual"], f["Previsión"])])
    show = ["Hora", "País", "Importancia", "Evento", "Actual", "Previsión", "Anterior", "Sorpresa"]
    for d, g in f.groupby("Fecha", sort=True):
        st.markdown(f"**{_day_title(d)}**")
        st.dataframe(g[show], hide_index=True, width="stretch",
                     column_config={"Hora": st.column_config.TextColumn(width="small"), "Importancia": st.column_config.TextColumn(width="small"),
                                    "Evento": st.column_config.TextColumn(width="large")})
    st.caption(f"Fuente: {res['source']}. El feed semanal no trae el dato efectivo: «Actual» se completa desde FRED para desempleo, IPC, "
               "nóminas, ventas minoristas y tasa de la Fed cuando ya se publicó; el resto queda en blanco. Las fechas del FOMC y del Banco "
               "Central de Chile vienen de config.py (la hora de la TPM es aproximada). «Sorpresa» compara el dato con la previsión, sin juzgar si es bueno o malo.")
