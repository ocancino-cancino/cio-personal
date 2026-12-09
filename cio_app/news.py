"""
Noticias importantes: titulares de mercado y macro, priorizados por relevancia para un inversionista.

Fuentes (gratuitas, sin clave):
- Comunicados de la Reserva Federal (RSS oficial federalreserve.gov).
- Noticias de Yahoo Finance para los activos macro de config.NEWS_MACRO_TICKERS y para tus posiciones.
Prioridad: palabras clave (Fed, inflación, empleo, aranceles, recesión, cobre, Chile...) + bonus si menciona
una de tus posiciones (etiqueta «Tu cartera») + frescura. Los titulares repetidos se fusionan.
"""
from __future__ import annotations
import re, urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
import numpy as np
import pandas as pd
from . import config as K, cache

FED_RSS = "https://www.federalreserve.gov/feeds/press_all.xml"
# (patrón, peso, tema)
KEYWORDS = [
    (r"\bfomc\b|federal reserve|\bthe fed\b|\bfed\b|powell|rate (cut|hike|decision)|interest rate|tasa de inter[eé]s|reserva federal", 3, "Fed / tasas"),
    (r"inflation|\bcpi\b|\bpce\b|inflaci[oó]n|\bipc\b", 3, "Inflación"),
    (r"payrolls?|jobs report|unemployment|jobless|empleo|desempleo|n[oó]minas", 3, "Empleo"),
    (r"recession|recesi[oó]n|\bgdp\b|\bpib\b|downturn|slowdown", 2, "Crecimiento"),
    (r"tariffs?|aranceles?|trade war|sanctions?|guerra comercial", 2, "Comercio"),
    (r"treasury|yields?|bonds?|bonos?|rendimientos?", 2, "Bonos"),
    (r"\becb\b|\bboj\b|bank of england|pboc|central banks?|bancos? centra(l|les)|\btpm\b", 2, "Bancos centrales"),
    (r"copper|cobre|lithium|litio|\bchile\b|codelco|\bsqm\b|\bipsa\b|peso chileno", 2, "Chile / cobre"),
    (r"\boil\b|crude|opec|petr[oó]leo|\bgold\b|\boro\b", 1, "Materias primas"),
    (r"earnings|guidance|resultados|utilidades|beats?|miss(es)?\b", 1, "Resultados"),
    (r"downgrade|upgrade|lawsuit|investigation|sec probe|demanda|investigaci[oó]n|bankruptcy|quiebra", 2, "Riesgo corporativo"),
    (r"china|stimulus|est[ií]mulo", 1, "China"),
]
COLS = ["Fecha", "Importancia", "Titular", "Tema", "Relacionado", "Fuente", "url", "_score", "_dt", "_mine"]


def score_title(title: str) -> tuple[int, list[str]]:
    t = (title or "").lower()
    pts, topics = 0, []
    for pat, w, topic in KEYWORDS:
        if re.search(pat, t):
            pts += w
            if topic not in topics:
                topics.append(topic)
    return pts, topics


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9áéíóúñ ]", "", (t or "").lower()).strip()[:90]


def _to_dt(x) -> pd.Timestamp | None:
    if x is None or x == "":
        return None
    try:
        if isinstance(x, (int, float)):
            return pd.Timestamp(x, unit="s", tz="UTC")
        ts = pd.Timestamp(x)
        return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
    except Exception:
        try:
            return pd.Timestamp(parsedate_to_datetime(str(x))).tz_convert("UTC")
        except Exception:
            return None


# ---------------------------------------------------------------------------
# Fuentes
# ---------------------------------------------------------------------------
def parse_fed_rss(xml_text: str) -> list[dict]:
    root = ET.fromstring(xml_text)
    out = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        if title:
            out.append({"title": title, "url": (it.findtext("link") or "").strip() or None, "source": "Reserva Federal",
                        "date": (it.findtext("pubDate") or "").strip(), "rel": "Fed", "official": True})
    return out


def _fetch_fed() -> list[dict]:
    req = urllib.request.Request(FED_RSS, headers={"User-Agent": "Mozilla/5.0 (CIO Personal)"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return parse_fed_rss(r.read().decode("utf-8", "replace"))


def parse_yahoo_news(items: list, rel: str) -> list[dict]:
    """Normaliza la lista de yfinance Ticker.news (formato antiguo y nuevo)."""
    out = []
    for n in items or []:
        c = n.get("content", n) if isinstance(n, dict) else {}
        title = c.get("title")
        if not title:
            continue
        url = (c.get("canonicalUrl") or {}).get("url") or (c.get("clickThroughUrl") or {}).get("url") or c.get("link")
        prov = (c.get("provider") or {}).get("displayName") or c.get("publisher") or "Yahoo Finance"
        out.append({"title": title, "url": url, "source": prov, "date": c.get("pubDate") or c.get("providerPublishTime"), "rel": rel})
    return out


def _fetch_yahoo(t: str) -> list[dict]:
    import yfinance as yf
    return parse_yahoo_news(yf.Ticker(t).news or [], t)


def _demo_items(mine: list[str]) -> list[dict]:
    now = pd.Timestamp.now(tz="UTC")
    base = [
        ("Fed mantiene tasas y Powell señala que los próximos recortes dependerán de la inflación", "Reserva Federal", "Fed", 3),
        ("IPC de EE.UU. sube 0,3% en el mes; la inflación subyacente se mantiene en 3,0% anual", "Simulado", "^GSPC", 6),
        ("Rendimiento del Treasury a 10 años cae tras datos de empleo más débiles de lo esperado", "Simulado", "^TNX", 10),
        ("Cobre sube por expectativas de estímulo en China y bajos inventarios en la LME", "Simulado", "HG=F", 14),
        ("Banco Central de Chile evalúa nuevo recorte de la TPM ante menor inflación", "Simulado", "CLP=X", 20),
        ("Petróleo retrocede tras aumento de inventarios de crudo en EE.UU.", "Simulado", "CL=F", 26),
        ("Nuevos aranceles reavivan temores de guerra comercial y presionan al dólar", "Simulado", "DX-Y.NYB", 30),
        ("Oro marca nuevo máximo por compras de bancos centrales", "Simulado", "GC=F", 40),
    ]
    heads = ["supera estimaciones de resultados y eleva guidance", "recibe downgrade de un banco de inversión", "anuncia recompra de acciones",
             "enfrenta investigación regulatoria"]
    out = [{"title": f"(demo) {t}", "url": None, "source": s, "date": (now - pd.Timedelta(hours=h)).isoformat(), "rel": r, "official": s == "Reserva Federal"}
           for t, s, r, h in base]
    for i, tk in enumerate(mine[:6]):
        out.append({"title": f"(demo) {tk} {heads[(i + len(tk)) % len(heads)]}", "url": None, "source": "Simulado",
                    "date": (now - pd.Timedelta(hours=4 + 9 * i)).isoformat(), "rel": tk})
    return out


# ---------------------------------------------------------------------------
# Ranking
# ---------------------------------------------------------------------------
def rank(items: list[dict], mine: list[str] | None = None, max_age_days: int = 7, now: pd.Timestamp | None = None) -> pd.DataFrame:
    mine_set = {m.upper() for m in (mine or [])}
    now = now or pd.Timestamp.now(tz="UTC")
    rows, seen = {}, {}
    for it in items:
        title = (it.get("title") or "").strip()
        if not title:
            continue
        dt = _to_dt(it.get("date"))
        if dt is not None and dt < now - pd.Timedelta(days=max_age_days):
            continue
        pts, topics = score_title(title)
        rel = str(it.get("rel") or "")
        is_mine = rel.upper() in mine_set or any(re.search(rf"\b{re.escape(m)}\b", title.upper()) for m in mine_set if len(m) >= 2)
        if is_mine:
            pts += 3; topics = ["Tu cartera"] + topics
        if it.get("official"):
            pts += 2
        if dt is not None:
            age_h = max((now - dt).total_seconds() / 3600, 0)
            pts += 2 if age_h < 24 else 1 if age_h < 72 else 0
        key = _norm(title)
        if key in seen:                       # titular repetido: sumar el ticker relacionado
            r = rows[seen[key]]
            if rel and rel not in r["Relacionado"].split(", "):
                r["Relacionado"] = ", ".join(x for x in [r["Relacionado"], rel] if x)
            r["_mine"] = r["_mine"] or is_mine
            if is_mine and "Tu cartera" not in r["Tema"]:
                r["Tema"] = "Tu cartera, " + r["Tema"] if r["Tema"] else "Tu cartera"
                r["_score"] += 3
            continue
        seen[key] = len(rows)
        rows[len(rows)] = {"Fecha": dt.tz_convert(K.TIMEZONE).strftime("%d-%m %H:%M") if dt is not None else "",
                           "Titular": title, "Tema": ", ".join(topics) or "General", "Relacionado": rel, "Fuente": it.get("source") or "",
                           "url": it.get("url"), "_score": pts, "_dt": dt, "_mine": is_mine}
    df = pd.DataFrame(list(rows.values()), columns=[c for c in COLS if c != "Importancia"])
    if not len(df):
        return pd.DataFrame(columns=COLS)
    df["Importancia"] = np.select([df["_score"] >= 7, df["_score"] >= 4], ["Alta", "Media"], "Baja")
    df["_dt_sort"] = df["_dt"].apply(lambda x: x.value if x is not None and not pd.isna(x) else 0)
    df = df.sort_values(["_score", "_dt_sort"], ascending=False).drop(columns="_dt_sort").reset_index(drop=True)
    return df[COLS]


def news(mode: str = "live", holdings: pd.DataFrame | None = None, max_items: int = 60) -> dict:
    """{"table": DataFrame priorizado, "errors": [...], "source": str}."""
    mine = [] if holdings is None or not len(holdings) else list(dict.fromkeys(holdings["ticker"].astype(str).str.upper()))
    errors: list[str] = []
    if mode == "demo":
        items, src = _demo_items(mine), "Simulado (demo)"
    else:
        items, src = [], "Reserva Federal (RSS) + Yahoo Finance"
        try:
            items += cache.cached("news", "fed", _fetch_fed) or []
        except Exception as e:
            errors.append(f"Comunicados de la Fed no disponibles ({e.__class__.__name__}).")
        fails = 0
        for t in list(K.NEWS_MACRO_TICKERS) + mine[:K.NEWS_MAX_HOLDINGS]:
            try:
                items += cache.cached("news", t, lambda t=t: _fetch_yahoo(t)) or []
            except Exception:
                fails += 1
        if fails:
            errors.append(f"Sin noticias de Yahoo para {fails} activo(s).")
    return {"table": rank(items, mine).head(max_items), "errors": errors, "source": src}
