"""
Calendario económico (estilo Investing): eventos de la semana con hora local, país, importancia,
previsión y dato anterior.

Fuentes:
- Eventos internacionales: feed público semanal de Forex Factory (nfs.faireconomy.media). Trae título, país
  (moneda), fecha y hora, importancia, previsión y dato anterior. No trae el dato efectivo ("actual"): para los
  indicadores clave de EE.UU. lo completamos desde FRED cuando ya se publicó.
- Bancos centrales: reuniones del FOMC (Fed) y del Banco Central de Chile desde config.py (fechas oficiales).
Todo se muestra en la zona horaria de config.TIMEZONE.
"""
from __future__ import annotations
import json, re, urllib.request
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
from . import config as K, cache

FF_URLS = {"esta semana": "https://nfs.faireconomy.media/ff_calendar_thisweek.json",
           "próxima semana": "https://nfs.faireconomy.media/ff_calendar_nextweek.json"}
IMPACT = {"High": 3, "Medium": 2, "Low": 1, "Holiday": 0}
COUNTRY = {"USD": "EE.UU.", "EUR": "Zona euro", "GBP": "Reino Unido", "JPY": "Japón", "CNY": "China", "CAD": "Canadá",
           "AUD": "Australia", "NZD": "Nueva Zelanda", "CHF": "Suiza", "CLP": "Chile", "ALL": "Global"}
FLAG = {"USD": "🇺🇸", "EUR": "🇪🇺", "GBP": "🇬🇧", "JPY": "🇯🇵", "CNY": "🇨🇳", "CAD": "🇨🇦", "AUD": "🇦🇺", "NZD": "🇳🇿", "CHF": "🇨🇭", "CLP": "🇨🇱", "ALL": "🌐"}
# Traducción de los eventos más seguidos (el resto queda en inglés)
TITLES_ES = {
    "Non-Farm Employment Change": "Nóminas no agrícolas", "Unemployment Rate": "Tasa de desempleo", "Average Hourly Earnings m/m": "Salario por hora m/m",
    "CPI m/m": "IPC m/m", "CPI y/y": "IPC a/a", "Core CPI m/m": "IPC subyacente m/m", "Core CPI y/y": "IPC subyacente a/a",
    "PPI m/m": "IPP m/m", "Core PPI m/m": "IPP subyacente m/m", "Core PCE Price Index m/m": "Deflactor PCE subyacente m/m",
    "Federal Funds Rate": "Decisión de tasa de la Fed", "FOMC Statement": "Comunicado del FOMC", "FOMC Press Conference": "Conferencia de prensa del FOMC",
    "FOMC Meeting Minutes": "Minutas del FOMC", "FOMC Economic Projections": "Proyecciones económicas del FOMC (dot plot)",
    "Advance GDP q/q": "PIB (avance) t/t", "Prelim GDP q/q": "PIB (preliminar) t/t", "Final GDP q/q": "PIB (final) t/t",
    "Retail Sales m/m": "Ventas minoristas m/m", "Core Retail Sales m/m": "Ventas minoristas subyacentes m/m",
    "ISM Manufacturing PMI": "PMI manufacturero ISM", "ISM Services PMI": "PMI de servicios ISM", "Unemployment Claims": "Solicitudes de subsidio por desempleo",
    "JOLTS Job Openings": "Vacantes JOLTS", "ADP Non-Farm Employment Change": "Empleo privado ADP", "Prelim UoM Consumer Sentiment": "Confianza del consumidor U. Michigan (prel.)",
    "Crude Oil Inventories": "Inventarios de crudo (EIA)", "Main Refinancing Rate": "Decisión de tasa del BCE", "Official Bank Rate": "Decisión de tasa del Banco de Inglaterra",
    "BOJ Policy Rate": "Decisión de tasa del Banco de Japón", "Overnight Rate": "Decisión de tasa del Banco de Canadá", "Cash Rate": "Decisión de tasa del RBA",
    "Manufacturing PMI": "PMI manufacturero", "Services PMI": "PMI de servicios", "Trade Balance": "Balanza comercial", "Industrial Production m/m": "Producción industrial m/m",
    "Building Permits": "Permisos de construcción", "Housing Starts": "Inicio de viviendas", "Existing Home Sales": "Venta de viviendas usadas",
    "New Home Sales": "Venta de viviendas nuevas", "Durable Goods Orders m/m": "Pedidos de bienes duraderos m/m", "CB Consumer Confidence": "Confianza del consumidor (Conference Board)",
}
# Dato efectivo desde FRED para indicadores clave de EE.UU. (serie, transformación)
FRED_ACTUALS = {"Unemployment Rate": ("UNRATE", "level"), "CPI m/m": ("CPIAUCSL", "mom"), "Core CPI m/m": ("CPILFESL", "mom"),
                "CPI y/y": ("CPIAUCSL", "yoy"), "Core CPI y/y": ("CPILFESL", "yoy"), "Federal Funds Rate": ("DFEDTARU", "level"),
                "Retail Sales m/m": ("RSAFS", "mom"), "Non-Farm Employment Change": ("PAYEMS", "diff_k")}
COLS = ["Fecha", "Hora", "País", "Moneda", "Importancia", "Evento", "Actual", "Previsión", "Anterior", "_dt", "_impact", "_title"]


def _tz():
    return ZoneInfo(K.TIMEZONE)


def _fetch_ff(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "cio-personal"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def parse_ff(records: list[dict]) -> pd.DataFrame:
    tz = _tz(); rows = []
    for r in records or []:
        try:
            dt = datetime.fromisoformat(str(r.get("date"))).astimezone(tz)
        except (TypeError, ValueError):
            continue
        title = str(r.get("title") or "").strip()
        ccy = str(r.get("country") or "").upper()
        imp = IMPACT.get(str(r.get("impact") or ""), 1)
        all_day = dt.hour == 0 and dt.minute == 0 and imp == 0
        rows.append({"Fecha": dt.date().isoformat(), "Hora": "Todo el día" if all_day else dt.strftime("%H:%M"),
                     "País": f"{FLAG.get(ccy, '')} {COUNTRY.get(ccy, ccy)}".strip(), "Moneda": ccy,
                     "Importancia": "Feriado" if imp == 0 else "★" * imp, "Evento": TITLES_ES.get(title, title),
                     "Actual": "", "Previsión": r.get("forecast") or "", "Anterior": r.get("previous") or "",
                     "_dt": dt, "_impact": imp, "_title": title})
    return pd.DataFrame(rows, columns=COLS)


def central_bank_events(start: date, end: date) -> pd.DataFrame:
    """Reuniones de la Fed y del Banco Central de Chile en el rango (desde config.py)."""
    tz = _tz(); rows = []
    for d in K.FOMC_DECISIONS:
        day = date.fromisoformat(d)
        if start <= day <= end:
            dt = datetime(day.year, day.month, day.day, 14, 0, tzinfo=ZoneInfo("America/New_York")).astimezone(tz)
            rows.append({"Fecha": day.isoformat(), "Hora": dt.strftime("%H:%M"), "País": f"{FLAG['USD']} {COUNTRY['USD']}", "Moneda": "USD",
                         "Importancia": "★★★", "Evento": "Decisión de tasa de la Fed (FOMC)" + (" + proyecciones (dot plot)" if d in K.FOMC_SEP else ""),
                         "Actual": "", "Previsión": "", "Anterior": "", "_dt": dt, "_impact": 3, "_title": "Federal Funds Rate"})
    for d in K.RPM_DECISIONS:
        day = date.fromisoformat(d)
        if start <= day <= end:
            dt = datetime(day.year, day.month, day.day, 18, 0, tzinfo=ZoneInfo("America/Santiago")).astimezone(tz)
            rows.append({"Fecha": day.isoformat(), "Hora": dt.strftime("%H:%M") + " aprox.", "País": f"{FLAG['CLP']} {COUNTRY['CLP']}", "Moneda": "CLP",
                         "Importancia": "★★★", "Evento": "Decisión de TPM (Banco Central de Chile)", "Actual": "", "Previsión": "",
                         "Anterior": f"{K.CHILE_TPM:.2f}%", "_dt": dt, "_impact": 3, "_title": "TPM Chile"})
    return pd.DataFrame(rows, columns=COLS)


def _fmt_actual(kind: str, s: pd.Series) -> str | None:
    s = s.dropna()
    if len(s) < 14:
        return None
    if kind == "level":
        return f"{s.iloc[-1]:.2f}%"
    if kind == "mom":
        return f"{(s.iloc[-1] / s.iloc[-2] - 1) * 100:.1f}%"
    if kind == "yoy":
        return f"{(s.iloc[-1] / s.iloc[-13] - 1) * 100:.1f}%"
    if kind == "diff_k":
        return f"{(s.iloc[-1] - s.iloc[-2]):,.0f}K"
    return None


def fill_actuals(df: pd.DataFrame, mode: str) -> pd.DataFrame:
    """Completa 'Actual' de los eventos de EE.UU. ya publicados con el último dato de FRED (fuente oficial)."""
    if not len(df) or mode == "demo":
        return df
    from .macro import fred
    now = datetime.now(_tz())
    out = df.copy()
    for i, r in out.iterrows():
        spec = FRED_ACTUALS.get(r["_title"])
        if not spec or r["Moneda"] != "USD" or r["_dt"] > now:
            continue
        s = fred(spec[0], "live")
        if s is None or not len(s):
            continue
        # Que FRED ya tenga el dato nuevo: series mensuales con período del mes anterior al evento
        # (≤ 45 días antes); series diarias (tasa Fed) con fecha posterior al evento.
        last, ev_day = pd.Timestamp(s.index[-1]), pd.Timestamp(r["_dt"].date())
        daily = len(s) > 2 and (s.index[-1] - s.index[-2]).days < 7
        if (daily and last <= ev_day) or (not daily and last < ev_day - pd.Timedelta(days=45)):
            continue
        v = _fmt_actual(spec[1], s)
        if v:
            out.at[i, "Actual"] = v
    return out


def _demo(start: date) -> pd.DataFrame:
    tz = _tz(); rng = np.random.default_rng(start.toordinal())
    base = [("USD", "Non-Farm Employment Change", "High", "165K", "142K"), ("USD", "Unemployment Rate", "High", "4.3%", "4.3%"),
            ("USD", "CPI m/m", "High", "0.3%", "0.2%"), ("USD", "Core CPI m/m", "High", "0.3%", "0.3%"), ("USD", "Unemployment Claims", "Medium", "225K", "231K"),
            ("USD", "ISM Services PMI", "Medium", "52.1", "51.6"), ("EUR", "Main Refinancing Rate", "High", "2.15%", "2.15%"),
            ("CNY", "Trade Balance", "Medium", "92.4B", "95.7B"), ("GBP", "CPI y/y", "High", "3.1%", "3.3%"), ("JPY", "BOJ Policy Rate", "High", "0.75%", "0.50%"),
            ("USD", "Crude Oil Inventories", "Low", "-1.2M", "2.4M"), ("USD", "Retail Sales m/m", "High", "0.4%", "0.1%")]
    recs = []
    for k, (ccy, title, imp, fc, prev) in enumerate(base):
        d = start + timedelta(days=1 + int(k % 5))      # lunes a viernes
        dt = datetime(d.year, d.month, d.day, int(rng.integers(8, 16)), 30, tzinfo=ZoneInfo("America/New_York"))
        recs.append({"title": title, "country": ccy, "date": dt.isoformat(), "impact": imp, "forecast": fc, "previous": prev})
    df = parse_ff(recs)
    now = datetime.now(tz)
    def fake(p, title):     # dato simulado: la previsión con una sorpresa al azar (las tasas de política, sin sorpresa)
        if _num(p) is None or "Rate" in title and "Unemployment" not in title:
            return p
        m = re.match(r"^(-?)[\d.]+(.*)$", p.replace(",", ""))
        dec = len(p.split(".")[1].rstrip("%KMB")) if "." in p else 0
        step = 10 ** -dec if dec else 1
        x = float(p.replace(",", "").rstrip("%KMB")) + step * int(rng.integers(-2, 3))
        return f"{x:.{dec}f}{m.group(2) if m else ''}"
    df["Actual"] = [("(demo) " + fake(p, t)) if dt < now else "" for p, t, dt in zip(df["Previsión"], df["_title"], df["_dt"])]
    return df


def week_start(d: date | None = None) -> date:
    d = d or date.today()
    return d - timedelta(days=(d.weekday() + 1) % 7)     # semana de domingo a sábado, como el feed


def calendar(mode: str = "live", weeks: tuple[str, ...] = ("esta semana", "próxima semana")) -> dict:
    """Devuelve {"table": DataFrame ordenado por fecha, "errors": [...], "source": str}."""
    start = week_start()
    end = start + timedelta(days=7 * len(weeks) - 1)
    errors = []
    if mode == "demo":
        ev = _demo(start); src = "Simulado (demo)"
    else:
        frames = []
        for w in weeks:
            try:
                recs = cache.cached("cal", w.replace(" ", "_"), lambda u=FF_URLS[w]: _fetch_ff(u))
                frames.append(parse_ff(recs))
            except Exception as e:
                errors.append(f"Calendario {w} no disponible ({e.__class__.__name__}).")
        ev = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=COLS)
        src = "Forex Factory (feed semanal) + FRED"
    cb = central_bank_events(start, end)
    if len(ev):     # el feed ya trae la decisión de la Fed: evitar duplicarla
        cb = cb[~((cb["_title"] == "Federal Funds Rate") & cb["Fecha"].isin(ev.loc[ev["_title"] == "Federal Funds Rate", "Fecha"]))]
    df = pd.concat([x for x in (ev, cb) if len(x)], ignore_index=True) if (len(ev) or len(cb)) else pd.DataFrame(columns=COLS)
    if len(df):
        df = fill_actuals(df, mode)
        df = df.sort_values(["_dt", "_impact"], ascending=[True, False]).reset_index(drop=True)
    return {"table": df, "errors": errors, "source": src, "start": start.isoformat(), "end": end.isoformat()}


def upcoming(df: pd.DataFrame, min_impact: int = 3, n: int = 5) -> pd.DataFrame:
    if df is None or not len(df):
        return pd.DataFrame(columns=COLS)
    now = datetime.now(_tz())
    return df[(df["_dt"] >= now) & (df["_impact"] >= min_impact)].head(n)


def _num(x) -> float | None:
    """'0.3%' → 0.3 · '165K' → 165000 · '-1.2M' → -1.2e6 · texto vacío → None."""
    if x is None:
        return None
    t = str(x).replace("(demo)", "").replace(",", "").replace("%", "").strip()
    if not t:
        return None
    mult = {"K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}.get(t[-1].upper(), 1)
    if mult != 1:
        t = t[:-1]
    try:
        return float(t) * mult
    except ValueError:
        return None


def surprise(actual, forecast) -> str:
    """Compara el dato con la previsión (neutral: no dice si es bueno o malo)."""
    a, f = _num(actual), _num(forecast)
    if a is None or f is None:
        return ""
    if abs(a - f) < 1e-9:
        return "= en línea"
    return "▲ sobre previsión" if a > f else "▼ bajo previsión"
