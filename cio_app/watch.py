"""
Alertas de precio y registro de tesis con calendario de catalizadores.
- Alertas: sobre / bajo / stop / objetivo / variación diaria. Cada alerta suena una sola vez.
- Tesis: por qué se compró, qué la invalidaría y cuándo vienen los resultados; estado automático.
"""
from __future__ import annotations
import os, uuid
from datetime import date, datetime
import pandas as pd
from .data import Market
from .store import DATA

ALERTS = os.path.join(DATA, "alertas_precio.csv")
THESIS = os.path.join(DATA, "tesis.csv")
A_COLS = ["id", "ticker", "tipo", "nivel", "nota", "activa", "creada", "disparada", "precio_disparo"]
T_COLS = ["ticker", "fecha", "precio_ref", "conviccion", "tesis", "catalizadores", "invalidacion", "precio_invalidacion", "objetivo"]
TIPOS = {"sobre": "Precio sube sobre", "bajo": "Precio cae bajo", "stop": "Stop (salir)", "objetivo": "Objetivo (tomar utilidad)", "var_dia": "Variación diaria ± %"}


# ---------------------------------------------------------------- Alertas
def load_alerts() -> pd.DataFrame:
    if os.path.exists(ALERTS):
        df = pd.read_csv(ALERTS, dtype={"id": str})
        for c in A_COLS:
            if c not in df:
                df[c] = None
        df["activa"] = df["activa"].astype(str).str.lower().isin(["true", "1"])
        return df[A_COLS]
    return pd.DataFrame(columns=A_COLS)


def save_alerts(df: pd.DataFrame):
    df[A_COLS].to_csv(ALERTS, index=False)


def add_alert(ticker: str, tipo: str, nivel: float, nota: str = ""):
    df = load_alerts()
    key = (ticker.upper().strip(), tipo, round(float(nivel), 4))
    if any((r.ticker, r.tipo, round(float(r.nivel), 4)) == key and r.activa for r in df.itertuples()):
        return False
    row = {"id": uuid.uuid4().hex[:8], "ticker": key[0], "tipo": tipo, "nivel": float(nivel), "nota": nota, "activa": True,
           "creada": datetime.now().strftime("%Y-%m-%d %H:%M"), "disparada": "", "precio_disparo": None}
    save_alerts(pd.concat([df, pd.DataFrame([row])], ignore_index=True))
    return True


def delete_alert(aid: str):
    df = load_alerts(); save_alerts(df[df["id"] != aid])


def check_alerts(mode: str = "live") -> tuple[pd.DataFrame, list[str]]:
    """Revisa las alertas activas contra el último precio. Devuelve (tabla con estado, mensajes de las que sonaron ahora)."""
    df = load_alerts()
    if not len(df):
        return df, []
    tick = sorted(set(df["ticker"]))
    h = Market(mode).history(tick)
    fired, rows = [], []
    for r in df.to_dict("records"):
        s = h.get(r["ticker"])
        px = float(s.iloc[-1]) if s is not None and len(s) else None
        prev = float(s.iloc[-2]) if s is not None and len(s) > 1 else None
        lvl = float(r["nivel"])
        dist = (lvl / px - 1) if px else None
        hit = False
        if r["activa"] and px is not None:
            t = r["tipo"]
            hit = ((t in ("sobre", "objetivo") and px >= lvl) or (t in ("bajo", "stop") and px <= lvl)
                   or (t == "var_dia" and prev and abs(px / prev - 1) * 100 >= lvl))
        if hit:
            r["activa"] = False; r["disparada"] = datetime.now().strftime("%Y-%m-%d %H:%M"); r["precio_disparo"] = px
            fired.append(f"{r['ticker']}: {TIPOS[r['tipo']].lower()} {lvl:,.2f} → precio {px:,.2f}" + (f" ({r['nota']})" if r.get("nota") else ""))
        r["precio_actual"] = px; r["distancia"] = dist
        rows.append(r)
    out = pd.DataFrame(rows)
    save_alerts(out)
    return out, fired


def alerts_from_caza(caza_trades: pd.DataFrame) -> int:
    n = 0
    for t in caza_trades.to_dict("records") if caza_trades is not None and len(caza_trades) else []:
        if t["Acción"] == "COMPRA TÁCTICA":
            n += add_alert(t["Ticker"], "stop", t["Stop"], "stop de la compra táctica")
            n += add_alert(t["Ticker"], "objetivo", t["Objetivo"], "objetivo: vender 50% y subir stop al costo")
    return n


# ---------------------------------------------------------------- Tesis
def load_thesis() -> pd.DataFrame:
    if os.path.exists(THESIS):
        df = pd.read_csv(THESIS)
        for c in T_COLS:
            if c not in df:
                df[c] = None
        return df[T_COLS]
    return pd.DataFrame(columns=T_COLS)


def save_thesis(df: pd.DataFrame):
    df = df.dropna(subset=["ticker"])
    df = df[df["ticker"].astype(str).str.strip() != ""]
    df["ticker"] = df["ticker"].astype(str).str.upper().str.strip()
    df[T_COLS].to_csv(THESIS, index=False)


def _f(x):
    try:
        x = float(x)
        return None if x != x else x
    except (TypeError, ValueError):
        return None


def thesis_status(mode: str, stocks: list, extra_tickers: list[str] = ()) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Estado automático de cada tesis y calendario de resultados (tesis + posiciones)."""
    th = load_thesis()
    m = Market(mode)
    by = {s["ticker"]: s for s in stocks}
    tick = list(dict.fromkeys(list(th["ticker"].dropna().astype(str)) + [t for t in extra_tickers if t]))
    h = m.history(tick) if tick else {}
    rows = []
    for r in th.to_dict("records"):
        t = str(r["ticker"]); s = h.get(t); px = float(s.iloc[-1]) if s is not None else None
        ref, inv, obj = _f(r["precio_ref"]), _f(r["precio_invalidacion"]), _f(r["objetivo"])
        a = by.get(t); flags = []
        if px is not None and inv and px <= inv:
            flags.append("Precio bajo el nivel de invalidación: revisar o salir")
        if px is not None and obj and px >= obj:
            flags.append("Llegó al objetivo: reevaluar valor intrínseco")
        if a and a["score"]["total"] < 55:
            flags.append(f"Score cayó a {a['score']['total']:.0f}")
        if a and a["signal"]["category"] in ("Reducir exposición", "Evitar"):
            flags.append(f"Señal actual: {a['signal']['category']}")
        cat = m.catalyst(t) if (mode == "demo" or not t.endswith(".SN")) else {}
        ne = (cat or {}).get("next_earnings")
        dte = (pd.Timestamp(ne) - pd.Timestamp(date.today())).days if ne else None
        if dte is not None and 0 <= dte <= 14:
            flags.append(f"Resultados en {dte} días: el stop no protege de un gap")
        rows.append({"Ticker": t, "Convicción": r["conviccion"], "Precio ref.": ref, "Precio": px, "Desde ref.": (px / ref - 1) if (px and ref) else None,
                     "Objetivo": obj, "Invalidación": inv, "Score actual": a["score"]["total"] if a else None, "Señal actual": a["signal"]["category"] if a else "N/D",
                     "Próx. resultados": ne, "Días": dte, "Estado": "; ".join(flags) if flags else "Tesis vigente", "Tesis": r["tesis"],
                     "Catalizadores": r["catalizadores"], "Invalida si": r["invalidacion"]})
    cal = []
    for t in tick:
        if t.endswith(".SN") and mode != "demo":
            continue
        ne = (m.catalyst(t) or {}).get("next_earnings")
        if ne:
            cal.append({"Fecha": ne, "Ticker": t, "Evento": "Resultados trimestrales", "Días": (pd.Timestamp(ne) - pd.Timestamp(date.today())).days})
    cal = pd.DataFrame(cal)
    if len(cal):
        cal = cal[cal["Días"] >= -1].sort_values("Fecha").reset_index(drop=True)
    return pd.DataFrame(rows), cal
