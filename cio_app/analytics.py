"""
Análisis: técnicos, valoración (DCF de 3 escenarios + múltiplos), score 0-100 según la metodología
del proyecto y señales de compra/venta para acciones. Score de fondos para la rotación de ETFs.
"""
from __future__ import annotations
import math
import numpy as np
import pandas as pd
from . import config as K


def _f(x):
    try:
        x = float(x)
        return None if math.isnan(x) or math.isinf(x) else x
    except (TypeError, ValueError):
        return None


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def lin(x, x0, x1):
    """Mapea x linealmente a 0-100 entre x0 (0 puntos) y x1 (100 puntos)."""
    if x is None:
        return None
    if x1 == x0:
        return 50.0
    return clamp((x - x0) / (x1 - x0) * 100, 0, 100)


# ---------------------------------------------------------------------------
# Técnicos
# ---------------------------------------------------------------------------
def technicals(s: pd.Series) -> dict:
    s = s.dropna()
    p = float(s.iloc[-1])
    ma50 = float(s.tail(50).mean()); ma200 = float(s.tail(200).mean())
    def ret(n):
        return float(s.iloc[-1] / s.iloc[-n - 1] - 1) if len(s) > n else None
    m12_1 = float(s.iloc[-22] / s.iloc[-253] - 1) if len(s) > 253 else ret(min(len(s) - 1, 230))
    daily = s.pct_change().dropna()
    vol = float(daily.tail(252).std() * np.sqrt(252))
    last = s.tail(252)
    dd = float((last / last.cummax() - 1).min())
    off_high = float(p / last.max() - 1)
    delta = s.diff().tail(15)
    up, dn = delta.clip(lower=0).mean(), (-delta.clip(upper=0)).mean()
    rsi = float(100 - 100 / (1 + up / dn)) if dn and dn > 0 else 100.0
    return {"price": p, "ma50": ma50, "ma200": ma200, "above200": p > ma200, "ret1m": ret(21), "ret3m": ret(63), "ret6m": ret(126),
            "ret12m": ret(252), "mom12_1": m12_1, "vol": vol, "maxdd1y": dd, "off_high": off_high, "rsi": rsi}


# ---------------------------------------------------------------------------
# Valoración
# ---------------------------------------------------------------------------
def valuation(info: dict, tech: dict) -> dict:
    price = tech["price"]
    shares = _f(info.get("sharesOutstanding"))
    fcf = _f(info.get("freeCashflow"))
    beta = _f(info.get("beta")) or 1.0
    eg, rg = _f(info.get("earningsGrowth")), _f(info.get("revenueGrowth"))
    fwd_eps = _f(info.get("forwardEps")) or _f(info.get("trailingEps"))
    growth_inputs = [x for x in (eg, rg) if x is not None]
    g = clamp(np.mean(growth_inputs), -0.05, 0.25) if growth_inputs else 0.05
    wacc = max(K.MIN_WACC, K.RISK_FREE + clamp(beta, 0.6, 2.0) * K.EQUITY_RISK_PREMIUM)
    # Puente valor empresa → patrimonio: se resta la deuda neta (deuda − caja) por acción.
    # En bancos y aseguradoras la deuda es parte del negocio y el FCF no aplica: no se ajusta.
    debt, cash = _f(info.get("totalDebt")), _f(info.get("totalCash"))
    financial = str(info.get("sector") or "") in ("Financial Services", "Financials")
    nd_ps = ((debt or 0) - (cash or 0)) / shares if (shares and (debt is not None or cash is not None) and not financial) else 0.0

    def dcf(g0, w):
        if not (fcf and shares and fcf > 0):
            return None
        fps = fcf / shares; pv = 0.0; cf = fps
        for yr in range(1, 11):  # 5 años de crecimiento + 5 de convergencia al terminal
            gy = g0 if yr <= 5 else g0 + (K.TERMINAL_GROWTH - g0) * (yr - 5) / 5
            cf *= 1 + gy
            pv += cf / (1 + w) ** yr
        tv = cf * (1 + K.TERMINAL_GROWTH) / (w - K.TERMINAL_GROWTH)
        equity = pv + tv / (1 + w) ** 10 - nd_ps
        return equity if equity > 0 else None

    scen = {"bear": dcf(g * 0.4, wacc + 0.01), "base": dcf(g, wacc), "bull": dcf(min(g * 1.4, 0.30), max(wacc - 0.005, 0.07))}
    # Múltiplos: P/E justo según crecimiento (PEG aprox. 1.4, acotado 10x–28x)
    mult = None
    if fwd_eps and fwd_eps > 0:
        fair_pe = clamp(1.4 * max(g, 0.03) * 100, 10, 28)
        mult = fwd_eps * fair_pe
    if scen["base"] and mult:
        iv = 0.6 * scen["base"] + 0.4 * mult; method = "DCF 60% + múltiplos 40%"
    elif scen["base"]:
        iv = scen["base"]; method = "DCF"
    elif mult:
        iv = mult; method = "Múltiplos (FCF no positivo)"
    else:
        iv = None; method = "N/D"
    if iv is not None:  # evita precisiones absurdas: acota a 0.25x–3x el precio
        iv = clamp(iv, price * 0.25, price * 3)
    for k in scen:
        if scen[k] is not None:
            scen[k] = clamp(scen[k], price * 0.15, price * 4)
    mos = (1 - price / iv) if iv else None
    upside = (iv / price - 1) if iv else None
    # CAGR esperado a 3 años: convergencia al valor intrínseco + crecimiento + dividendo
    raw_dy = _f(info.get("dividendYield")) or 0
    dy = clamp(raw_dy / 100 if raw_dy > 0.25 else raw_dy, 0, 0.08)  # yfinance entrega % o fracción según versión
    # Supuesto conservador: en 3 años el precio cierra el 60% de la brecha con el valor intrínseco
    cagr = None
    if iv:
        p3 = (price + 0.6 * (iv - price)) * (1 + max(g, 0) * 0.5) ** 3
        cagr = clamp((p3 / price) ** (1 / 3) - 1 + dy, -0.30, 0.40)
    # Reverse DCF simple: crecimiento implícito en el precio
    implied = None
    if fcf and shares and fcf > 0:
        lo, hi = -0.10, 0.40
        for _ in range(40):
            mid = (lo + hi) / 2
            v = dcf(mid, wacc)
            lo, hi = (mid, hi) if (v is None or v < price) else (lo, mid)
        implied = (lo + hi) / 2
    return {"iv": iv, "method": method, "scenarios": scen, "mos": mos, "upside": upside, "cagr3y": cagr, "growth": g, "wacc": wacc,
            "implied_growth": implied, "multiples_value": mult, "net_debt_ps": nd_ps, "nd_adjusted": bool(nd_ps)}


# ---------------------------------------------------------------------------
# Score 0-100 (Valoración 20, Crecimiento 20, Calidad 15, Moat 15, FCF 10, Catalizadores 10, Riesgo 10)
# ---------------------------------------------------------------------------
WEIGHTS = {"Valoración": 20, "Crecimiento": 20, "Calidad financiera": 15, "Ventajas competitivas*": 15, "Flujo de caja": 10, "Catalizadores*": 10, "Riesgo": 10}


def _avg(xs):
    xs = [x for x in xs if x is not None]
    return float(np.mean(xs)) if xs else None


def score(info: dict, tech: dict, val: dict) -> dict:
    mcap = _f(info.get("marketCap")); fcf = _f(info.get("freeCashflow")); rev = _f(info.get("totalRevenue"))
    fcf_yield = fcf / mcap if (fcf and mcap) else None
    fcf_margin = fcf / rev if (fcf and rev) else None
    peg = None
    fpe = _f(info.get("forwardPE")); eg = _f(info.get("earningsGrowth"))
    if fpe and eg and eg > 0:
        peg = fpe / (eg * 100)
    de = _f(info.get("debtToEquity"))
    debt, cash, ebitda = _f(info.get("totalDebt")), _f(info.get("totalCash")), _f(info.get("ebitda"))
    nd_ebitda = ((debt or 0) - (cash or 0)) / ebitda if ebitda and ebitda > 0 else None
    tgt = _f(info.get("targetMeanPrice"))
    analyst_up = (tgt / tech["price"] - 1) if tgt else None
    rec = _f(info.get("recommendationMean"))

    parts = {
        "Valoración": _avg([lin(val.get("mos"), -0.3, 0.4), lin(fcf_yield, 0.0, 0.08), lin(-peg if peg else None, -3.0, -0.8)]),
        "Crecimiento": _avg([lin(_f(info.get("revenueGrowth")), -0.05, 0.25), lin(_f(info.get("earningsGrowth")), -0.10, 0.35)]),
        "Calidad financiera": _avg([lin(-de if de is not None else None, -250, -10), lin(-nd_ebitda if nd_ebitda is not None else None, -4, 0.5),
                                    lin(_f(info.get("currentRatio")), 0.7, 2.0)]),
        "Ventajas competitivas*": _avg([lin(_f(info.get("grossMargins")), 0.2, 0.7), lin(_f(info.get("operatingMargins")), 0.05, 0.35),
                                        lin(_f(info.get("returnOnEquity")), 0.05, 0.35)]),
        "Flujo de caja": _avg([lin(fcf_margin, 0.0, 0.25), lin(fcf_yield, 0.0, 0.07)]),
        "Catalizadores*": _avg([lin(analyst_up, -0.1, 0.35), lin(-rec if rec else None, -3.5, -1.5), lin(tech.get("ret3m"), -0.15, 0.15)]),
        "Riesgo": _avg([lin(-(_f(info.get("beta")) or 1.0), -2.0, -0.6), lin(-tech["vol"], -0.6, -0.15), lin(tech["maxdd1y"], -0.6, -0.1)]),
    }
    avail = {k: v for k, v in parts.items() if v is not None}
    total = sum(avail[k] * WEIGHTS[k] for k in avail) / sum(WEIGHTS[k] for k in avail) if avail else 0
    coverage = sum(WEIGHTS[k] for k in avail)
    if coverage < 70:  # datos insuficientes: castigo de confianza
        total *= 0.85
    flags = []
    if fcf is not None and fcf < 0 and (de or 0) > 150:
        flags.append("FCF negativo con deuda alta")
    if nd_ebitda is not None and nd_ebitda > 4:
        flags.append("Deuda neta/EBITDA > 4x")
    if val.get("implied_growth") is not None and val["implied_growth"] > 0.22:
        flags.append(f"El precio implica crecer {val['implied_growth']*100:.0f}% anual por 5 años")
    if mcap is not None and mcap < 3e8:
        flags.append("Microcap (< USD 300M): fuera del IPS")
    return {"total": round(total, 1), "parts": {k: (round(v, 1) if v is not None else None) for k, v in parts.items()}, "coverage": coverage,
            "flags": flags, "fcf_yield": fcf_yield, "fcf_margin": fcf_margin, "peg": peg, "nd_ebitda": nd_ebitda, "analyst_up": analyst_up}


# ---------------------------------------------------------------------------
# Señales
# ---------------------------------------------------------------------------
CATEGORIES = ["Compra potencial de alta convicción", "Compra potencial", "Compra gradual", "Mantener", "Esperar mejor precio", "Reducir exposición", "Evitar"]


def signal(tech: dict, val: dict, sc: dict, held: bool) -> dict:
    s, mos, iv, p = sc["total"], val.get("mos"), val.get("iv"), tech["price"]
    high_risk = tech["vol"] > 0.45 or bool(sc["flags"])
    req = K.MOS_REQUIRED_HIGH_RISK if high_risk else K.MOS_REQUIRED
    entry = iv * (1 - req) if iv else None
    exit_px = iv * (1 + K.OVERVALUED_SELL) if iv else None
    why = []
    if iv is None:
        cat = "Esperar mejor precio" if not held else "Mantener"; why.append("Sin valoración confiable (N/D)")
    elif "Microcap (< USD 300M): fuera del IPS" in sc["flags"] or (sc["flags"] and s < 60):
        cat = "Evitar"; why.append("Señales de alerta: " + "; ".join(sc["flags"]))
    elif s < K.SCORE_EXIT:
        cat = "Evitar" if not held else "Reducir exposición"; why.append(f"Score {s:.0f} < {K.SCORE_EXIT}: fundamentos débiles")
    elif p >= exit_px:
        cat = "Reducir exposición" if held else "Evitar"; why.append(f"Precio {(p/iv-1)*100:.0f}% sobre el valor intrínseco: sobrevalorada")
    elif held and s < K.SCORE_DETERIORATION:
        cat = "Reducir exposición"; why.append(f"Deterioro: score {s:.0f} < {K.SCORE_DETERIORATION}")
    elif p <= entry and s >= K.SCORE_HIGH_CONVICTION and mos >= req + 0.10:
        cat = "Compra potencial de alta convicción"; why.append(f"Margen de seguridad {mos*100:.0f}% y score {s:.0f}")
    elif p <= entry and s >= K.SCORE_BUY:
        cat = "Compra potencial"; why.append(f"Bajo el precio de entrada; margen {mos*100:.0f}%, score {s:.0f}")
    elif mos is not None and mos >= 0.10 and s >= K.SCORE_GRADUAL:
        cat = "Compra gradual"; why.append(f"Margen {mos*100:.0f}% (bajo el {req*100:.0f}% exigido): entrar por tramos")
    elif held:
        cat = "Mantener"; why.append("Fundamentos vigentes, precio razonable")
    else:
        cat = "Esperar mejor precio"; why.append(f"Precio sobre la zona de entrada ({entry:.2f})" if entry else "Esperar")
    # Confirmación técnica (no decide, matiza el timing)
    timing = "Tendencia alcista (sobre MM200)" if tech["above200"] else "Bajo MM200: entrar por tramos, confirmar estabilización"
    action = {"Compra potencial de alta convicción": "COMPRAR", "Compra potencial": "COMPRAR", "Compra gradual": "COMPRAR POR TRAMOS",
              "Mantener": "MANTENER", "Esperar mejor precio": "ESPERAR", "Reducir exposición": "VENDER / REDUCIR", "Evitar": "EVITAR"}[cat]
    if action == "EVITAR" and held:
        action = "VENDER"
    return {"category": cat, "action": action, "entry": entry, "exit": exit_px, "mos_required": req, "why": why, "timing": timing, "high_risk": high_risk}


def analyze_stock(t: str, series: pd.Series, info: dict, held: bool = False) -> dict:
    tech = technicals(series)
    val = valuation(info, tech)
    sc = score(info, tech, val)
    sig = signal(tech, val, sc, held)
    return {"ticker": t, "name": info.get("shortName") or t, "sector": info.get("sector") or "N/D", "info": info, "tech": tech, "val": val, "score": sc, "signal": sig}


# ---------------------------------------------------------------------------
# Fondos (rotación de ETFs dentro de cada clase)
# ---------------------------------------------------------------------------
def fund_score(series: pd.Series, ter: float) -> dict:
    t = technicals(series)
    parts = {
        "Momentum 12-1m": lin(t["mom12_1"], -0.15, 0.25),
        "Momentum 6m": lin(t["ret6m"], -0.10, 0.15),
        "Tendencia (MM200)": 100.0 if t["above200"] else 0.0,
        "Volatilidad": lin(-t["vol"], -0.40, -0.05),
        "Drawdown 1a": lin(t["maxdd1y"], -0.40, -0.03),
        "Costo (TER)": lin(-ter, -0.60, -0.03),
    }
    w = {"Momentum 12-1m": 25, "Momentum 6m": 15, "Tendencia (MM200)": 20, "Volatilidad": 10, "Drawdown 1a": 10, "Costo (TER)": 20}
    tot = sum((parts[k] or 50) * w[k] for k in w) / 100
    return {"total": round(tot, 1), "parts": parts, "tech": t}


# ---------------------------------------------------------------------------
# Catalizadores (caza de oportunidades)
# ---------------------------------------------------------------------------
POS_WORDS = ["beat", "beats", "tops", "raises", "raised", "boost", "record", "upgrade", "upgraded", "outperform", "buyback", "repurchase",
             "approval", "approved", "wins", "contract", "partnership", "surge", "soar", "strong demand", "guidance raise",
             "eleva", "supera", "récord", "recompra", "aprobación", "contrato"]
NEG_WORDS = ["miss", "misses", "cut", "cuts", "lowers", "lowered", "downgrade", "downgraded", "probe", "investigation", "lawsuit", "recall",
             "plunge", "warning", "delay", "resign", "fraud", "layoffs", "weak", "recorta", "no alcanza", "investigación", "demanda", "renuncia"]
CAT_W = {"Revisiones de estimaciones": 25, "Sorpresa en resultados": 20, "Analistas": 15, "Momentum relativo": 20, "Noticias": 10, "Insiders": 10}


def news_sentiment(news: list) -> tuple:
    pos = neg = 0
    for n in news or []:
        t = (n.get("title") or "").lower()
        pos += any(w in t for w in POS_WORDS); neg += any(w in t for w in NEG_WORDS)
    return ((pos - neg) / (pos + neg) if (pos + neg) else None), pos, neg


def catalyst_score(cat: dict, tech: dict, bench_ret3m: float | None) -> dict:
    sp = cat.get("surprises") or []
    s_last = sp[-1] if sp else None; s_avg = float(np.mean(sp[-2:])) if sp else None
    up, dn = cat.get("rev_up"), cat.get("rev_down")
    net_rev = (up - dn) / (up + dn) if (up is not None and dn is not None and (up + dn) > 0) else None
    trend = cat.get("eps_trend_90d")
    ups, dns, ptr, ptc = cat.get("upgrades"), cat.get("downgrades"), cat.get("pt_raises"), cat.get("pt_cuts")
    tot_an = sum(x or 0 for x in (ups, dns, ptr, ptc))
    net_an = (((ups or 0) + (ptr or 0)) - ((dns or 0) + (ptc or 0))) / tot_an if tot_an else None
    rel = (tech["ret3m"] - bench_ret3m) if (tech.get("ret3m") is not None and bench_ret3m is not None) else tech.get("ret3m")
    sent, npos, nneg = news_sentiment(cat.get("news"))
    ins = cat.get("insider_net_pct")
    parts = {
        "Revisiones de estimaciones": _avg([lin(net_rev, -0.8, 0.8), lin(trend, -0.05, 0.08)]),
        "Sorpresa en resultados": _avg([lin(s_avg, -0.04, 0.10), lin(s_last, -0.04, 0.12)]),
        "Analistas": lin(net_an, -0.8, 0.8),
        "Momentum relativo": _avg([lin(rel, -0.10, 0.20), lin(tech["off_high"], -0.25, -0.01), 100.0 if tech["price"] > tech["ma50"] else 20.0]),
        "Noticias": lin(sent, -1, 1),
        "Insiders": (80.0 if ins > 0.005 else 50.0 if ins > -0.02 else 30.0) if ins is not None else None,
    }
    avail = {k: v for k, v in parts.items() if v is not None}
    total = sum(avail[k] * CAT_W[k] for k in avail) / sum(CAT_W[k] for k in avail) if avail else 0
    desc = {
        "Revisiones de estimaciones": f"Estimaciones de EPS: {int(up or 0)}↑ / {int(dn or 0)}↓ en 30 días" + (f", consenso {trend*100:+.1f}% en 90 días" if trend is not None else ""),
        "Sorpresa en resultados": f"Último resultado {s_last*100:+.1f}% vs estimado" if s_last is not None else "Sin datos de sorpresa",
        "Analistas": f"Analistas 90 días: {ups or 0} upgrades, {dns or 0} downgrades, {ptr or 0} alzas de precio objetivo",
        "Momentum relativo": f"Retorno 3m {('%+.1f' % (rel*100)) if rel is not None else 'N/D'}% vs S&P; {abs(tech['off_high'])*100:.0f}% bajo su máximo de 52 semanas",
        "Noticias": f"Noticias recientes: {npos} positivas, {nneg} negativas",
        "Insiders": f"Compras netas de insiders 6m: {ins*100:+.1f}%" if ins is not None else "Sin datos de insiders",
    }
    ranked = sorted(avail.items(), key=lambda kv: -kv[1] * CAT_W[kv[0]])
    main = [desc[k] for k, v in ranked[:2] if v >= 60]
    weak = [desc[k] for k, v in avail.items() if v < 35]
    return {"total": round(total, 1), "parts": {k: (round(v, 1) if v is not None else None) for k, v in parts.items()}, "main": main, "weak": weak,
            "desc": desc, "news": cat.get("news") or [], "next_earnings": cat.get("next_earnings")}


def caza_signal(an: dict, cs: dict, held_cost: float | None = None, held_days: int | None = None) -> dict:
    t, v, q = an["tech"], an["val"], an["score"]["total"]
    p = t["price"]
    daily = t["vol"] / np.sqrt(252)
    stop_d = clamp(2.2 * daily * np.sqrt(10), *K.CAZA_STOP_RANGE)
    tgt_c = [x for x in (_f(an["info"].get("targetMeanPrice")), v.get("iv")) if x and x > p * 1.05]
    target = min(p * 1.6, max(tgt_c)) if tgt_c else p * (1 + 2 * stop_d)
    tsrc = "consenso/valor intrínseco" if tgt_c else "proyección de momentum (sin respaldo de valoración)"
    stop = p * (1 - stop_d)
    rr = (target - p) / (p - stop)
    pot = target / p - 1
    exp_trade = K.CAZA_HIT_RATE * pot - (1 - K.CAZA_HIT_RATE) * stop_d
    flags = an["score"]["flags"]; mcap = _f(an["info"].get("marketCap"))
    why = list(cs["main"]) or ["Sin catalizador dominante"]
    if held_cost:
        sp = held_cost * (1 - stop_d); gain = p / held_cost - 1
        if gain > 0.15:
            sp = max(sp, held_cost)                      # protege el capital
        if gain > 2 * stop_d:
            sp = max(sp, p * (1 - stop_d))               # stop móvil: asegura ganancias
        if p <= sp:
            st, act = "Stop alcanzado", "VENDER"
            why = [f"Precio {p:.2f} ≤ stop {sp:.2f}: se cumple la regla de salida (pérdida acotada)."]
        elif p >= target * 0.98:
            st, act = "Objetivo alcanzado", "TOMAR UTILIDAD 50%"
            why = [f"Llegó al objetivo ({target:.2f}). Vender la mitad y subir el stop al costo ({held_cost:.2f})."]
        elif cs["total"] < 45:
            st, act = "Catalizador deteriorado", "VENDER"
            why = ["El catalizador se debilitó: " + "; ".join(cs["weak"] or ["score de catalizadores < 45"])]
        elif held_days is not None and held_days > K.CAZA_TIME_STOP_DAYS and gain < 0.05:
            st, act = "Stop de tiempo", "VENDER"
            why = [f"{held_days} días sin avance (> {K.CAZA_TIME_STOP_DAYS}): liberar capital para mejores ideas."]
        else:
            st, act = "En curso", "MANTENER"
            why = [f"G/P {gain*100:+.1f}%. Stop {sp:.2f}, objetivo {target:.2f}."] + why
        return {"status": st, "action": act, "target": target, "stop": sp, "rr": rr, "potential": pot, "stop_dist": stop_d, "exp_trade": exp_trade, "why": why, "tsrc": tsrc}
    blockers = []
    if mcap is not None and mcap < K.CAZA_MIN_MCAP: blockers.append("capitalización < USD 1.000M")
    if any("FCF negativo" in f or "Microcap" in f for f in flags): blockers.append("; ".join(flags))
    if q < K.CAZA_MIN_QUALITY: blockers.append(f"calidad fundamental {q:.0f} < {K.CAZA_MIN_QUALITY}")
    if rr < K.CAZA_MIN_RR: blockers.append(f"R/R {rr:.1f} < {K.CAZA_MIN_RR}")
    if not tgt_c and cs["total"] < 75: blockers.append("objetivo sin respaldo de valoración (exige catalizadores ≥ 75)")
    iv = v.get("iv")
    if an["signal"]["category"] == "Evitar":
        blockers.append("el análisis fundamental la clasifica como Evitar: " + "; ".join(an["signal"]["why"]))
    elif iv and p > iv * 1.5:
        blockers.append(f"precio {(p/iv-1)*100:.0f}% sobre su valor intrínseco: el catalizador no compensa la sobrevaloración")
    if cs["total"] >= K.CAZA_MIN_CATALYST and not blockers and p > t["ma50"]:
        st, act = "Compra táctica", "COMPRA TÁCTICA"
    elif cs["total"] >= K.CAZA_MIN_CATALYST and not blockers:
        st, act = "Esperar confirmación", "VIGILAR"; why.append("Precio bajo su media de 50 días: esperar que la recupere")
    elif cs["total"] >= 55 and q >= 45:
        st, act = "Vigilar", "VIGILAR"
        if blockers: why.append("Pendiente: " + "; ".join(blockers))
    else:
        st, act = "Sin catalizador suficiente", "DESCARTAR"
        if blockers: why.append("; ".join(blockers))
    return {"status": st, "action": act, "target": target, "stop": stop, "rr": rr, "potential": pot, "stop_dist": stop_d, "exp_trade": exp_trade, "why": why, "tsrc": tsrc}
