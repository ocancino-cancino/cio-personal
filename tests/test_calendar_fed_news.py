"""Calendario económico, barómetro de la Fed y noticias: todo con datos de ejemplo, sin red."""
import calendar as _cal
from datetime import date, datetime, timedelta
import pandas as pd
import pytest
from cio_app import econ_calendar as EC, fedwatch as FW, news as NW, config as K

FF_SAMPLE = [
    {"title": "Federal Funds Rate", "country": "USD", "date": "2026-12-09T14:00:00-05:00", "impact": "High", "forecast": "4.25%", "previous": "4.00%"},
    {"title": "CPI m/m", "country": "USD", "date": "2026-12-10T08:30:00-05:00", "impact": "High", "forecast": "0.3%", "previous": "0.2%"},
    {"title": "German ZEW Economic Sentiment", "country": "EUR", "date": "2026-12-08T05:00:00-05:00", "impact": "Medium", "forecast": "", "previous": "12.4"},
    {"title": "Bank Holiday", "country": "JPY", "date": "2026-12-07T00:00:00-05:00", "impact": "Holiday", "forecast": "", "previous": ""},
]


# --------------------------------------------------------------------- calendario
def test_parse_ff_local_time_and_fields():
    df = EC.parse_ff(FF_SAMPLE)
    assert list(df.columns) == EC.COLS
    fed = df[df["_title"] == "Federal Funds Rate"].iloc[0]
    assert fed["Hora"] == "16:00"                 # 14:00 Nueva York = 16:00 Santiago (verano)
    assert fed["Importancia"] == "★★★" and fed["_impact"] == 3
    assert fed["Previsión"] == "4.25%" and fed["Anterior"] == "4.00%" and fed["Actual"] == ""
    assert "Fed" in fed["Evento"]                  # título traducido
    hol = df[df["_title"] == "Bank Holiday"].iloc[0]
    assert hol["Importancia"] == "Feriado" and hol["_impact"] == 0


def test_central_bank_events_cover_fomc_and_rpm():
    ev = EC.central_bank_events(date(2026, 12, 6), date(2026, 12, 19))
    titles = set(ev["_title"])
    assert "Federal Funds Rate" in titles
    rpm = ev[ev["Moneda"] == "CLP"].iloc[0]
    assert rpm["Fecha"] == "2026-12-15" and "aprox" in rpm["Hora"]


def test_calendar_demo_sorted_and_no_duplicate_fed():
    res = EC.calendar("demo")
    df = res["table"]
    assert len(df) > 5 and not res["errors"]
    assert df["_dt"].is_monotonic_increasing
    assert (df["_title"] == "Federal Funds Rate").sum() <= 1 * 2   # a lo más una por semana mostrada


def test_calendar_live_uses_feed_and_dedupes_fed(monkeypatch):
    monkeypatch.setattr(EC, "_fetch_ff", lambda url: FF_SAMPLE if "thisweek" in url else [])
    monkeypatch.setattr(EC, "week_start", lambda d=None: date(2026, 12, 6))
    monkeypatch.setattr(EC, "fill_actuals", lambda df, mode: df)
    res = EC.calendar("live")
    df = res["table"]
    assert (df["_title"] == "Federal Funds Rate").sum() == 1      # la del feed reemplaza a la de config
    assert (df["Moneda"] == "CLP").any()                            # la TPM se agrega igual


def test_fill_actuals_only_when_fred_has_new_data(monkeypatch):
    tz = EC._tz()
    past = datetime.now(tz) - timedelta(days=2)
    ev = pd.DataFrame([{"Fecha": past.date().isoformat(), "Hora": "10:30", "País": "", "Moneda": "USD", "Importancia": "★★★",
                        "Evento": "Tasa de desempleo", "Actual": "", "Previsión": "4.3%", "Anterior": "4.2%", "_dt": past, "_impact": 3,
                        "_title": "Unemployment Rate"}])
    from cio_app import macro
    month0 = pd.Timestamp(past.date()).replace(day=1)
    fresh = pd.Series([4.1 + i * 0.01 for i in range(24)], index=pd.date_range(end=month0 - pd.DateOffset(months=1), periods=24, freq="MS"))
    stale = fresh.iloc[:-3]
    monkeypatch.setattr(macro, "fred", lambda s, m: fresh)
    assert EC.fill_actuals(ev, "live").iloc[0]["Actual"] == f"{fresh.iloc[-1]:.2f}%"
    monkeypatch.setattr(macro, "fred", lambda s, m: stale)
    assert EC.fill_actuals(ev, "live").iloc[0]["Actual"] == ""


def test_surprise_is_neutral():
    assert EC.surprise("0.4%", "0.3%").startswith("▲")
    assert EC.surprise("150K", "165K").startswith("▼")
    assert EC.surprise("4.3%", "4.3%").startswith("=")
    assert EC.surprise("", "4.3%") == ""


# --------------------------------------------------------------------- barómetro Fed
def test_zq_symbol():
    assert FW.zq_symbol(2027, 1) == "ZQF27.CBT"
    assert FW.zq_symbol(2026, 12) == "ZQZ26.CBT"


def test_range_probs():
    assert FW.range_probs(0.0) == {0: 1.0}
    p = FW.range_probs(-0.10)              # -10 pb → 40% recorte de 25, 60% mantener
    assert p[-1] == pytest.approx(0.4) and p[0] == pytest.approx(0.6)
    p = FW.range_probs(-0.30)
    assert p[-2] == pytest.approx(0.2) and p[-1] == pytest.approx(0.8)


def _prices_for(path_rates, mts, effr):
    """Precios ZQ exactos para una trayectoria conocida (cambia el día siguiente a cada reunión)."""
    out, rate = {}, effr
    months = sorted({(d.year, d.month) for d in mts} | {(d.year + (d.month == 12), d.month % 12 + 1) for d in mts})
    for y, m in months:
        n = _cal.monthrange(y, m)[1]
        mt = next((d for d in mts if (d.year, d.month) == (y, m)), None)
        if mt:
            new = path_rates[mts.index(mt)]
            avg = (rate * mt.day + new * (n - mt.day)) / n
            rate = new
        else:
            avg = rate
        out[f"{y}-{m:02d}"] = 100 - avg
    return out


def test_implied_path_recovers_known_path():
    mts = [date(2027, 1, 27), date(2027, 3, 17), date(2027, 4, 28)]
    target = [3.83, 3.58, 3.58]
    prices = _prices_for(target, mts, 3.83)
    got = FW.implied_path(prices, 3.83, mts)
    assert [round(p["end"], 4) for p in got] == target


def test_barometer_demo_probabilities_sum_to_one():
    b = FW.barometer("demo", today=date(2026, 12, 1))
    assert b["next"] and b["next"]["date"] == "2026-12-09"
    nx = b["next"]
    assert nx["cut"] + nx["hold"] + nx["hike"] == pytest.approx(1.0)
    assert (b["probs"].sum(axis=1) - 1).abs().max() < 1e-9
    assert {"Reunión", "Rango más probable", "Prob."} <= set(b["table"].columns)
    assert "Próxima reunión" in FW.summary(b)


def test_barometer_live_without_prices_reports_error(monkeypatch):
    monkeypatch.setattr(FW, "_fetch_zq", lambda months: {})
    monkeypatch.setattr(FW, "_last", lambda s, m: None)
    b = FW.barometer("live", today=date(2026, 12, 1))
    assert b["next"] is None and b["errors"]
    assert (b["current"]["lo"], b["current"]["hi"]) == K.FED_TARGET_FALLBACK


def test_meetings_are_future_and_sorted():
    ms = FW.meetings(date(2027, 5, 1), n=3)
    assert ms == [date(2027, 6, 9), date(2027, 7, 28), date(2027, 9, 15)]


# --------------------------------------------------------------------- noticias
FED_XML = """<?xml version="1.0"?><rss><channel>
<item><title>Federal Reserve issues FOMC statement</title><link>https://www.federalreserve.gov/a.htm</link><pubDate>{d}</pubDate></item>
<item><title>Minutes of the Board's discount rate meetings</title><link>https://www.federalreserve.gov/b.htm</link><pubDate>{d}</pubDate></item>
</channel></rss>"""


def test_parse_fed_rss():
    d = (pd.Timestamp.now(tz="UTC") - pd.Timedelta(hours=3)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    items = NW.parse_fed_rss(FED_XML.format(d=d))
    assert len(items) == 2 and items[0]["source"] == "Reserva Federal" and items[0]["official"]


def test_parse_yahoo_news_both_formats():
    new = [{"content": {"title": "Nvidia beats estimates", "pubDate": "2026-12-08T12:00:00Z", "provider": {"displayName": "Reuters"},
                        "canonicalUrl": {"url": "https://x/1"}}}]
    old = [{"title": "Copper rallies on China stimulus", "publisher": "Bloomberg", "link": "https://x/2", "providerPublishTime": 1765195200}]
    a, b = NW.parse_yahoo_news(new, "NVDA"), NW.parse_yahoo_news(old, "HG=F")
    assert a[0]["source"] == "Reuters" and a[0]["url"] == "https://x/1"
    assert b[0]["source"] == "Bloomberg" and b[0]["rel"] == "HG=F"


def test_rank_prioritizes_macro_and_portfolio_and_dedupes():
    now = pd.Timestamp("2026-12-09T12:00:00Z")
    items = [
        {"title": "Fed signals pause as inflation cools", "date": "2026-12-09T10:00:00Z", "rel": "^GSPC", "source": "Reuters"},
        {"title": "Fed signals pause as inflation cools", "date": "2026-12-09T10:00:00Z", "rel": "^TNX", "source": "Reuters"},
        {"title": "MSFT unveils new laptop colors", "date": "2026-12-09T09:00:00Z", "rel": "MSFT", "source": "X"},
        {"title": "Celebrity buys a yacht", "date": "2026-12-09T11:00:00Z", "rel": "^GSPC", "source": "X"},
        {"title": "Old news about CPI", "date": "2026-11-01T10:00:00Z", "rel": "^GSPC", "source": "X"},
    ]
    df = NW.rank(items, ["MSFT"], now=now)
    assert df.iloc[0]["Titular"].startswith("Fed signals")
    assert df.iloc[0]["Relacionado"] == "^GSPC, ^TNX"           # duplicado fusionado
    assert (df["Titular"] == "Fed signals pause as inflation cools").sum() == 1
    msft = df[df["Titular"].str.startswith("MSFT")].iloc[0]
    assert msft["_mine"] and "Tu cartera" in msft["Tema"]
    assert not df["Titular"].str.contains("Old news").any()     # más de 7 días
    assert df.iloc[-1]["Titular"] == "Celebrity buys a yacht" and df.iloc[-1]["Importancia"] == "Baja"


def test_news_demo_tags_holdings(holdings):
    res = NW.news("demo", holdings)
    df = res["table"]
    assert len(df) >= 8 and df["_mine"].any()
    assert set(df["Importancia"]) <= {"Alta", "Media", "Baja"}


def test_news_live_survives_failures(monkeypatch, holdings):
    def boom(*a, **k):
        raise OSError("sin red")
    monkeypatch.setattr(NW, "_fetch_fed", boom)
    monkeypatch.setattr(NW, "_fetch_yahoo", boom)
    res = NW.news("live", holdings)
    assert len(res["table"]) == 0 and len(res["errors"]) == 2
