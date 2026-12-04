"""
Capa de datos: precios y fundamentales.
- Modo "live": yfinance (Yahoo Finance) con caché diaria en disco.
- Modo "demo": datos SIMULADOS y deterministas, solo para probar la app sin internet.
"""
from __future__ import annotations
import hashlib, json, os, pickle, time
from datetime import date, datetime
import numpy as np
import pandas as pd

CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".cache")
os.makedirs(CACHE_DIR, exist_ok=True)

FUND_KEYS = ["shortName", "sector", "industry", "country", "currency", "marketCap", "currentPrice", "trailingPE", "forwardPE",
             "pegRatio", "priceToBook", "priceToSalesTrailing12Months", "enterpriseValue", "enterpriseToEbitda", "enterpriseToRevenue",
             "returnOnEquity", "returnOnAssets", "grossMargins", "operatingMargins", "ebitdaMargins", "profitMargins",
             "revenueGrowth", "earningsGrowth", "debtToEquity", "currentRatio", "quickRatio", "totalCash", "totalDebt", "ebitda",
             "freeCashflow", "operatingCashflow", "totalRevenue", "sharesOutstanding", "beta", "trailingEps", "forwardEps",
             "targetMeanPrice", "recommendationMean", "numberOfAnalystOpinions", "dividendYield", "fiftyTwoWeekHigh", "fiftyTwoWeekLow"]


PRICE_KINDS = ("px", "pxl", "macro")


def _bucket(kind: str) -> str:
    """Precios: se renuevan cada PRICE_TTL_MIN minutos. Fundamentales, catálogos y noticias: una vez al día."""
    from . import config as K
    if kind in PRICE_KINDS:
        now = datetime.now()
        b = (now.hour * 60 + now.minute) // max(1, K.PRICE_TTL_MIN)
        return f"{date.today().isoformat()}_{b}"
    return date.today().isoformat()


def _cache_path(kind: str, key: str) -> str:
    return os.path.join(CACHE_DIR, f"{kind}_{key.replace('^', '_').replace('=', '_').replace('/', '_')}_{_bucket(kind)}.pkl")


def last_download_time() -> str | None:
    fs = [os.path.join(CACHE_DIR, f) for f in os.listdir(CACHE_DIR) if f.startswith("px_")]
    return datetime.fromtimestamp(max(os.path.getmtime(f) for f in fs)).strftime("%d-%m-%Y %H:%M") if fs else None


def purge_old_cache(days: int = 3):
    lim = time.time() - days * 86400
    for f in os.listdir(CACHE_DIR):
        fp = os.path.join(CACHE_DIR, f)
        if os.path.getmtime(fp) < lim:
            try:
                os.remove(fp)
            except OSError:
                pass


def _cached(kind, key, fn):
    p = _cache_path(kind, key)
    if os.path.exists(p):
        with open(p, "rb") as f:
            return pickle.load(f)
    val = fn()
    if val is not None:
        with open(p, "wb") as f:
            pickle.dump(val, f)
    return val


# ---------------------------------------------------------------------------
# LIVE (yfinance)
# ---------------------------------------------------------------------------
def _live_history(tickers: list[str], period="2y", kind="px") -> dict[str, pd.Series]:
    import yfinance as yf
    out, missing = {}, []
    for t in tickers:
        p = _cache_path(kind, t)
        if os.path.exists(p):
            with open(p, "rb") as f:
                out[t] = pickle.load(f)
        else:
            missing.append(t)
    if missing:
        df = yf.download(missing, period=period, auto_adjust=True, progress=False, group_by="ticker", threads=True)
        for t in missing:
            try:
                s = (df[t]["Close"] if len(missing) > 1 else df["Close"]).dropna()
                if isinstance(s, pd.DataFrame):
                    s = s.iloc[:, 0]
                if len(s) > 50:
                    out[t] = s
                    with open(_cache_path(kind, t), "wb") as f:
                        pickle.dump(s, f)
            except Exception:
                pass
    return out


def _live_info(t: str) -> dict:
    import yfinance as yf
    def fetch():
        try:
            info = yf.Ticker(t).info or {}
            return {k: info.get(k) for k in FUND_KEYS}
        except Exception:
            return None
    return _cached("info", t, fetch) or {}


# ---------------------------------------------------------------------------
# DEMO (simulado)
# ---------------------------------------------------------------------------
def _seed(t: str) -> int:
    return int(hashlib.md5(t.encode()).hexdigest()[:8], 16)


def _demo_history(t: str, days=504) -> pd.Series:
    if t == "^GSPC":  # el índice demo sigue al ETF VOO demo
        v = _demo_history("VOO", days)
        return v / v.iloc[-1] * 7400
    rng = np.random.default_rng(_seed(t))
    idx = pd.bdate_range(end=pd.Timestamp(date.today()), periods=days)
    if t in ("SGOV", "BIL"):
        vol, drift, p0 = 0.0005, 0.039 / 252, 100
    elif t in ("SCHP", "VTIP", "TIP", "VGIT", "IEF", "SHY", "VCIT", "LQD"):
        vol, drift, p0 = 0.004, rng.normal(0.02, 0.03) / 252, rng.uniform(25, 110)
    elif t in ("VOO", "RSP", "QUAL", "VTV", "IEFA", "VEA", "EFV", "IEMG", "EMXC", "VWO", "ECH", "GLDM", "IAU", "UPRO", "SPY"):
        vol, drift, p0 = (0.03 if t == "UPRO" else 0.011), rng.normal(0.06, 0.07) / 252, rng.uniform(30, 600)
    elif t.startswith("^") or "=" in t or t.endswith(".NYB"):
        levels = {"^GSPC": 7400, "^VIX": 19, "^TNX": 5.05, "DX-Y.NYB": 102.5, "CLP=X": 1035, "GC=F": 3780, "HG=F": 5.75, "CL=F": 84, "SI=F": 48, "BZ=F": 88, "CNY=X": 7.1, "EURUSD=X": 1.08, "BRL=X": 5.6, "^IPSA": 8800}
        p0 = levels.get(t, 100); vol, drift = 0.01, 0.0
    else:
        vol = rng.uniform(0.010, 0.022); drift = rng.normal(0.08, 0.15) / 252; p0 = rng.uniform(20, 600)
    r = rng.normal(drift, vol, days)
    s = pd.Series(p0 * np.exp(np.cumsum(r)), index=idx)
    if t.startswith("^") or "=" in t or t.endswith(".NYB"):  # anclar al nivel de referencia actual
        levels = {"^GSPC": 7400, "^VIX": 19, "^TNX": 5.05, "DX-Y.NYB": 102.5, "CLP=X": 1035, "GC=F": 3780, "HG=F": 5.75, "CL=F": 84, "SI=F": 48, "BZ=F": 88, "CNY=X": 7.1, "EURUSD=X": 1.08, "BRL=X": 5.6, "^IPSA": 8800}
        s = s / s.iloc[-1] * levels.get(t, s.iloc[-1])
    return s


SECTORS = ["Technology", "Financial Services", "Healthcare", "Consumer Defensive", "Energy", "Basic Materials", "Industrials", "Real Estate", "Communication Services", "Utilities"]


def _demo_info(t: str, price: float) -> dict:
    rng = np.random.default_rng(_seed(t) + 7)
    shares = rng.uniform(0.3e9, 8e9)
    mcap = price * shares
    pe = rng.uniform(11, 42)
    eps = price / pe
    margin = rng.uniform(0.06, 0.32)
    rev = eps * shares / margin
    fcf = mcap * rng.normal(0.04, 0.02)
    g = rng.normal(0.08, 0.07)
    return {
        "shortName": f"{t} (demo)", "sector": SECTORS[_seed(t) % len(SECTORS)], "industry": "Demo", "country": "Demo", "currency": "CLP" if t.endswith(".SN") else "USD",
        "marketCap": mcap, "currentPrice": price, "trailingPE": pe, "forwardPE": pe / (1 + g) if g > -0.9 else None,
        "priceToBook": rng.uniform(1, 12), "priceToSalesTrailing12Months": mcap / rev, "enterpriseToEbitda": rng.uniform(6, 30),
        "returnOnEquity": rng.uniform(0.04, 0.40), "returnOnAssets": rng.uniform(0.01, 0.2), "grossMargins": rng.uniform(0.2, 0.8),
        "operatingMargins": margin * 1.25, "ebitdaMargins": margin * 1.5, "profitMargins": margin,
        "revenueGrowth": g, "earningsGrowth": g * rng.uniform(0.6, 1.6), "debtToEquity": rng.uniform(5, 220),
        "currentRatio": rng.uniform(0.7, 3), "quickRatio": rng.uniform(0.5, 2.5), "totalCash": rev * 0.1, "totalDebt": rev * rng.uniform(0, 0.8),
        "ebitda": rev * margin * 1.5, "freeCashflow": fcf, "operatingCashflow": abs(fcf) * 1.3, "totalRevenue": rev, "sharesOutstanding": shares,
        "beta": rng.uniform(0.5, 1.8), "trailingEps": eps, "forwardEps": eps * (1 + g), "targetMeanPrice": price * rng.uniform(0.85, 1.35),
        "recommendationMean": rng.uniform(1.5, 3.2), "numberOfAnalystOpinions": int(rng.integers(5, 45)), "dividendYield": rng.uniform(0, 4),
    }


# ---------------------------------------------------------------------------
# API pública
# ---------------------------------------------------------------------------
class Market:
    def __init__(self, mode: str = "live"):
        self.mode = mode
        self.errors: list[str] = []

    def history(self, tickers: list[str]) -> dict[str, pd.Series]:
        tickers = list(dict.fromkeys(tickers))
        if self.mode == "demo":
            return {t: _demo_history(t) for t in tickers}
        try:
            h = _live_history(tickers)
        except Exception as e:
            self.errors.append(f"Error descargando precios: {e}")
            h = {}
        for t in tickers:
            if t not in h:
                self.errors.append(f"Sin precios para {t}")
        return h

    def info(self, t: str, price: float | None = None) -> dict:
        if self.mode == "demo":
            d = _demo_info(t, price or _demo_history(t).iloc[-1]); d["_fund_source"] = "Simulado (demo)"
            return d
        from .sec import merge
        y = _live_info(t)
        return merge(t, y) if y else y

    def history_long(self, tickers: list[str], years: int = 12) -> dict[str, pd.Series]:
        tickers = list(dict.fromkeys(tickers))
        if self.mode == "demo":
            return {t: _demo_history(t, days=252 * years) for t in tickers}
        try:
            return _live_history(tickers, period=f"{years}y", kind="pxl")
        except Exception as e:
            self.errors.append(f"Error descargando historia larga: {e}")
            return {}

    def catalyst(self, t: str) -> dict:
        return _demo_catalyst(t) if self.mode == "demo" else _live_catalyst(t)

    def discover(self, limit: int) -> list[str]:
        if self.mode == "demo":
            return []
        try:
            return discover(limit)
        except Exception as e:
            self.errors.append(f"Descubrimiento dinámico no disponible: {e}")
            return []

    def infos(self, tickers: list[str], prices: dict[str, float]) -> dict[str, dict]:
        out = {}
        for t in tickers:
            out[t] = self.info(t, prices.get(t))
            if self.mode == "live":
                time.sleep(0.05)
        return out


# ---------------------------------------------------------------------------
# CATALIZADORES: resultados, revisiones, analistas, noticias, insiders
# ---------------------------------------------------------------------------
def _df_records(df):
    try:
        return df.reset_index().to_dict("records") if df is not None and len(df) else []
    except Exception:
        return []


def _live_catalyst(t: str) -> dict:
    import yfinance as yf
    def fetch():
        tk = yf.Ticker(t); out = {}
        try:
            eh = tk.earnings_history
            if eh is not None and len(eh) and "surprisePercent" in eh:
                sp = [float(x) for x in eh["surprisePercent"].dropna().tail(4)]
                if sp and np.median(np.abs(sp)) > 1.5:   # vino en %, no en fracción
                    sp = [x / 100 for x in sp]
                out["surprises"] = sp
        except Exception:
            pass
        try:
            er = tk.eps_revisions
            if er is not None and len(er):
                cols = {c.lower(): c for c in er.columns}
                up = er[cols.get("uplast30days")].fillna(0).sum() if "uplast30days" in cols else 0
                dn = er[cols.get("downlast30days")].fillna(0).sum() if "downlast30days" in cols else 0
                out["rev_up"], out["rev_down"] = float(up), float(dn)
        except Exception:
            pass
        try:
            et = tk.eps_trend
            if et is not None and len(et):
                chg = []
                for per in ("0y", "+1y"):
                    if per in et.index and "current" in et and "90daysAgo" in et:
                        c, a = et.loc[per, "current"], et.loc[per, "90daysAgo"]
                        if a and c and a > 0:
                            chg.append(float(c / a - 1))
                if chg:
                    out["eps_trend_90d"] = float(np.mean(chg))
        except Exception:
            pass
        try:
            ud = tk.upgrades_downgrades
            if ud is not None and len(ud):
                ud = ud.copy(); ud.index = pd.to_datetime(ud.index, utc=True, errors="coerce")
                rec = ud[ud.index >= pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=90)]
                act = rec["Action"].astype(str).str.lower() if "Action" in rec else pd.Series(dtype=str)
                out["upgrades"], out["downgrades"] = int((act == "up").sum()), int((act == "down").sum())
                if "priceTargetAction" in rec:
                    pta = rec["priceTargetAction"].astype(str).str.lower()
                    out["pt_raises"], out["pt_cuts"] = int(pta.str.contains("raise").sum()), int(pta.str.contains("lower").sum())
        except Exception:
            pass
        try:
            news = []
            for n in (tk.news or [])[:12]:
                c = n.get("content", n)
                title = c.get("title"); url = (c.get("canonicalUrl") or {}).get("url") or c.get("link")
                prov = (c.get("provider") or {}).get("displayName") or c.get("publisher")
                date_ = c.get("pubDate") or (pd.Timestamp(c["providerPublishTime"], unit="s").isoformat() if c.get("providerPublishTime") else None)
                if title:
                    news.append({"title": title, "url": url, "source": prov, "date": str(date_)[:10] if date_ else None})
            out["news"] = news
        except Exception:
            pass
        try:
            cal = tk.calendar
            ed = cal.get("Earnings Date") if isinstance(cal, dict) else None
            if ed:
                out["next_earnings"] = str(ed[0])[:10]
        except Exception:
            pass
        try:
            ip = tk.insider_purchases
            if ip is not None and len(ip):
                lab = ip.iloc[:, 0].astype(str).str.lower()
                row = ip[lab.str.contains("% net")]
                if len(row):
                    v = row.iloc[0, 1]
                    out["insider_net_pct"] = float(v) if v is not None else None
        except Exception:
            pass
        return out
    return _cached("cat", t, fetch) or {}


POS_HEAD = ["eleva guidance", "supera estimaciones", "contrato récord", "upgrade a compra", "aprobación regulatoria", "recompra de acciones", "ventas récord"]
NEG_HEAD = ["recorta guidance", "no alcanza estimaciones", "downgrade", "investigación regulatoria", "demanda colectiva", "renuncia del CFO"]


def _demo_catalyst(t: str) -> dict:
    rng = np.random.default_rng(_seed(t) + 99)
    mood = rng.normal(0.1, 0.6)
    up, dn = int(max(0, rng.normal(6 + 6 * mood, 4))), int(max(0, rng.normal(4 - 4 * mood, 3)))
    heads = []
    for i in range(int(rng.integers(2, 6))):
        pool = POS_HEAD if rng.random() < 0.5 + 0.35 * np.tanh(mood) else NEG_HEAD
        heads.append({"title": f"(demo) {t} {pool[int(rng.integers(0, len(pool)))]}", "url": None, "source": "Simulado",
                      "date": (pd.Timestamp(date.today()) - pd.Timedelta(days=int(rng.integers(0, 20)))).strftime("%Y-%m-%d")})
    return {"surprises": [float(rng.normal(0.03 + 0.05 * mood, 0.05)) for _ in range(4)], "rev_up": up, "rev_down": dn,
            "eps_trend_90d": float(rng.normal(0.01 + 0.04 * mood, 0.03)), "upgrades": int(max(0, rng.normal(1.5 + 2 * mood, 1.5))),
            "downgrades": int(max(0, rng.normal(1 - mood, 1))), "pt_raises": int(max(0, rng.normal(4 + 4 * mood, 2))), "pt_cuts": int(max(0, rng.normal(2 - 2 * mood, 1.5))),
            "news": heads, "next_earnings": (pd.Timestamp(date.today()) + pd.Timedelta(days=int(rng.integers(5, 85)))).strftime("%Y-%m-%d"),
            "insider_net_pct": float(rng.normal(0, 0.05))}


def discover(limit: int) -> list[str]:
    """Amplía el universo con screens predefinidos de Yahoo (solo modo en vivo)."""
    import yfinance as yf
    from . import config as K
    def fetch():
        found = []
        for q in K.DISCOVERY_SCREENS:
            try:
                res = yf.screen(q, count=25)
                for qt in res.get("quotes", []):
                    sym, mc, px_ = qt.get("symbol"), qt.get("marketCap") or 0, qt.get("regularMarketPrice") or 0
                    if sym and "." not in sym and mc >= K.CAZA_MIN_MCAP and px_ >= 5 and qt.get("quoteType", "EQUITY") == "EQUITY":
                        found.append(sym)
            except Exception:
                continue
        return list(dict.fromkeys(found))
    return (_cached("disc", "all", fetch) or [])[:limit]


def clear_cache():
    for f in os.listdir(CACHE_DIR):
        os.remove(os.path.join(CACHE_DIR, f))
