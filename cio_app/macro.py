"""
Análisis técnico y fundamental de activos base: cobre (ref. LME/COMEX), USD/CLP y otros.

Técnico: medias 20/50/200, RSI, MACD, Bollinger, ATR, soportes/resistencias, tendencia y señal.
Fundamental: drivers con correlación y beta, modelo de valor justo por regresión (log-niveles semanales,
3 años) y notas específicas (spread COMEX–LME, diferencial de tasas, ratio cobre/oro, tasas reales).
Fuentes: Yahoo Finance (precios) y FRED (series macro públicas, sin clave).
"""
from __future__ import annotations
import os, pickle
from datetime import date
import numpy as np
import pandas as pd
from . import config as K
from .data import Market, CACHE_DIR, _cache_path

LB_T = 2204.62  # libras por tonelada métrica

ASSETS = {
    "cobre":  {"name": "Cobre (USD/t · ref. LME vía COMEX)", "t": "HG=F", "mult": LB_T, "unit": "USD/t",
               "drivers": {"Dólar (DXY)": "DX-Y.NYB", "USD/CNY": "CNY=X", "China (FXI)": "FXI", "Oro": "GC=F", "Mineras de cobre (COPX)": "COPX"},
               "model": ["DX-Y.NYB", "CNY=X"], "fred": "PCOPPUSDM"},
    "usdclp": {"name": "Dólar / Peso chileno (USD/CLP)", "t": "CLP=X", "mult": 1, "unit": "CLP",
               "drivers": {"Cobre": "HG=F", "Dólar (DXY)": "DX-Y.NYB", "USD/BRL": "BRL=X", "IPSA": "^IPSA", "VIX": "^VIX"},
               "model": ["HG=F", "DX-Y.NYB"]},
    "oro":    {"name": "Oro (USD/oz)", "t": "GC=F", "mult": 1, "unit": "USD/oz",
               "drivers": {"Dólar (DXY)": "DX-Y.NYB", "Treasury 10A": "^TNX", "Plata": "SI=F", "S&P 500": "^GSPC"},
               "model": ["DX-Y.NYB"], "fred_model": "DFII10"},
    "plata":  {"name": "Plata (USD/oz)", "t": "SI=F", "mult": 1, "unit": "USD/oz",
               "drivers": {"Oro": "GC=F", "Cobre": "HG=F", "Dólar (DXY)": "DX-Y.NYB"}, "model": ["GC=F", "HG=F"]},
    "wti":    {"name": "Petróleo WTI (USD/bbl)", "t": "CL=F", "mult": 1, "unit": "USD/bbl",
               "drivers": {"Brent": "BZ=F", "Dólar (DXY)": "DX-Y.NYB", "Energía (XLE)": "XLE", "S&P 500": "^GSPC"}, "model": ["DX-Y.NYB", "^GSPC"]},
    "litio":  {"name": "Litio (proxy: ETF LIT)", "t": "LIT", "mult": 1, "unit": "USD",
               "drivers": {"SQM": "SQM", "Albemarle": "ALB", "Cobre": "HG=F", "Tesla": "TSLA"}, "model": ["SQM", "ALB"]},
    "dxy":    {"name": "Índice dólar (DXY)", "t": "DX-Y.NYB", "mult": 1, "unit": "pts",
               "drivers": {"Treasury 10A": "^TNX", "EUR/USD": "EURUSD=X", "Oro": "GC=F"}, "model": ["^TNX"]},
    "ipsa":   {"name": "IPSA (Bolsa de Santiago)", "t": "^IPSA", "mult": 1, "unit": "pts",
               "drivers": {"Cobre": "HG=F", "USD/CLP": "CLP=X", "Emergentes (EEM)": "EEM", "S&P 500": "^GSPC"}, "model": ["HG=F", "CLP=X"]},
    "spx":    {"name": "S&P 500", "t": "^GSPC", "mult": 1, "unit": "pts",
               "drivers": {"Treasury 10A": "^TNX", "VIX": "^VIX", "Dólar (DXY)": "DX-Y.NYB", "Petróleo": "CL=F"}, "model": ["^TNX"]},
    "ust10":  {"name": "Treasury 10 años (rendimiento %)", "t": "^TNX", "mult": 1, "unit": "%",
               "drivers": {"Dólar (DXY)": "DX-Y.NYB", "S&P 500": "^GSPC", "Petróleo": "CL=F", "Oro": "GC=F"}, "model": []},
    "brent":  {"name": "Petróleo Brent (USD/bbl)", "t": "BZ=F", "mult": 1, "unit": "USD/bbl",
               "drivers": {"WTI": "CL=F", "Dólar (DXY)": "DX-Y.NYB", "Energía (XLE)": "XLE"}, "model": ["DX-Y.NYB"]},
    "eurusd": {"name": "Euro / Dólar (EUR/USD)", "t": "EURUSD=X", "mult": 1, "unit": "USD",
               "drivers": {"Dólar (DXY)": "DX-Y.NYB", "Treasury 10A": "^TNX"}, "model": []},
}


# ---------------------------------------------------------------------------
# FRED (público, sin clave)
# ---------------------------------------------------------------------------
def fred(series: str, mode: str) -> pd.Series | None:
    if mode == "demo":
        rng = np.random.default_rng(abs(hash(series)) % 2**32)
        if series == "PCOPPUSDM":
            idx = pd.date_range(end=pd.Timestamp(date.today()).replace(day=1) - pd.DateOffset(months=1), periods=60, freq="MS")
            return pd.Series(np.linspace(8500, 11800, 60) * np.exp(rng.normal(0, .04, 60)), index=idx)
        idx = pd.bdate_range(end=pd.Timestamp(date.today()), periods=800)
        base = {"DFII10": 2.9, "DFF": 3.88}.get(series, 1.0)
        return pd.Series(base + np.cumsum(rng.normal(0, .02, 800)) - np.cumsum(rng.normal(0, .02, 800)).mean() * 0, index=idx)
    p = _cache_path("fred", series)
    if os.path.exists(p):
        with open(p, "rb") as f:
            return pickle.load(f)
    try:
        df = pd.read_csv(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}")
        dc = [c for c in df.columns if c.lower() in ("date", "observation_date")][0]
        s = pd.to_numeric(df[series], errors="coerce")
        s.index = pd.to_datetime(df[dc]); s = s.dropna()
        with open(p, "wb") as f:
            pickle.dump(s, f)
        return s
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Cobre LME diario (precio oficial contado, 3 meses e inventarios) desde Westmetall
# ---------------------------------------------------------------------------
LME_URL = "https://www.westmetall.com/en/markdaten.php?action=table&field=LME_Cu_cash"


def _num(x):
    try:
        return float(str(x).replace(",", "").strip())
    except ValueError:
        return np.nan


def lme_copper(mode: str) -> pd.DataFrame | None:
    """DataFrame diario con columnas cash, m3, stock (USD/t y toneladas). None si la fuente no responde."""
    if mode == "demo":
        idx = pd.bdate_range(end=pd.Timestamp(date.today()), periods=780)
        rng = np.random.default_rng(7)
        cash = 11000 * np.exp(np.cumsum(rng.normal(0.0002, 0.012, len(idx))))
        stock = 250000 + np.cumsum(rng.normal(0, 1500, len(idx)))
        return pd.DataFrame({"cash": cash, "m3": cash * 1.003, "stock": stock.clip(80000)}, index=idx)
    p = _cache_path("lme", "cu")
    if os.path.exists(p):
        with open(p, "rb") as f:
            return pickle.load(f)
    try:
        frames = []
        years = [date.today().year, date.today().year - 1, date.today().year - 2]
        for y in years:
            url = LME_URL + ("" if y == date.today().year else f"&year={y}")
            for t in pd.read_html(url):
                if t.shape[1] < 4:
                    continue
                t = t.iloc[:, :4]; t.columns = ["date", "cash", "m3", "stock"]
                t = t[t["date"].astype(str).str.match(r"^\d{1,2}\. ")]
                t["date"] = pd.to_datetime(t["date"], format="%d. %B %Y", errors="coerce")
                for c in ("cash", "m3", "stock"):
                    t[c] = t[c].map(_num)
                frames.append(t.dropna(subset=["date", "cash"]))
        if not frames:
            return None
        df = pd.concat(frames).drop_duplicates("date").set_index("date").sort_index()
        if len(df) < 60:
            return None
        with open(p, "wb") as f:
            pickle.dump(df, f)
        return df
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Técnico
# ---------------------------------------------------------------------------
def technical(s: pd.Series) -> dict:
    s = s.dropna()
    p = float(s.iloc[-1])
    ma = {n: float(s.tail(n).mean()) for n in (20, 50, 200)}
    d = s.diff()
    up, dn = d.clip(lower=0).ewm(alpha=1 / 14).mean(), (-d.clip(upper=0)).ewm(alpha=1 / 14).mean()
    rsi = 100 - 100 / (1 + up / dn.replace(0, np.nan))
    ema12, ema26 = s.ewm(span=12).mean(), s.ewm(span=26).mean()
    macd = ema12 - ema26; sig = macd.ewm(span=9).mean()
    bb_mid = s.rolling(20).mean(); bb_sd = s.rolling(20).std()
    atr = s.diff().abs().rolling(14).mean()     # aproximación con cierres (sin máximos/mínimos intradía)
    last = s.tail(252)
    hi, lo = float(last.max()), float(last.min())
    # Soportes y resistencias: pivotes de 10 días en los últimos 6 meses
    w = s.tail(126); piv_h, piv_l = [], []
    for i in range(10, len(w) - 10):
        seg = w.iloc[i - 10:i + 11]
        if w.iloc[i] == seg.max(): piv_h.append(float(w.iloc[i]))
        if w.iloc[i] == seg.min(): piv_l.append(float(w.iloc[i]))
    res = sorted([x for x in piv_h + [hi] if x > p * 1.003])[:2]
    sup = sorted([x for x in piv_l + [lo] if x < p * 0.997], reverse=True)[:2]
    def r(n): return float(s.iloc[-1] / s.iloc[-n - 1] - 1) if len(s) > n else None
    pts, why = 0, []
    if p > ma[200]: pts += 2; why.append("precio sobre MM200")
    else: pts -= 2; why.append("precio bajo MM200")
    if ma[50] > ma[200]: pts += 1; why.append("MM50 > MM200 (cruce dorado vigente)")
    else: pts -= 1; why.append("MM50 < MM200 (cruce de la muerte vigente)")
    if macd.iloc[-1] > sig.iloc[-1]: pts += 1; why.append("MACD sobre su señal")
    else: pts -= 1; why.append("MACD bajo su señal")
    rv = float(rsi.iloc[-1])
    if rv > 70: pts -= 1; why.append(f"RSI {rv:.0f}: sobrecompra")
    elif rv < 30: pts += 1; why.append(f"RSI {rv:.0f}: sobreventa (posible rebote)")
    else: why.append(f"RSI {rv:.0f}: neutral")
    if (r(63) or 0) > 0: pts += 1
    else: pts -= 1
    label = "Alcista" if pts >= 3 else "Alcista moderado" if pts >= 1 else "Bajista" if pts <= -3 else "Bajista moderado" if pts <= -1 else "Neutral"
    bbp = float((s.iloc[-1] - (bb_mid.iloc[-1] - 2 * bb_sd.iloc[-1])) / (4 * bb_sd.iloc[-1])) if bb_sd.iloc[-1] else None
    return {"price": p, "ma": ma, "rsi": rv, "macd": float(macd.iloc[-1]), "macd_sig": float(sig.iloc[-1]), "bb_pos": bbp,
            "atr": float(atr.iloc[-1]), "hi52": hi, "lo52": lo, "res": res, "sup": sup, "ret1m": r(21), "ret3m": r(63), "ret12m": r(252),
            "label": label, "points": pts, "why": why,
            "series": {"rsi": rsi, "macd": macd, "macd_sig": sig, "bb_up": bb_mid + 2 * bb_sd, "bb_lo": bb_mid - 2 * bb_sd}}


# ---------------------------------------------------------------------------
# Fundamental: drivers, beta y valor justo
# ---------------------------------------------------------------------------
def fair_value(y: pd.Series, X: dict[str, pd.Series]) -> dict | None:
    df = pd.concat({"y": y, **X}, axis=1).dropna().resample("W").last().dropna().tail(156)
    if len(df) < 60:
        return None
    ly = np.log(df["y"].clip(lower=1e-9))
    cols = []
    for k in X:
        col = df[k]
        cols.append(np.log(col.clip(lower=1e-9)) if (col > 0).all() and k not in ("DFII10",) else col)
    A = np.column_stack([np.ones(len(df))] + cols)
    coef, *_ = np.linalg.lstsq(A, ly, rcond=None)
    fit = A @ coef; resid = ly - fit
    z = float(resid.iloc[-1] / resid.std()) if resid.std() else 0.0
    r2 = 1 - float((resid ** 2).sum() / ((ly - ly.mean()) ** 2).sum())
    return {"fair": float(np.exp(fit[-1])), "gap": float(np.exp(resid.iloc[-1]) - 1), "z": z, "r2": r2,
            "coef": dict(zip(["const"] + list(X), [float(c) for c in coef])),
            "hist": pd.DataFrame({"Real": df["y"], "Valor justo (modelo)": np.exp(fit)}, index=df.index)}


def analyze(key: str, mode: str = "live") -> dict:
    a = ASSETS[key]
    m = Market(mode)
    tick = [a["t"]] + list(a["drivers"].values()) + list(a.get("model", []))
    h = m.history_long(list(dict.fromkeys(tick)), years=3)
    if a["t"] not in h:
        return {"ok": False, "msg": f"Sin datos para {a['name']} ({a['t']}).", "errors": m.errors}
    s = h[a["t"]] * a["mult"]
    lme = lme_copper(mode) if key == "cobre" else None
    if lme is not None:
        comex_t = s.copy()
        s = lme["cash"].astype(float)
        h = dict(h); h["_COMEX"] = comex_t
    tech = technical(s)
    rets = s.pct_change()
    drv = []
    for name, t in a["drivers"].items():
        if t not in h:
            drv.append({"Driver": name, "Ticker": t, "Corr 3m": None, "Corr 1a": None, "Beta 1a": None, "Ret 3m driver": None}); continue
        dr = h[t].pct_change()
        j = pd.concat([rets, dr], axis=1).dropna()
        c3 = float(j.tail(63).corr().iloc[0, 1]) if len(j) > 63 else None
        c1 = float(j.tail(252).corr().iloc[0, 1]) if len(j) > 100 else None
        b = float(np.cov(j.tail(252).iloc[:, 0], j.tail(252).iloc[:, 1])[0, 1] / j.tail(252).iloc[:, 1].var()) if len(j) > 100 else None
        dt = h[t]
        drv.append({"Driver": name, "Ticker": t, "Corr 3m": c3, "Corr 1a": c1, "Beta 1a": b,
                    "Ret 3m driver": float(dt.iloc[-1] / dt.iloc[-64] - 1) if len(dt) > 64 else None})
    X = {t: h[t] for t in a.get("model", []) if t in h}
    if a.get("fred_model"):
        fs = fred(a["fred_model"], mode)
        if fs is not None:
            X[a["fred_model"]] = fs
    fv = fair_value(s, X) if X else None
    notes, extra = [], {}
    if key == "cobre" and lme is not None:
        st_ = lme["stock"].dropna()
        chg1m = float(st_.iloc[-1] / st_.iloc[-22] - 1) if len(st_) > 22 else None
        chg3m = float(st_.iloc[-1] / st_.iloc[-64] - 1) if len(st_) > 64 else None
        sp = (h["_COMEX"].reindex(s.index).ffill() / s - 1).dropna()
        extra.update({"lme_cash": float(s.iloc[-1]), "lme_m3": float(lme["m3"].iloc[-1]), "lme_stock": float(st_.iloc[-1]), "stock_chg1m": chg1m, "stock_chg3m": chg3m,
                      "lme_daily": lme.tail(500), "comex_spread": float(sp.iloc[-1]) if len(sp) else None, "comex_spread_series": sp.tail(500)})
        curve = extra["lme_m3"] - extra["lme_cash"]
        notes.append(f"LME oficial contado USD {extra['lme_cash']:,.0f}/t y 3 meses USD {extra['lme_m3']:,.0f}/t al {str(s.index[-1].date())}: "
                     + (f"backwardation de USD {abs(curve):,.0f} (contado sobre futuro) → mercado físico estrecho, señal de demanda firme." if curve < 0 else
                        f"contango de USD {curve:,.0f} → oferta disponible en el corto plazo."))
        if chg1m is not None:
            notes.append(f"Inventarios LME: {extra['lme_stock']:,.0f} t ({chg1m*100:+.1f}% en 1 mes, {chg3m*100:+.1f}% en 3 meses). "
                         + ("Inventarios al alza suelen presionar el precio a la baja." if chg1m > 0.03 else "Inventarios a la baja suelen apoyar el precio." if chg1m < -0.03 else "Inventarios estables."))
        if extra["comex_spread"] is not None:
            notes.append(f"COMEX cotiza {extra['comex_spread']*100:+.1f}% vs LME: " + ("prima alta por aranceles o arbitraje en EE.UU.; para Chile la referencia relevante es la LME." if abs(extra["comex_spread"]) > 0.03 else "diferencia normal entre mercados."))
        notes.append("Fuente LME: precio oficial de liquidación y stocks publicados por Westmetall (republicación de datos LME); verifícalos en lme.com o Cochilco antes de decisiones relevantes.")
    if key == "cobre":
        imf = fred("PCOPPUSDM", mode) if lme is None else None
        if imf is not None and len(imf):
            last_m = imf.index[-1]
            comex_m = s[(s.index >= last_m) & (s.index < last_m + pd.offsets.MonthBegin(1))].mean()
            spread = comex_m / float(imf.iloc[-1]) - 1 if comex_m == comex_m else None
            extra.update({"lme_month": str(last_m.date())[:7], "lme_value": float(imf.iloc[-1]), "comex_vs_lme": spread})
            notes.append(f"Precio global del FMI (base LME) de {str(last_m.date())[:7]}: USD {float(imf.iloc[-1]):,.0f}/t. "
                         + (f"COMEX promedió {spread*100:+.1f}% vs ese valor en el mismo mes: una prima o descuento alto refleja aranceles o arbitraje EE.UU.–resto del mundo, y COMEX deja de ser buen proxy de la LME." if spread is not None else ""))
            extra["lme_series"] = imf.tail(36)
        if "GC=F" in h:
            ratio = (h["HG=F"] / h["GC=F"]).dropna()
            extra["cu_au"] = float(ratio.iloc[-1]); extra["cu_au_chg3m"] = float(ratio.iloc[-1] / ratio.iloc[-64] - 1) if len(ratio) > 64 else None
            notes.append(f"Ratio cobre/oro {extra['cu_au_chg3m']*100:+.1f}% en 3 meses: " + ("sube → el mercado descuenta más crecimiento global." if (extra['cu_au_chg3m'] or 0) > 0 else "baja → señal defensiva / menor crecimiento esperado."))
        notes.append(("PMI de China, inventarios SHFE y curva de costos" if lme is not None else "Inventarios LME/SHFE, PMI de China y curva de costos")
                     + " no están disponibles en fuentes gratuitas: son N/D en este análisis y conviene revisarlos en Cochilco o la LME.")
    if key == "usdclp":
        dff = fred("DFF", mode)
        if dff is not None and len(dff):
            diff = K.CHILE_TPM - float(dff.iloc[-1])
            extra.update({"fed": float(dff.iloc[-1]), "tpm": K.CHILE_TPM, "diff": diff})
            notes.append(f"Diferencial de tasas TPM {K.CHILE_TPM:.2f}% − Fed funds {float(dff.iloc[-1]):.2f}% = {diff:+.2f} pp. "
                         + ("Carry favorable al peso (apoya un CLP más fuerte)." if diff > 0.5 else "Carry estrecho o negativo: menor soporte para el peso."))
        cu = next((d for d in drv if d["Ticker"] == "HG=F"), None)
        if cu and cu["Beta 1a"] is not None:
            notes.append(f"Elasticidad al cobre (beta 1 año): {cu['Beta 1a']:+.2f}. Un alza de 10% del cobre se asocia en promedio a un USD/CLP {cu['Beta 1a']*10:+.1f}%.")
        notes.append(f"Actualiza CHILE_TPM en config.py tras cada reunión del Banco Central (hoy {K.CHILE_TPM:.2f}%).")
    if key == "oro":
        notes.append("El modelo usa la tasa real a 10 años (TIPS, FRED DFII10) y el dólar: tasas reales altas presionan al oro, salvo compras de bancos centrales o demanda de refugio.")
    if key == "litio":
        notes.append("No hay precio spot de litio gratuito y confiable: se usa el ETF LIT como proxy. Para el carbonato de litio, revisa Fastmarkets o Benchmark (pagados).")
    if fv:
        lab = "caro vs fundamentos" if fv["z"] > 1 else "barato vs fundamentos" if fv["z"] < -1 else "en línea con fundamentos"
        notes.insert(0, f"Modelo de valor justo (regresión semanal 3 años, R² {fv['r2']:.2f}): valor justo {fv['fair']:,.2f} {a['unit']}; el precio está {fv['gap']*100:+.1f}% ({fv['z']:+.1f} desv. est.) → {lab}."
                     + (" R² bajo: el modelo explica poco, úsalo con cautela." if fv["r2"] < 0.4 else ""))
    # Veredicto combinado
    tech_pts = tech["points"]; fz = fv["z"] if fv else 0
    if key in ("usdclp", "dxy", "eurusd", "ust10"):
        verdict = f"Técnico {tech['label'].lower()}" + (f"; fundamentalmente {'sobre' if fz > 0 else 'bajo'} su valor justo ({fv['gap']*100:+.1f}%)" if fv else "")
    else:
        stance = ("Sesgo comprador" if tech_pts >= 1 and fz < 1 else "Sesgo vendedor" if tech_pts <= -1 and fz > -1 else
                  "Esperar: técnico y fundamental no coinciden" if (tech_pts >= 1 and fz >= 1) or (tech_pts <= -1 and fz <= -1) else "Neutral")
        verdict = f"{stance} · técnico {tech['label'].lower()}" + (f" · valor justo {fv['gap']*100:+.1f}%" if fv else "")
    name = "Cobre LME oficial contado (USD/t)" if (key == "cobre" and lme is not None) else a["name"]
    return {"ok": True, "key": key, "name": name, "unit": a["unit"], "ticker": a["t"], "series": s, "tech": tech, "drivers": pd.DataFrame(drv),
            "fv": fv, "notes": notes, "extra": extra, "verdict": verdict, "asof": str(pd.Timestamp(s.index[-1]).date()), "errors": m.errors[:10]}


def summary(mode: str = "live") -> pd.DataFrame:
    rows = []
    for k in ASSETS:
        try:
            r = analyze(k, mode)
        except Exception as e:  # un activo con problemas no debe romper el resumen
            rows.append({"Activo": ASSETS[k]["name"], "Veredicto": f"Error: {e}"}); continue
        if not r["ok"]:
            rows.append({"Activo": ASSETS[k]["name"], "Veredicto": r["msg"]}); continue
        t = r["tech"]
        rows.append({"Activo": r["name"], "Precio": t["price"], "Unidad": r["unit"], "1 mes": t["ret1m"], "3 meses": t["ret3m"], "12 meses": t["ret12m"],
                     "RSI": t["rsi"], "Técnico": t["label"], "Vs valor justo": (r["fv"]["gap"] if r["fv"] else None), "Veredicto": r["verdict"], "Fecha dato": r["asof"], "_key": k})
    return pd.DataFrame(rows)
