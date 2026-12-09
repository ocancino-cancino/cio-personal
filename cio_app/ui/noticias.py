"""Pestaña «Noticias importantes»."""
from __future__ import annotations
import io
import pandas as pd
import streamlit as st
from cio_app import news as NW

BADGE = {"Alta": "b-red", "Media": "b-amber", "Baja": "b-green"}


@st.cache_data(show_spinner=False, ttl=900)
def load(mode: str, hold_csv: str) -> dict:
    h = pd.read_csv(io.StringIO(hold_csv)) if hold_csv else None
    return NW.news(mode, h)


def render(ctx):
    st.subheader("Noticias importantes")
    hold_csv = ctx.holdings[["ticker"]].to_csv(index=False) if len(ctx.holdings) else ""
    with st.spinner("Buscando titulares…"):
        res = load(ctx.mode, hold_csv)
    for e in res["errors"]:
        st.caption("Aviso: " + e)
    df = res["table"]
    if not len(df):
        st.info("No hay noticias recientes para mostrar.")
        return
    c1, c2, c3, c4 = st.columns([1.2, 2.2, 1, 2])
    imp = c1.selectbox("Importancia", ["Alta y media", "Solo alta", "Todas"], key="nw_imp")
    temas = sorted({t.strip() for x in df["Tema"] for t in str(x).split(",") if t.strip()})
    tsel = c2.multiselect("Temas", temas, key="nw_tema", placeholder="Todos")
    mine = c3.toggle("Solo mi cartera", value=False, key="nw_mine")
    q = c4.text_input("Buscar en titulares", key="nw_q")
    f = df
    if imp == "Solo alta":
        f = f[f["Importancia"] == "Alta"]
    elif imp == "Alta y media":
        f = f[f["Importancia"] != "Baja"]
    if tsel:
        f = f[f["Tema"].apply(lambda x: any(t in str(x) for t in tsel))]
    if mine:
        f = f[f["_mine"]]
    if q.strip():
        f = f[f["Titular"].str.contains(q.strip(), case=False, regex=False)]
    n_mine = int(df["_mine"].sum())
    st.caption(f"{len(f)} de {len(df)} titulares · {n_mine} mencionan tus posiciones · fuente: {res['source']}")
    for _, r in f.head(40).iterrows():
        title = f"[{r['Titular']}]({r['url']})" if r["url"] else r["Titular"]
        st.markdown(f'<span class="badge {BADGE[r["Importancia"]]}">{r["Importancia"]}</span> &nbsp; **{title}**', unsafe_allow_html=True)
        st.caption(" · ".join(x for x in [r["Fecha"], r["Fuente"], r["Tema"], f"Relacionado: {r['Relacionado']}" if r["Relacionado"] else ""] if x))
    st.caption("Prioridad automática por palabras clave (Fed, inflación, empleo, aranceles, cobre, Chile…), mención de tus posiciones, "
               "comunicados oficiales y frescura. Es un filtro de ayuda: lee la fuente antes de decidir.")
