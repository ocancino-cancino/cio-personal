"""
Registro de transacciones y rentabilidad real.

Tipos: COMPRA, VENTA, APORTE, RETIRO, DIVIDENDO, COMISION.
- COMPRA / VENTA: cantidad × precio (en la moneda del ticker: CLP para .SN, USD para el resto) + comisión.
- APORTE / RETIRO / DIVIDENDO / COMISION: el monto va en "precio" (cantidad vacía o 1).
- Si una compra deja la caja negativa, se asume un aporte implícito por la diferencia (así no hace falta
  registrar cada transferencia al broker para medir bien la rentabilidad).

Calcula: posiciones y costo medio (método de costo promedio) en USD, ganancias realizadas con impuesto
estimado, valor diario de la cartera, TWR (rentabilidad del gestor, sin efecto de aportes), TIR/XIRR
(rentabilidad del inversionista) y la comparación con haber puesto cada aporte en el S&P 500 (SPY).
"""
from __future__ import annotations
import uuid
from datetime import date
import numpy as np
import pandas as pd
from . import store, fx, tax

TIPOS = ["COMPRA", "VENTA", "APORTE", "RETIRO", "DIVIDENDO", "COMISION"]
TX_COLS = store.TABLES["transacciones"][1]
BENCH = "SPY"


# ---------------------------------------------------------------- Persistencia
def load_tx() -> pd.DataFrame:
    return normalize(store.read_table("transacciones"))


def save_tx(df: pd.DataFrame) -> None:
    df = normalize(df)
    store.write_table("transacciones", df)


def add_tx(fecha, tipo, ticker="", cantidad=0.0, precio=0.0, moneda=None, comision=0.0, broker="", estrategia="core", nota="") -> None:
    df = load_tx()
    row = {"id": uuid.uuid4().hex[:8], "fecha": str(fecha)[:10], "tipo": tipo.upper(), "ticker": (ticker or "").upper().strip(),
           "cantidad": cantidad, "precio": precio, "moneda": moneda or fx.currency_of(ticker or ""), "comision": comision,
           "broker": broker, "estrategia": estrategia, "nota": nota}
    save_tx(pd.concat([df, pd.DataFrame([row])], ignore_index=True) if len(df) else pd.DataFrame([row]))


def normalize(df: pd.DataFrame) -> pd.DataFrame:
    df = (df if df is not None else pd.DataFrame()).copy()
    for c in TX_COLS:
        if c not in df:
            df[c] = None
    if not len(df):
        return df[TX_COLS]
    df["tipo"] = df["tipo"].fillna("").astype(str).str.upper().str.strip()
    df = df[df["tipo"].isin(TIPOS)].copy()
    df["ticker"] = df["ticker"].fillna("").astype(str).str.upper().str.strip()
    df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce").dt.strftime("%Y-%m-%d")
    df = df[df["fecha"].notna()]
    for c in ("cantidad", "precio", "comision"):
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0)
    df["moneda"] = [m if isinstance(m, str) and m.strip() else fx.currency_of(t) for m, t in zip(df["moneda"], df["ticker"])]
    df["estrategia"] = df["estrategia"].fillna("core").replace("", "core").astype(str)
    df["broker"] = df["broker"].fillna("").astype(str)
    df["nota"] = df["nota"].fillna("").astype(str)
    df["id"] = [i if isinstance(i, str) and i and i != "None" else uuid.uuid4().hex[:8] for i in df["id"]]
    return df.sort_values(["fecha", "tipo"], key=lambda c: c.map({"APORTE": 0, "VENTA": 1, "COMPRA": 2}).fillna(3) if c.name == "tipo" else c).reset_index(drop=True)[TX_COLS]


def from_holdings(holdings: pd.DataFrame, default_date: str | None = None) -> pd.DataFrame:
    """Convierte las posiciones actuales en transacciones de compra iniciales (para empezar el registro)."""
    rows = []
    for r in holdings.itertuples():
        d = str(getattr(r, "fecha_entrada", "") or "")[:10]
        rows.append({"id": uuid.uuid4().hex[:8], "fecha": d if len(d) == 10 else (default_date or date.today().isoformat()), "tipo": "COMPRA",
                     "ticker": r.ticker, "cantidad": float(r.shares), "precio": float(r.avg_cost), "moneda": "USD", "comision": 0.0,
                     "broker": getattr(r, "broker", ""), "estrategia": getattr(r, "estrategia", "core") or "core",
                     "nota": "Posición inicial (costo medio en USD)"})
    return normalize(pd.DataFrame(rows))


# ---------------------------------------------------------------- Conversión
def _usd_amount(row, fx_hist: dict) -> float:
    """Monto de la transacción en USD al tipo de cambio de su fecha."""
    qty = row["cantidad"] if row["tipo"] in ("COMPRA", "VENTA") else (row["cantidad"] or 1.0) if row["cantidad"] else 1.0
    amt = qty * row["precio"]
    return _to_usd_on(amt, row["moneda"], row["fecha"], fx_hist)


def _to_usd_on(amount: float, ccy: str, day: str, fx_hist: dict) -> float:
    if ccy == "USD":
        return amount
    s = fx_hist.get(fx.FX_TICKER.get(ccy, ""))
    if s is None or not len(s):
        raise ValueError(f"Falta el tipo de cambio {ccy}/USD para convertir la transacción del {day}.")
    s = s.sort_index()
    past = s[s.index <= pd.Timestamp(day)]
    rate = float(past.iloc[-1]) if len(past) else float(s.iloc[0])
    return amount / rate


# ---------------------------------------------------------------- Posiciones y ganancias realizadas
def positions(tx: pd.DataFrame, fx_hist: dict | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Devuelve (posiciones abiertas con costo medio USD, ganancias realizadas por venta)."""
    fx_hist = fx_hist or {}
    pos: dict[str, dict] = {}
    realized = []
    for r in normalize(tx).to_dict("records"):
        t = r["ticker"]
        if r["tipo"] not in ("COMPRA", "VENTA") or not t or r["cantidad"] <= 0:
            continue
        amt = _usd_amount(r, fx_hist)
        fee = _to_usd_on(r["comision"], r["moneda"], r["fecha"], fx_hist) if r["comision"] else 0.0
        p = pos.setdefault(t, {"shares": 0.0, "cost": 0.0, "broker": r["broker"], "estrategia": r["estrategia"], "fecha_entrada": r["fecha"]})
        if r["tipo"] == "COMPRA":
            if p["shares"] <= 1e-12:
                p["fecha_entrada"] = r["fecha"]
            p["shares"] += r["cantidad"]; p["cost"] += amt + fee
            p["broker"], p["estrategia"] = r["broker"] or p["broker"], r["estrategia"] or p["estrategia"]
        else:
            q = min(r["cantidad"], p["shares"])
            if q <= 0:
                continue
            avg = p["cost"] / p["shares"]
            proceeds = amt * q / r["cantidad"] - fee
            gain = proceeds - avg * q
            rate, regime = tax.rate_for(t)
            realized.append({"Fecha": r["fecha"], "Ticker": t, "Cantidad": q, "Venta USD": proceeds, "Costo USD": avg * q,
                             "Ganancia USD": gain, "Impuesto est. USD": max(gain, 0) * rate, "Régimen": regime})
            p["shares"] -= q; p["cost"] -= avg * q
    rows = [{"ticker": t, "shares": p["shares"], "avg_cost": p["cost"] / p["shares"], "broker": p["broker"], "estrategia": p["estrategia"],
             "fecha_entrada": p["fecha_entrada"]} for t, p in pos.items() if p["shares"] > 1e-9]
    return (pd.DataFrame(rows, columns=store.HOLD_COLS),
            pd.DataFrame(realized, columns=["Fecha", "Ticker", "Cantidad", "Venta USD", "Costo USD", "Ganancia USD", "Impuesto est. USD", "Régimen"]))


# ---------------------------------------------------------------- Rentabilidad
def xirr(flows: list[tuple[pd.Timestamp, float]]) -> float | None:
    """TIR anual de flujos (negativo = aporte, positivo = retiro/valor final). Bisección robusta."""
    flows = [(pd.Timestamp(d), float(v)) for d, v in flows if abs(v) > 1e-9]
    if len(flows) < 2 or not (any(v < 0 for _, v in flows) and any(v > 0 for _, v in flows)):
        return None
    t0 = min(d for d, _ in flows)
    yrs = np.array([(d - t0).days / 365.25 for d, _ in flows]); vals = np.array([v for _, v in flows])
    if yrs.max() < 1 / 365:
        return None
    npv = lambda r: float(np.sum(vals / (1 + r) ** yrs))
    lo, hi = -0.99, 10.0
    if npv(lo) * npv(hi) > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        if npv(lo) * npv(mid) <= 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def performance(tx: pd.DataFrame, hist: dict[str, pd.Series], base: str = "USD", bench: str = BENCH) -> dict:
    """Valor diario, TWR, TIR y comparación con el S&P 500 recibiendo los mismos aportes.
    hist: series de precios (moneda local) de los tickers, del benchmark y de los tipos de cambio."""
    tx = normalize(tx)
    if not len(tx):
        return {"ok": False, "msg": "Aún no hay transacciones registradas."}
    fx_hist = {t: hist[t] for t in fx.FX_TICKERS if t in hist}
    start = pd.Timestamp(tx["fecha"].min())
    b = hist.get(bench)
    if b is None or not len(b):
        return {"ok": False, "msg": f"Sin precios del benchmark {bench}."}
    days = b.index[b.index >= start]
    if len(days) < 2:
        return {"ok": False, "msg": "Historia de precios insuficiente para el período de las transacciones."}
    days = pd.DatetimeIndex(sorted(set(days) | {d for d in pd.to_datetime(tx["fecha"]) if d >= days[0]}))
    tickers = sorted({t for t in tx["ticker"] if t})
    px = {}
    missing = []
    for t in tickers:
        s = hist.get(t)
        su = fx.series_to_usd(s, fx.currency_of(t), fx_hist) if s is not None else None
        if su is None:
            missing.append(t); continue
        px[t] = su.reindex(su.index.union(days)).sort_index().ffill().reindex(days)
    bpx = b.reindex(b.index.union(days)).sort_index().ffill().reindex(days)

    shares = {t: 0.0 for t in tickers}
    cash, bshares = 0.0, 0.0
    vals, flows_d, bvals = [], [], []
    by_day = {d: g for d, g in tx.groupby(pd.to_datetime(tx["fecha"]))}
    for d in days:
        flow = 0.0
        for r in (by_day[d].to_dict("records") if d in by_day else []):
            amt = _usd_amount(r, fx_hist)
            fee = _to_usd_on(r["comision"], r["moneda"], r["fecha"], fx_hist) if r["comision"] else 0.0
            k = r["tipo"]
            if k == "APORTE":
                cash += amt; flow += amt
            elif k == "RETIRO":
                cash -= amt; flow -= amt
            elif k == "DIVIDENDO":
                cash += amt
            elif k == "COMISION":
                cash -= amt
            elif k == "COMPRA" and r["ticker"] in shares:
                shares[r["ticker"]] += r["cantidad"]; cash -= amt + fee
            elif k == "VENTA" and r["ticker"] in shares:
                q = min(r["cantidad"], shares[r["ticker"]])
                shares[r["ticker"]] -= q; cash += amt * (q / r["cantidad"] if r["cantidad"] else 0) - fee
            if cash < -1e-9:                       # aporte implícito para cubrir la compra
                flow += -cash; cash = 0.0
        bp = float(bpx.loc[d]) if pd.notna(bpx.loc[d]) else None
        if bp:
            bshares += flow / bp
        v = cash + sum(sh * float(px[t].loc[d]) for t, sh in shares.items() if sh and t in px and pd.notna(px[t].loc[d]))
        vals.append(v); flows_d.append(flow); bvals.append(bshares * bp if bp else np.nan)
    df = pd.DataFrame({"Valor": vals, "Flujo": flows_d, "S&P 500 (mismos aportes)": bvals}, index=days)
    if base != "USD":
        f = fx_hist.get(fx.FX_TICKER.get(base, ""))
        if f is None:
            return {"ok": False, "msg": f"Falta el tipo de cambio {base}/USD."}
        rate = f.reindex(f.index.union(days)).sort_index().ffill().reindex(days).bfill()
        df = df.mul(rate, axis=0)
    df["Aportes netos acumulados"] = df["Flujo"].cumsum()

    def twr(values: pd.Series, flows: pd.Series) -> pd.Series:
        # Los flujos ocurren al precio del día (fin de día): r_t = (V_t − F_t) / V_{t−1} − 1
        prev = values.shift(1).fillna(0)
        r = ((values - flows) / prev - 1).where(prev > 0, 0.0)
        return (1 + r).cumprod()

    df["TWR cartera"] = twr(df["Valor"], df["Flujo"])
    df["TWR S&P 500"] = twr(df["S&P 500 (mismos aportes)"], df["Flujo"])
    yrs = max((days[-1] - days[0]).days / 365.25, 1 / 365)
    ann = lambda x: (x ** (1 / yrs) - 1) if yrs >= 1 else None
    end = days[-1]
    fl = [(d, -v) for d, v in df["Flujo"].items() if v]
    irr = xirr(fl + [(end, float(df["Valor"].iloc[-1]))])
    birr = xirr(fl + [(end, float(df["S&P 500 (mismos aportes)"].iloc[-1]))])
    tw, btw = float(df["TWR cartera"].iloc[-1]), float(df["TWR S&P 500"].iloc[-1])
    return {"ok": True, "base": base, "series": df, "missing": missing, "years": yrs,
            "value": float(df["Valor"].iloc[-1]), "net_contrib": float(df["Aportes netos acumulados"].iloc[-1]),
            "gain": float(df["Valor"].iloc[-1] - df["Aportes netos acumulados"].iloc[-1]),
            "twr": tw - 1, "twr_ann": ann(tw), "irr": irr,
            "bench_value": float(df["S&P 500 (mismos aportes)"].iloc[-1]), "bench_twr": btw - 1, "bench_twr_ann": ann(btw), "bench_irr": birr,
            "start": str(days[0].date()), "end": str(end.date())}


def signals_hit_rate(history: pd.DataFrame, hist: dict[str, pd.Series], bench: str = BENCH, horizons=(21, 63, 126)) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Qué pasó con cada alerta de compra/venta: retorno a 1, 3 y 6 meses vs el S&P 500.
    Una COMPRA acierta si le gana al S&P; una VENTA acierta si le gana el S&P."""
    if history is None or not len(history) or bench not in hist:
        return pd.DataFrame(), pd.DataFrame()
    b = hist[bench]
    rows = []
    for r in history.to_dict("records"):
        s = hist.get(str(r["Ticker"]))
        if s is None:
            continue
        d0 = pd.Timestamp(r["fecha"])
        i = s.index.searchsorted(d0); j = b.index.searchsorted(d0)
        if i >= len(s) or j >= len(b):
            continue
        side = "COMPRA" if str(r["Acción"]).startswith("COMPRAR") else "VENTA" if str(r["Acción"]).startswith("VENDER") else None
        if not side:
            continue
        row = {"Fecha": str(d0.date()), "Ticker": r["Ticker"], "Señal": side, "Acción": r["Acción"]}
        for h in horizons:
            if i + h < len(s) and j + h < len(b):
                rel = (s.iloc[i + h] / s.iloc[i]) - (b.iloc[j + h] / b.iloc[j])
                row[f"Rel. {h}d"] = float(rel)
                row[f"Acierto {h}d"] = bool(rel > 0) if side == "COMPRA" else bool(rel < 0)
            else:
                row[f"Rel. {h}d"] = None; row[f"Acierto {h}d"] = None
        rows.append(row)
    det = pd.DataFrame(rows)
    if not len(det):
        return det, pd.DataFrame()
    summ = []
    for side, g in det.groupby("Señal"):
        rec = {"Señal": side, "Alertas": len(g)}
        for h in horizons:
            ok = g[f"Acierto {h}d"].dropna()
            rec[f"Acierto {h}d"] = float(ok.mean()) if len(ok) else None
            rec[f"Rel. prom. {h}d"] = float(g[f"Rel. {h}d"].dropna().mean()) if g[f"Rel. {h}d"].notna().any() else None
            rec[f"Medidas {h}d"] = int(len(ok))
        summ.append(rec)
    return det, pd.DataFrame(summ)
