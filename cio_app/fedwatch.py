"""
Barómetro de tasas de la Fed (estilo CME FedWatch): probabilidades del rango objetivo en las próximas reuniones
del FOMC, calculadas con los futuros de fondos federales a 30 días (ZQ, CBOT).

Método (el mismo que describe CME, simplificado):
- Cada contrato ZQ liquida al promedio de la tasa efectiva (EFFR) del mes: tasa implícita = 100 − precio.
- Para el mes de cada reunión se separa el promedio en días antes y después de la decisión y se despeja la tasa
  esperada tras la reunión. Si el mes siguiente no tiene reunión, se usa directamente su contrato (más limpio).
- El cambio acumulado frente a la EFFR de hoy, en pasos de 25 pb, se reparte entre los dos rangos vecinos.
No son las cifras oficiales de CME (que usa precios de cierre y redondeos propios), pero siguen la misma lógica.

Fuentes: Yahoo Finance (futuros ZQ) y FRED (EFFR: DFF; rango objetivo: DFEDTARL/DFEDTARU).
"""
from __future__ import annotations
import calendar as _cal
import math
from datetime import date
import pandas as pd
from . import config as K, cache

MONTH_CODES = "FGHJKMNQUVXZ"
STEP = 0.25


def zq_symbol(year: int, month: int) -> str:
    return f"ZQ{MONTH_CODES[month - 1]}{year % 100:02d}.CBT"


def _month_key(d: date) -> str:
    return f"{d.year}-{d.month:02d}"


def _add_month(y: int, m: int, k: int = 1) -> tuple[int, int]:
    t = y * 12 + (m - 1) + k
    return t // 12, t % 12 + 1


def meetings(today: date | None = None, n: int = 8) -> list[date]:
    """Próximas decisiones del FOMC (incluye la de hoy si es hoy)."""
    today = today or date.today()
    ds = sorted(date.fromisoformat(x) for x in K.FOMC_DECISIONS)
    return [d for d in ds if d >= today][:n]


# ---------------------------------------------------------------------------
# Datos
# ---------------------------------------------------------------------------
def _fetch_zq(months: list[tuple[int, int]]) -> dict[str, float]:
    import yfinance as yf
    syms = {zq_symbol(y, m): f"{y}-{m:02d}" for y, m in months}
    df = yf.download(list(syms), period="10d", auto_adjust=False, progress=False, group_by="ticker", threads=True)
    out = {}
    for s, key in syms.items():
        try:
            col = df[s]["Close"] if isinstance(df.columns, pd.MultiIndex) else df["Close"]
            v = col.dropna()
            if len(v) and 90 < float(v.iloc[-1]) < 100:
                out[key] = float(v.iloc[-1])
        except Exception:
            continue
    return out


def _last(series: str, mode: str) -> float | None:
    from .macro import fred
    s = fred(series, mode)
    return float(s.dropna().iloc[-1]) if s is not None and len(s.dropna()) else None


def current_policy(mode: str) -> dict:
    lo, hi = K.FED_TARGET_FALLBACK
    src = "config.FED_TARGET_FALLBACK"
    if mode != "demo":
        flo, fhi = _last("DFEDTARL", mode), _last("DFEDTARU", mode)
        if flo is not None and fhi is not None and fhi > flo:
            lo, hi, src = flo, fhi, "FRED"
    effr = _last("DFF", mode) if mode != "demo" else None
    if effr is None or not (lo - 0.15 <= effr <= hi + 0.15):
        effr = round(lo + 0.08 if hi - lo <= 0.26 else (lo + hi) / 2, 2)   # la EFFR suele quedar ~8 pb sobre el piso
    return {"lo": lo, "hi": hi, "effr": effr, "source": src}


def _demo_prices(effr: float, months: list[tuple[int, int]], mts: list[date]) -> dict[str, float]:
    """Curva simulada: el mercado descuenta recortes graduales con probabilidades intermedias."""
    rate, out = effr, {}
    path = {d: c for d, c in zip(mts, [-0.08, -0.15, -0.05, -0.12, 0.0, -0.06, 0.0, 0.0])}
    for y, m in months:
        n = _cal.monthrange(y, m)[1]
        mt = next((d for d in mts if d.year == y and d.month == m), None)
        if mt:
            new = rate + path.get(mt, 0.0)
            avg = (rate * mt.day + new * (n - mt.day)) / n
            rate = new
        else:
            avg = rate
        out[f"{y}-{m:02d}"] = round(100 - avg, 4)
    return out


# ---------------------------------------------------------------------------
# Cálculo
# ---------------------------------------------------------------------------
def implied_path(prices: dict[str, float], effr: float, mts: list[date]) -> list[dict]:
    """Tasa EFFR esperada al salir de cada reunión. prices: {"AAAA-MM": precio ZQ}."""
    meet_months = {_month_key(d) for d in mts}
    out, start = [], effr
    for d in mts:
        key = _month_key(d)
        ny, nm = _add_month(d.year, d.month)
        nxt = f"{ny}-{nm:02d}"
        end = None
        if nxt in prices and nxt not in meet_months:
            end = 100 - prices[nxt]
        elif key in prices:
            n = _cal.monthrange(d.year, d.month)[1]
            before = d.day                       # la decisión rige desde el día siguiente
            after = n - before
            avg = 100 - prices[key]
            if after >= 1:
                end = (avg * n - start * before) / after
        if end is None:
            break                                # sin datos para seguir la cadena
        out.append({"date": d, "start": start, "end": end})
        start = end
    return out


def range_probs(cum_change: float) -> dict[int, float]:
    """Reparte un cambio esperado (en % puntos) entre los dos pasos de 25 pb vecinos. Clave: pasos vs hoy."""
    x = cum_change / STEP
    lo = math.floor(x + 1e-9)
    p_hi = min(max(x - lo, 0.0), 1.0)
    out = {}
    if 1 - p_hi > 1e-6:
        out[lo] = 1 - p_hi
    if p_hi > 1e-6:
        out[lo + 1] = p_hi
    return out


def _range_label(lo: float, k: int) -> str:
    a = lo + k * STEP
    return f"{a:.2f}–{a + STEP:.2f}%"


def barometer(mode: str = "live", n: int = 8, today: date | None = None) -> dict:
    """
    Devuelve:
      current: {"lo","hi","effr","source"}
      next: {"date","sep","cut","hold","hike","exp_change_bp"} para la próxima reunión (o None)
      table: una fila por reunión (rango más probable, prob., cambio esperado acumulado, P(menor/igual/mayor) que hoy)
      probs: matriz reunión × rango objetivo con probabilidades (0–1)
      errors, source
    """
    today = today or date.today()
    mts = meetings(today, n)
    cur = current_policy(mode)
    errors: list[str] = []
    if not mts:
        return {"current": cur, "next": None, "table": pd.DataFrame(), "probs": pd.DataFrame(), "errors": ["No hay reuniones del FOMC cargadas en config.FOMC_DECISIONS."], "source": ""}
    months, (y, m) = [], (today.year, today.month)
    last = mts[-1]
    while (y, m) <= _add_month(last.year, last.month):
        months.append((y, m)); y, m = _add_month(y, m)
    if mode == "demo":
        prices, src = _demo_prices(cur["effr"], months, mts), "Simulado (demo)"
    else:
        try:
            prices = cache.cached("zq", f"{months[0][0]}-{months[0][1]:02d}_{len(months)}", lambda: _fetch_zq(months)) or {}
        except Exception as e:
            prices = {}
            errors.append(f"Futuros de fondos federales no disponibles ({e.__class__.__name__}).")
        src = "Futuros ZQ (Yahoo Finance) + FRED"
    path = implied_path(prices, cur["effr"], mts)
    if len(path) < len(mts):
        errors.append(f"Hay precios para {len(path)} de {len(mts)} reuniones; el resto no se calcula.")
    rows, mat = [], {}
    sep = set(K.FOMC_SEP)
    for p in path:
        cum = p["end"] - cur["effr"]
        dist = range_probs(cum)
        lbl = p["date"].strftime("%d-%m-%Y") + (" (SEP)" if p["date"].isoformat() in sep else "")
        mat[lbl] = {_range_label(cur["lo"], k): v for k, v in dist.items()}
        k_best = max(dist, key=dist.get)
        rows.append({"Reunión": lbl, "Tasa implícita": round(p["end"], 3), "Cambio esperado (pb)": round(cum * 100, 1),
                     "Rango más probable": _range_label(cur["lo"], k_best), "Prob.": dist[k_best],
                     "P(bajo el actual)": sum(v for k, v in dist.items() if k < 0), "P(igual)": dist.get(0, 0.0),
                     "P(sobre el actual)": sum(v for k, v in dist.items() if k > 0), "_date": p["date"]})
    table = pd.DataFrame(rows)
    probs = pd.DataFrame(mat).T.fillna(0.0) if mat else pd.DataFrame()
    if len(probs):
        probs = probs[sorted(probs.columns, key=lambda c: float(c.split("–")[0]))]
    nxt = None
    if path:
        p0 = path[0]
        d0 = range_probs(p0["end"] - p0["start"])
        nxt = {"date": p0["date"].isoformat(), "sep": p0["date"].isoformat() in sep,
               "cut": sum(v for k, v in d0.items() if k < 0), "hold": d0.get(0, 0.0), "hike": sum(v for k, v in d0.items() if k > 0),
               "exp_change_bp": round((p0["end"] - p0["start"]) * 100, 1)}
    return {"current": cur, "next": nxt, "table": table, "probs": probs, "errors": errors, "source": src}


def summary(b: dict) -> str:
    """Una línea en castellano con la lectura del mercado para la próxima reunión."""
    nx = b.get("next")
    if not nx:
        return "Sin datos suficientes para estimar la próxima reunión."
    d = date.fromisoformat(nx["date"]).strftime("%d-%m-%Y")
    opts = {"recorte": nx["cut"], "mantención": nx["hold"], "alza": nx["hike"]}
    k = max(opts, key=opts.get)
    return f"Próxima reunión {d}: el mercado asigna {opts[k]:.0%} a {k} (cambio esperado {nx['exp_change_bp']:+.0f} pb)."


__all__ = ["barometer", "summary", "implied_path", "range_probs", "meetings", "zq_symbol", "current_policy"]
