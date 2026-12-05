"""Pestaña «Transacciones y rentabilidad»: registro de operaciones, TWR, TIR y comparación con el S&P 500."""
from __future__ import annotations
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from cio_app import store, ledger, service


@st.cache_data(show_spinner=False, ttl=15 * 60)
def _perf(tx_csv: str, mode: str, base: str):
    import io
    tx = pd.read_csv(io.StringIO(tx_csv))
    return ledger.performance(tx, service.history_for(ledger.normalize(tx), mode), base=base)


def render(ctx):
    mode, holdings = ctx.mode, ctx.holdings
    st.subheader("Transacciones")
    st.caption("Registra compras, ventas, aportes, retiros, dividendos y comisiones. Precio en la moneda del instrumento (CLP para acciones .SN, USD para el resto). "
               "En aportes, retiros, dividendos y comisiones, pon el monto en «Precio / monto» y deja la cantidad vacía. "
               "Si una compra no tiene un aporte registrado antes, se asume que lo hiciste ese día.")
    tx = ledger.load_tx()
    if not len(tx) and len(holdings):
        st.info("Aún no tienes transacciones. Puedes partir convirtiendo tus posiciones actuales en compras iniciales (al costo medio y la fecha de entrada registrados).")
        if st.button("Crear transacciones iniciales desde Mis posiciones"):
            ledger.save_tx(ledger.from_holdings(holdings)); store.append_log("Transacciones", "Creadas desde las posiciones actuales"); st.rerun()
    ed = st.data_editor(tx if len(tx) else pd.DataFrame([{c: None for c in ledger.TX_COLS}]), num_rows="dynamic", width="stretch", key="tx_ed",
                        column_config={"id": None, "fecha": st.column_config.TextColumn("Fecha (AAAA-MM-DD)"),
                                       "tipo": st.column_config.SelectboxColumn("Tipo", options=ledger.TIPOS),
                                       "ticker": "Ticker", "cantidad": st.column_config.NumberColumn("Cantidad", min_value=0.0),
                                       "precio": st.column_config.NumberColumn("Precio / monto", min_value=0.0),
                                       "moneda": st.column_config.SelectboxColumn("Moneda", options=["USD", "CLP"]),
                                       "comision": st.column_config.NumberColumn("Comisión", min_value=0.0), "broker": "Broker",
                                       "estrategia": st.column_config.SelectboxColumn("Estrategia", options=["core", "caza", "alpha"]), "nota": "Nota"})
    c1, c2 = st.columns(2)
    if c1.button("Guardar transacciones", type="primary"):
        ledger.save_tx(ed); store.append_log("Transacciones", f"Actualizadas ({len(ed)} filas)"); st.cache_data.clear(); st.success("Guardado"); st.rerun()
    if len(tx) and c2.button("Actualizar «Mis posiciones» desde las transacciones",
                             help="Recalcula cantidades y costo medio (en USD) con el método de costo promedio y reemplaza la tabla de posiciones."):
        fxh = {k: v for k, v in service.history_for(tx.iloc[0:0], mode).items()}
        pos, _ = ledger.positions(tx, fxh)
        store.save_holdings(pos); store.append_log("Posiciones", f"Recalculadas desde {len(tx)} transacciones"); st.cache_data.clear(); st.success("Posiciones actualizadas"); st.rerun()

    if not len(tx):
        return
    st.subheader(f"Rentabilidad real ({ctx.base})")
    with st.spinner("Calculando la rentabilidad…"):
        try:
            p = _perf(tx.to_csv(index=False), mode, ctx.base)
        except ValueError as e:
            st.error(str(e)); return
    if not p.get("ok"):
        st.warning(p.get("msg")); return
    if mode == "demo":
        st.warning("Precios SIMULADOS: estas cifras solo prueban el cálculo.")
    cur = ctx.base
    pct = lambda x: "N/D" if x is None else f"{x*100:+.1f}%"
    m = st.columns(5)
    m[0].metric("Valor actual", f"{cur} {p['value']:,.0f}", f"{cur} {p['gain']:+,.0f} vs aportes", delta_color="normal")
    m[1].metric("Aportes netos", f"{cur} {p['net_contrib']:,.0f}")
    m[2].metric("TWR (gestión)", pct(p["twr"]), f"anual {pct(p['twr_ann'])}" if p["twr_ann"] is not None else "menos de 1 año", delta_color="off",
                help="Rentabilidad de las decisiones, sin el efecto de cuándo y cuánto aportaste. Es la que se compara con un índice.")
    m[3].metric("TIR (tu bolsillo)", pct(p["irr"]), help="Tasa interna de retorno anual de tus aportes y retiros (XIRR).")
    m[4].metric("S&P 500 con tus mismos aportes", f"{cur} {p['bench_value']:,.0f}", f"TIR {pct(p['bench_irr'])}", delta_color="off")
    diff = p["value"] - p["bench_value"]
    (st.success if diff >= 0 else st.error)(f"Desde el {p['start']}: {'le ganas' if diff >= 0 else 'pierdes'} al S&P 500 por {cur} {abs(diff):,.0f} "
                                            f"(TWR {pct(p['twr'])} vs {pct(p['bench_twr'])}).")
    s = p["series"]
    fig = go.Figure([go.Scatter(x=s.index, y=s["Valor"], name="Tu cartera", line=dict(color="#ff4f00", width=2)),
                     go.Scatter(x=s.index, y=s["S&P 500 (mismos aportes)"], name="S&P 500 con tus aportes", line=dict(color="#111", width=1.4)),
                     go.Scatter(x=s.index, y=s["Aportes netos acumulados"], name="Aportes netos", line=dict(color="#9aa0a6", dash="dot"))])
    fig.update_layout(height=380, margin=dict(t=10, b=10, l=10, r=10), legend=dict(orientation="h"))
    st.plotly_chart(fig, width="stretch")
    if p["missing"]:
        st.caption("Sin precios para: " + ", ".join(p["missing"]) + " (se valorizan en 0 en el gráfico).")
    st.caption("TWR: encadena el retorno diario neutralizando aportes y retiros. TIR: considera el monto y la fecha de cada aporte. "
               "En CLP, ambas incluyen la variación del dólar. Precios de cierre ajustados por dividendos de Yahoo Finance.")

    st.subheader("Ganancias realizadas e impuesto estimado")
    fxh = {k: v for k, v in service.history_for(tx.iloc[0:0], mode).items()}
    _, real = ledger.positions(tx, fxh)
    if len(real):
        st.dataframe(real.style.format({"Cantidad": "{:,.2f}", "Venta USD": "{:,.0f}", "Costo USD": "{:,.0f}", "Ganancia USD": "{:+,.0f}", "Impuesto est. USD": "{:,.0f}"}),
                     hide_index=True, width="stretch")
        st.caption(f"Total realizado USD {real['Ganancia USD'].sum():+,.0f} · impuesto estimado USD {real['Impuesto est. USD'].sum():,.0f}. "
                   "Estimación con costo promedio en USD; el SII mide la ganancia en pesos. Valida con tu asesor tributario.")
    else:
        st.caption("Sin ventas registradas.")
