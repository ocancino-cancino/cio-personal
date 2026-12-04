"""
Screener de mercados (EE.UU., Chile y ETFs) con ranking único y señales:
COMPRAR · COMPRAR POR TRAMOS · MANTENER · ESPERAR · VENDER / REDUCIR · VENTA CORTA (candidata) · EVITAR.

Incluye validación de datos en cada fila (fecha del último precio, consistencia entre fuentes,
moneda) para no decidir con información desactualizada.
"""
from __future__ import annotations
from datetime import date
import numpy as np
import pandas as pd
from .data import Market
from .analytics import analyze_stock, fund_score, technicals
from . import config as K

# Chile (Bolsa de Santiago, sufijo .SN en Yahoo). Precios en CLP: se convierten a USD con CLP=X.
CHILE = ["SQM-B.SN", "CHILE.SN", "BSANTANDER.SN", "BCI.SN", "ITAUCL.SN", "FALABELLA.SN", "CENCOSUD.SN", "COPEC.SN", "CMPC.SN",
         "ENELAM.SN", "ENELCHILE.SN", "LTM.SN", "CCU.SN", "ANDINA-B.SN", "PARAUCO.SN", "ENTEL.SN", "VAPORES.SN", "CAP.SN", "COLBUN.SN",
         "AGUAS-A.SN", "MALLPLAZA.SN", "QUINENCO.SN", "SMU.SN", "CENCOMALLS.SN", "ECL.SN", "IAM.SN", "SONDA.SN", "RIPLEY.SN",
         "CONCHATORO.SN", "SECURITY.SN", "ILC.SN", "SALFACORP.SN", "HABITAT.SN"]

ETFS = {"SPY": "S&P 500", "QQQ": "Nasdaq 100", "IWM": "Russell 2000", "MDY": "S&P 400 Mid Cap", "RSP": "S&P 500 Equal Weight",
        "VTV": "Value EE.UU.", "VUG": "Growth EE.UU.", "QUAL": "Quality", "MTUM": "Momentum", "USMV": "Mínima volatilidad",
        "XLK": "Tecnología", "XLF": "Financiero", "XLE": "Energía", "XLV": "Salud", "XLI": "Industrial", "XLY": "Consumo discrecional",
        "XLP": "Consumo básico", "XLU": "Utilities", "XLB": "Materiales", "XLRE": "Inmobiliario", "XLC": "Comunicaciones",
        "SMH": "Semiconductores", "IGV": "Software", "ITA": "Defensa", "XBI": "Biotecnología", "KRE": "Bancos regionales",
        "GDX": "Mineras de oro", "COPX": "Mineras de cobre", "URA": "Uranio", "EEM": "Emergentes", "EWZ": "Brasil", "EWW": "México",
        "ECH": "Chile", "FXI": "China large caps", "INDA": "India", "EWJ": "Japón", "EWG": "Alemania", "EFA": "Desarrollados ex-EE.UU.",
        "VGK": "Europa", "TLT": "Tesoro 20+ años", "IEF": "Tesoro 7-10 años", "SHY": "Tesoro 1-3 años", "TIP": "TIPS",
        "LQD": "Corporativos IG", "HYG": "High yield", "GLD": "Oro", "SLV": "Plata", "USO": "Petróleo", "DBC": "Commodities"}

US_FALLBACK = list(dict.fromkeys(K.STOCK_UNIVERSE + [
    "AAPL", "TSLA", "LLY", "JPM", "V", "MU", "AMD", "JNJ", "XOM", "WMT", "MA", "ABBV", "COST", "CVX", "PG", "PLTR", "CSCO", "KO", "HD", "MRK",
    "GE", "BAC", "UNH", "PANW", "PM", "INTC", "RTX", "CAT", "TXN", "AMGN", "AMAT", "NFLX", "TMO", "WFC", "LIN", "LRCX", "GS", "IBM", "CRWD",
    "DIS", "GILD", "ORCL", "MS", "MCD", "VZ", "PEP", "GEV", "C", "QCOM", "ABT", "APH", "KLAC", "ANET", "NEE", "UNP", "ADI", "BLK", "AXP",
    "COP", "DE", "CRM", "PFE", "T", "TJX", "SCHW", "ISRG", "ACN", "DHR", "SPGI", "PGR", "UBER", "VRTX", "CB", "LOW", "BA", "MO", "ADP",
    "ETN", "MCK", "BMY", "SBUX", "LMT", "MRVL", "PLD", "MDT", "SYK", "STX", "PH", "COF", "BKNG", "NEM", "CME", "SO", "APP", "CVS", "WDC",
    "DUK", "MPC", "ICE", "MMM", "REGN", "EQIX", "PSX", "NOW", "DELL", "VLO", "ADBE", "GD", "WM", "BX", "EMR", "MSI", "PWR", "FTNT", "CDNS",
    "SNPS", "CEG", "ABNB", "VRT", "FCX", "SLB", "MPWR", "DDOG", "HOOD", "AXON", "FICO", "DECK", "SMCI", "COIN", "RDDT"]))


def sp500_live() -> list[str]:
    """Constituyentes actuales del S&P 500 (Wikipedia). Requiere internet y lxml."""
    try:
        t = pd.read_html("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies")[0]
        return [s.replace(".", "-") for s in t["Symbol"].astype(str)]
    except Exception:
        return []


def _checks(series: pd.Series, info: dict) -> list[str]:
    out = []
    last = series.index[-1]
    if (pd.Timestamp(date.today()) - pd.Timestamp(last).tz_localize(None)).days > 5:
        out.append(f"precio desactualizado (último {pd.Timestamp(last).date()})")
    cp = info.get("currentPrice") or info.get("regularMarketPrice")
    if cp and abs(cp / float(series.iloc[-1]) - 1) > 0.03:
        out.append(f"precio inconsistente entre fuentes ({cp:.2f} vs {float(series.iloc[-1]):.2f})")
    if not info.get("sector"):
        out.append("sin sector")
    for fl in info.get("_fund_flags") or []:
        out.append("discrepancia " + fl)
    return out


def short_signal(a: dict) -> tuple[bool, str]:
    t, v, sc = a["tech"], a["val"], a["score"]["total"]
    mc = a["info"].get("marketCap") or 0
    up = v.get("upside")
    cond = [sc <= 40, not t["above200"], (t.get("mom12_1") or 0) < -0.05, (up is not None and up < -0.15), mc >= 2e9]
    ok = all(cond)
    txt = (f"Score {sc:.0f}, bajo su MM200, momentum 12-1m {(t.get('mom12_1') or 0)*100:+.0f}%, "
           f"precio {(-up*100 if up is not None else 0):.0f}% sobre su valor intrínseco") if ok else ""
    return ok, txt


def run_screen(mode: str = "live", markets=("us", "cl", "etf"), deep_n: int = 160, include_sp500: bool = True) -> dict:
    m = Market(mode)
    us = (sp500_live() if (mode == "live" and include_sp500) else []) or US_FALLBACK
    us = list(dict.fromkeys(us + K.STOCK_UNIVERSE)) if "us" in markets else []
    cl = CHILE if "cl" in markets else []
    et = list(ETFS) if "etf" in markets else []
    hist = m.history(us + cl + et + ["CLP=X", "SPY"])
    clp = float(hist["CLP=X"].iloc[-1]) if "CLP=X" in hist else None
    rows = []
    # 1) Prefiltro rápido por precio: profundizar en los extremos (mejores para comprar, peores para venta corta)
    stocks = [t for t in us + cl if t in hist and len(hist[t]) > 60]
    pre = sorted(stocks, key=lambda t: technicals(hist[t]).get("mom12_1") or 0)
    k = deep_n // 2
    deep = list(dict.fromkeys(pre[-k:] + pre[:k // 2] + [t for t in cl if t in hist]))   # todo Chile, top y bottom de EE.UU.
    for t in deep:
        s = hist[t]
        info = m.info(t, float(s.iloc[-1]))
        if mode == "live" and not info:
            m.errors.append(f"Sin fundamentales para {t}")
            continue
        a = analyze_stock(t, s, info)
        sh, shtxt = short_signal(a)
        act = a["signal"]["action"]
        if act in ("EVITAR", "VENDER / REDUCIR", "VENDER") and sh:
            act = "VENTA CORTA (candidata)"
        cur = info.get("currency") or ("CLP" if t.endswith(".SN") else "USD")
        p = a["tech"]["price"]
        rows.append({"Mercado": "Chile" if t.endswith(".SN") else "EE.UU.", "Tipo": "Acción", "Ticker": t, "Nombre": a["name"], "Sector": a["sector"],
                     "Moneda": cur, "Precio": p, "Precio USD": (p / clp if (cur == "CLP" and clp) else p), "Fecha dato": str(pd.Timestamp(s.index[-1]).date()),
                     "Score": a["score"]["total"], "Momentum 12-1m": a["tech"].get("mom12_1"), "Ret 3m": a["tech"].get("ret3m"),
                     "Valor intrínseco": a["val"]["iv"], "Upside": a["val"]["upside"], "Sobre MM200": a["tech"]["above200"],
                     "Señal": act, "Categoría": a["signal"]["category"],
                     "Sustento": shtxt if act.startswith("VENTA CORTA") else "; ".join(a["signal"]["why"]),
                     "Alertas de datos": "; ".join(_checks(s, info))})
    # 2) ETFs: tendencia, momentum, volatilidad y costo
    for t in et:
        if t not in hist:
            continue
        s = hist[t]
        info = m.info(t, float(s.iloc[-1])) if mode == "live" else {}
        ter = (info.get("netExpenseRatio") or 0.3) if info else 0.3
        fs = fund_score(s, float(ter))
        tc = fs["tech"]
        sig = ("COMPRAR" if fs["total"] >= 70 and tc["above200"] else "MANTENER" if fs["total"] >= 50 else
               "VENTA CORTA (candidata)" if (fs["total"] < 30 and not tc["above200"] and (tc["mom12_1"] or 0) < -0.05) else "EVITAR")
        why = f"Score {fs['total']:.0f}: momentum 12-1m {(tc['mom12_1'] or 0)*100:+.0f}%, {'sobre' if tc['above200'] else 'bajo'} MM200, vol {tc['vol']*100:.0f}%"
        rows.append({"Mercado": "ETF", "Tipo": "ETF", "Ticker": t, "Nombre": ETFS[t], "Sector": ETFS[t], "Moneda": "USD", "Precio": tc["price"],
                     "Precio USD": tc["price"], "Fecha dato": str(pd.Timestamp(s.index[-1]).date()), "Score": fs["total"], "Momentum 12-1m": tc["mom12_1"],
                     "Ret 3m": tc["ret3m"], "Valor intrínseco": None, "Upside": None, "Sobre MM200": tc["above200"], "Señal": sig, "Categoría": "ETF",
                     "Sustento": why, "Alertas de datos": "; ".join(_checks(s, info or {"sector": "ETF", "currentPrice": None}))})
    df = pd.DataFrame(rows)
    if len(df):
        df = df.sort_values("Score", ascending=False).reset_index(drop=True)
        df.insert(0, "Ranking", range(1, len(df) + 1))
    missing = [t for t in us + cl + et if t not in hist]
    return {"table": df, "clp": clp, "missing": missing, "errors": m.errors[:40], "asof": date.today().isoformat(), "mode": mode,
            "n_universe": len(us) + len(cl) + len(et), "n_deep": len(deep)}
