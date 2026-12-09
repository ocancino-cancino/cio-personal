"""Pestaña «Barómetro Fed» (estilo CME FedWatch)."""
from __future__ import annotations
from datetime import date
import plotly.graph_objects as go
import streamlit as st
from cio_app import fedwatch as FW


@st.cache_data(show_spinner=False, ttl=900)
def load(mode: str) -> dict:
    return FW.barometer(mode)


def render(ctx):
    st.subheader("Barómetro de tasas de la Fed")
    with st.spinner("Calculando probabilidades con los futuros de fondos federales…"):
        b = load(ctx.mode)
    for e in b["errors"]:
        st.warning(e)
    cur, nx = b["current"], b["next"]
    c = st.columns(5)
    c[0].metric("Rango objetivo actual", f"{cur['lo']:.2f}–{cur['hi']:.2f}%")
    c[1].metric("Tasa efectiva (EFFR)", f"{cur['effr']:.2f}%")
    if nx:
        d = date.fromisoformat(nx["date"])
        c[2].metric("Próxima reunión FOMC", d.strftime("%d-%m-%Y") + (" · hoy" if d == date.today() else ""),
                    "con proyecciones (SEP)" if nx["sep"] else None, delta_color="off")
        c[3].metric("Prob. de mantener", f"{nx['hold']:.0%}")
        c[4].metric("Prob. recorte / alza", f"{nx['cut']:.0%} / {nx['hike']:.0%}")
        st.markdown(f"**Lectura:** {FW.summary(b)}")
    else:
        st.info("Sin datos de futuros suficientes para estimar la próxima reunión.")
        return
    probs, table = b["probs"], b["table"]
    l, r = st.columns(2)
    with l:
        first = probs.iloc[0]
        first = first[first > 0.0005]
        fig = go.Figure(go.Bar(x=list(first.index), y=list(first.values * 100), marker_color="#ff4f00",
                               text=[f"{v:.1%}" for v in first.values], textposition="outside"))
        fig.update_layout(title=f"Probabilidades para la reunión del {probs.index[0]}", yaxis_title="%", height=340, margin=dict(t=50, b=30, l=40, r=10))
        st.plotly_chart(fig, width="stretch")
    with r:
        fig = go.Figure(go.Scatter(x=table["Reunión"], y=table["Tasa implícita"], mode="lines+markers", line=dict(color="#1f77b4")))
        fig.add_hline(y=cur["effr"], line_dash="dot", annotation_text="EFFR hoy")
        fig.update_layout(title="Trayectoria implícita de la tasa", yaxis_title="%", height=340, margin=dict(t=50, b=30, l=40, r=10))
        st.plotly_chart(fig, width="stretch")
    st.markdown("**Probabilidad de cada rango objetivo por reunión**")
    st.dataframe(probs.style.format("{:.1%}").background_gradient(cmap="Oranges", axis=None), width="stretch")
    st.markdown("**Resumen por reunión** (frente al rango actual)")
    pct = {k: st.column_config.NumberColumn(format="%.1f%%") for k in ["Prob.", "P(bajo el actual)", "P(igual)", "P(sobre el actual)"]}
    st.dataframe(table.drop(columns="_date").assign(**{k: table[k] * 100 for k in pct}), hide_index=True, width="stretch",
                 column_config={**pct, "Tasa implícita": st.column_config.NumberColumn(format="%.3f%%"),
                                "Cambio esperado (pb)": st.column_config.NumberColumn(format="%+.1f")})
    st.caption(f"Fuente: {b['source']}. Método estilo CME FedWatch: tasa implícita = 100 − precio del futuro ZQ del mes; se despeja la tasa "
               "esperada tras cada reunión y el cambio acumulado se reparte entre los dos rangos de 25 pb vecinos. Es una estimación propia "
               "con precios de Yahoo (pueden tener retraso), no la cifra oficial de CME. Rango objetivo y EFFR: FRED. "
               "Fechas de reuniones: config.FOMC_DECISIONS.")
