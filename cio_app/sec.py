"""
Fundamentales desde SEC EDGAR (XBRL companyfacts): fuente PRIMARIA para empresas que reportan
a la SEC en US-GAAP y USD (10-K / 10-Q). Yahoo queda de respaldo para lo que la SEC no tiene
(estimaciones, precio objetivo, beta) y para empresas extranjeras (20-F en IFRS u otra moneda).

La SEC exige un User-Agent con nombre y email reales (config.SEC_USER_AGENT o la barra lateral)
y un máximo de 10 consultas por segundo.
"""
from __future__ import annotations
import json, os, pickle, time, urllib.request
from datetime import date, timedelta
from . import config as K
from .data import _cache_path

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"

FLOW = {
    "revenue": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "RevenuesNetOfInterestExpense",
                "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet", "SalesRevenueGoodsNet"],
    "gross_profit": ["GrossProfit"],
    "operating_income": ["OperatingIncomeLoss"],
    "net_income": ["NetIncomeLoss", "ProfitLoss", "NetIncomeLossAvailableToCommonStockholdersBasic"],
    "ocf": ["NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
    "eps": ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted"],
    "interest": ["InterestExpense", "InterestExpenseNonoperating"],
}
INSTANT = {
    "cash": ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
    "debt_lt": ["LongTermDebtNoncurrent", "LongTermDebt"],
    "debt_st": ["LongTermDebtCurrent", "DebtCurrent", "ShortTermBorrowings"],
    "equity": ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "assets_c": ["AssetsCurrent"], "liab_c": ["LiabilitiesCurrent"],
}


class SECError(Exception):
    pass


def user_agent() -> str:
    from .store import get_setting
    return (get_setting("sec_ua", "") or K.SEC_USER_AGENT or os.environ.get("SEC_USER_AGENT", "")).strip()


def _get(url: str, kind: str, key: str):
    p = _cache_path(kind, key)
    if os.path.exists(p):
        with open(p, "rb") as f:
            return pickle.load(f)
    ua = user_agent()
    if "@" not in ua:
        raise SECError("Falta el User-Agent de la SEC (nombre y email).")
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Encoding": "identity"})
    time.sleep(0.12)  # < 10 consultas por segundo
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read().decode("utf-8"))
    with open(p, "wb") as f:
        pickle.dump(data, f)
    return data


def cik_map() -> dict:
    d = _get(TICKERS_URL, "secmap", "all")
    return {v["ticker"].upper().replace(".", "-"): str(v["cik_str"]).zfill(10) for v in d.values()}


def _d(s):
    return date.fromisoformat(s)


def _facts(cf, concept, unit):
    node = cf.get("facts", {}).get("us-gaap", {}).get(concept)
    return (node or {}).get("units", {}).get(unit, [])


def _durations(cf, concepts, unit="USD"):
    """{(start,end): (val, filed)} usando la presentación más reciente de cada período."""
    out = {}
    for c in concepts:
        for f in _facts(cf, c, unit):
            if "start" not in f or f.get("form", "").split("/")[0] not in ("10-Q", "10-K"):
                continue
            k = (f["start"], f["end"])
            if k not in out or f.get("filed", "") > out[k][1]:
                out[k] = (f["val"], f.get("filed", ""), c)
        if out:
            return out
    return out


def _ttm(per: dict):
    """TTM = último año fiscal + YTD actual − YTD del año anterior (funciona con flujos acumulados de los 10-Q)."""
    if not per:
        return None, None
    ends = sorted({e for (_, e) in per})
    last_end = ends[-1]
    cands = [(s, e, v) for (s, e), (v, *_ ) in per.items() if e == last_end]
    s, e, v = max(cands, key=lambda x: (_d(x[1]) - _d(x[0])).days)
    days = (_d(e) - _d(s)).days
    if 350 <= days <= 380:
        return v, e
    annual = [(s2, e2, v2) for (s2, e2), (v2, *_ ) in per.items() if 350 <= (_d(e2) - _d(s2)).days <= 380 and _d(e2) <= _d(s) + timedelta(days=5) and _d(e2) >= _d(s) - timedelta(days=5)]
    prev = [(s2, e2, v2) for (s2, e2), (v2, *_ ) in per.items() if abs((_d(e2) - (_d(e) - timedelta(days=365))).days) <= 10 and abs(((_d(e2) - _d(s2)).days) - days) <= 10]
    if annual and prev:
        return annual[0][2] + v - prev[0][2], e
    return None, e


def _quarters(per: dict) -> dict:
    q = {e: v for (s, e), (v, *_ ) in per.items() if 80 <= (_d(e) - _d(s)).days <= 100}
    # Q4 derivado = año − 3 trimestres
    for (s, e), (v, *_ ) in per.items():
        if 350 <= (_d(e) - _d(s)).days <= 380 and e not in q:
            inside = [qe for qe in q if _d(s) < _d(qe) < _d(e)]
            if len(inside) == 3:
                q[e] = v - sum(q[x] for x in inside)
    return q


def _yoy_q(q: dict):
    if not q:
        return None
    e = max(q)
    tgt = _d(e) - timedelta(days=365)
    prev = [x for x in q if abs((_d(x) - tgt).days) <= 10]
    if not prev or not q[prev[0]]:
        return None
    return q[e] / q[prev[0]] - 1 if q[prev[0]] > 0 else None


def _instant(cf, concepts):
    best = None
    for c in concepts:
        for f in _facts(cf, c, "USD"):
            if "start" in f or f.get("form", "").split("/")[0] not in ("10-Q", "10-K"):
                continue
            if best is None or (f["end"], f.get("filed", "")) > (best["end"], best.get("filed", "")):
                best = f
        if best:
            return best["val"], best["end"]
    return None, None


def fundamentals(ticker: str) -> dict:
    """Devuelve claves compatibles con el diccionario de Yahoo (para que el resto del motor no cambie)."""
    cmap = cik_map()
    cik = cmap.get(ticker.upper())
    if not cik:
        return {}
    cf = _get(FACTS_URL.format(cik=cik), "secfacts", cik)
    if not cf.get("facts", {}).get("us-gaap"):
        return {"_sec_note": "sin datos US-GAAP (probablemente reporta 20-F/IFRS)"}
    per = {k: _durations(cf, v) for k, v in FLOW.items() if k != "eps"}
    per["eps"] = _durations(cf, FLOW["eps"], "USD/shares")
    ttm = {k: _ttm(v)[0] for k, v in per.items()}
    asof = _ttm(per["revenue"])[1] or _ttm(per["net_income"])[1]
    q = {k: _quarters(per[k]) for k in ("revenue", "net_income", "eps")}
    inst = {k: _instant(cf, v) for k, v in INSTANT.items()}
    debt = (inst["debt_lt"][0] or 0) + (inst["debt_st"][0] or 0)
    eq = inst["equity"][0]
    eps_q = q["eps"]
    eps_ttm = sum(eps_q[e] for e in sorted(eps_q)[-4:]) if len(eps_q) >= 4 else None
    shares = None
    for f in cf.get("facts", {}).get("dei", {}).get("EntityCommonStockSharesOutstanding", {}).get("units", {}).get("shares", []):
        if shares is None or f["end"] > shares[1]:
            shares = (f["val"], f["end"])
    rev, ni = ttm.get("revenue"), ttm.get("net_income")
    fcf = (ttm["ocf"] - abs(ttm["capex"] or 0)) if ttm.get("ocf") is not None else None
    out = {
        "totalRevenue": rev, "freeCashflow": fcf, "operatingCashflow": ttm.get("ocf"),
        "grossMargins": (ttm["gross_profit"] / rev) if (ttm.get("gross_profit") and rev) else None,
        "operatingMargins": (ttm["operating_income"] / rev) if (ttm.get("operating_income") is not None and rev) else None,
        "profitMargins": (ni / rev) if (ni is not None and rev) else None,
        "revenueGrowth": _yoy_q(q["revenue"]), "earningsGrowth": _yoy_q(q["net_income"]),
        "totalCash": inst["cash"][0], "totalDebt": debt if debt else None,
        "returnOnEquity": (ni / eq) if (ni is not None and eq and eq > 0) else None,
        "debtToEquity": (debt / eq * 100) if (eq and eq > 0) else None,
        "currentRatio": (inst["assets_c"][0] / inst["liab_c"][0]) if (inst["assets_c"][0] and inst["liab_c"][0]) else None,
        "trailingEps": eps_ttm, "sharesOutstanding": shares[0] if shares else None,
        "_interest_cov": (ttm["operating_income"] / ttm["interest"]) if (ttm.get("operating_income") and ttm.get("interest")) else None,
        "_sec_asof": asof, "_sec_cik": cik,
    }
    return {k: v for k, v in out.items() if v is not None}


def merge(ticker: str, yahoo: dict) -> dict:
    """SEC primero, Yahoo de respaldo. Marca la fuente y las discrepancias relevantes."""
    info = dict(yahoo or {})
    if ticker.endswith(".SN") or not user_agent():
        info["_fund_source"] = "Yahoo Finance"
        return info
    try:
        s = fundamentals(ticker)
    except Exception as e:
        info["_fund_source"] = f"Yahoo Finance (SEC no disponible: {str(e)[:60]})"
        return info
    if not s or "_sec_note" in s:
        info["_fund_source"] = "Yahoo Finance" + (f" ({s['_sec_note']})" if s.get("_sec_note") else "")
        return info
    flags = []
    yr = info.get("totalRevenue")
    if yr and s.get("totalRevenue") and abs(s["totalRevenue"] / yr - 1) > 0.15:
        flags.append(f"ingresos SEC {s['totalRevenue']/1e9:,.1f}B vs Yahoo {yr/1e9:,.1f}B")
    info.update({k: v for k, v in s.items() if not k.startswith("_")})
    price = info.get("currentPrice")
    if price and s.get("sharesOutstanding"):
        info["marketCap"] = price * s["sharesOutstanding"]
    if price and s.get("trailingEps") and s["trailingEps"] > 0:
        info["trailingPE"] = price / s["trailingEps"]
    info["_fund_source"] = f"SEC EDGAR (10-K/10-Q, período al {s.get('_sec_asof')})"
    info["_fund_flags"] = flags
    return info
