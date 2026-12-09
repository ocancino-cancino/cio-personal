"""
Núcleo de la aplicación sin Streamlit: funciones que devuelven datos listos para cualquier interfaz
(Streamlit, la API REST de api.py, una app móvil o un script). Todo lo que devuelven es serializable a JSON.
"""
from __future__ import annotations
import math
from datetime import date
import numpy as np
import pandas as pd
from . import config as K, engine, store, ledger, params, fx
from .data import Market


def _clean(x):
    if isinstance(x, dict):
        return {str(k): _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    if isinstance(x, pd.DataFrame):
        return records(x)
    if isinstance(x, pd.Series):
        return {str(k.date() if hasattr(k, "date") else k): _clean(v) for k, v in x.items()}
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.floating, float)):
        return None if (math.isnan(x) or math.isinf(x)) else float(x)
    if isinstance(x, (np.bool_,)):
        return bool(x)
    if isinstance(x, (pd.Timestamp, date)):
        return x.isoformat()
    return x


def records(df: pd.DataFrame | None) -> list[dict]:
    if df is None or not len(df):
        return []
    return [_clean(r) for r in df.drop(columns=[c for c in df.columns if str(c).startswith("_")]).to_dict("records")]


# ---------------------------------------------------------------- Portafolio
def portfolio(profile: str | None = None, mode: str = "live", new_cash: float = 0.0, capital: float | None = None,
              caza_capital: float | None = None) -> dict:
    profile = profile or store.get_setting("perfil", "moderado")
    capital = capital if capital is not None else store.get_setting("capital", 100000.0)
    r = engine.run(profile, store.load_holdings(), new_cash, mode, capital, caza_capital)
    m = dict(r.metrics)
    return _clean({"asof": r.asof, "mode": r.mode, "profile": r.profile, "rebalance_needed": r.rebalance_needed,
                   "triggers": r.triggers, "memo": r.memo, "metrics": m, "regime": r.regime, "class_target": r.class_target,
                   "target": r.target, "current": r.current, "trades": r.trades, "alerts": r.alerts,
                   "caza_trades": r.caza_trades, "caza_metrics": r.caza_metrics, "errors": r.errors[:50]})


def positions() -> list[dict]:
    return records(store.load_holdings())


def save_positions(rows: list[dict]) -> None:
    store.save_holdings(pd.DataFrame(rows))
    store.append_log("Posiciones", f"Actualizadas vía API ({len(rows)} filas)")


# ---------------------------------------------------------------- Transacciones y rentabilidad
def transactions() -> list[dict]:
    return records(ledger.load_tx())


def add_transaction(**kw) -> None:
    ledger.add_tx(**kw)


def history_for(tx: pd.DataFrame, mode: str, extra: list[str] = ()) -> dict[str, pd.Series]:
    first = pd.Timestamp(tx["fecha"].min()) if len(tx) else pd.Timestamp(date.today())
    years = max(2, int((pd.Timestamp(date.today()) - first).days / 365.25) + 2)
    tick = sorted({t for t in tx["ticker"] if t}) + [ledger.BENCH] + fx.FX_TICKERS + list(extra)
    return Market(mode).history_long(tick, years=years)


def performance(mode: str = "live", base: str = "USD", as_json: bool = True):
    tx = ledger.load_tx()
    if not len(tx):
        return {"ok": False, "msg": "Aún no hay transacciones registradas."}
    res = ledger.performance(tx, history_for(tx, mode), base=base)
    if as_json and res.get("ok"):
        res = dict(res); res["series"] = res["series"].reset_index(names="fecha")
        return _clean(res)
    return res


def realized_gains(mode: str = "live") -> list[dict]:
    tx = ledger.load_tx()
    if not len(tx):
        return []
    fxh = {t: s for t, s in history_for(tx.iloc[0:0], mode).items() if t in fx.FX_TICKERS}
    return records(ledger.positions(tx, fxh)[1])


def signal_track_record(mode: str = "live") -> dict:
    h = store.load_alert_history()
    if not len(h):
        return {"detail": [], "summary": []}
    tick = sorted(set(h["Ticker"].astype(str)))
    hist = Market(mode).history_long(tick + [ledger.BENCH], years=3)
    det, summ = ledger.signals_hit_rate(h, hist)
    return {"detail": records(det), "summary": records(summ)}


def market_params(mode: str = "live") -> dict:
    return _clean(params.fetch(mode))


def economic_calendar(mode: str = "live") -> dict:
    from . import econ_calendar as EC
    r = EC.calendar(mode)
    df = r["table"]
    if len(df):
        df = df.assign(Sorpresa=[EC.surprise(a, p) for a, p in zip(df["Actual"], df["Previsión"])])
    return _clean({"start": r["start"], "end": r["end"], "source": r["source"], "errors": r["errors"], "events": records(df)})


def fed_barometer(mode: str = "live") -> dict:
    from . import fedwatch as FW
    b = FW.barometer(mode)
    probs = b["probs"].rename_axis("Reunión").reset_index() if len(b["probs"]) else pd.DataFrame()
    return _clean({"current": b["current"], "next": b["next"], "summary": FW.summary(b), "meetings": records(b["table"]),
                   "probabilities": records(probs), "source": b["source"], "errors": b["errors"]})


def important_news(mode: str = "live") -> dict:
    from . import news as NW
    r = NW.news(mode, store.load_holdings())
    df = r["table"]
    out = records(df)
    for row, mine in zip(out, df["_mine"] if len(df) else []):
        row["tu_cartera"] = bool(mine)
    return _clean({"source": r["source"], "errors": r["errors"], "items": out})
