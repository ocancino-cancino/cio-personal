"""
Proveedores de precios alternativos a Yahoo Finance.

Twelve Data (https://twelvedata.com): define TWELVEDATA_API_KEY y en config.py PRICE_PROVIDER = "twelvedata".
El plan gratuito permite pocas consultas por minuto: lo que no se alcance a descargar, o los tickers que
Twelve Data no cubre (índices ^, futuros =F, tipos de cambio =X, Bolsa de Santiago .SN), se piden a Yahoo.
"""
from __future__ import annotations
import json, logging, os, time, urllib.parse, urllib.request
import pandas as pd

log = logging.getLogger(__name__)
TD_URL = "https://api.twelvedata.com/time_series"
TD_MAX_PER_RUN = 50        # tope de consultas por ejecución para no agotar la cuota
_PERIOD_DAYS = {"1y": 260, "2y": 520, "5y": 1300, "10y": 2600, "12y": 3100, "14y": 3600}


def td_supported(t: str) -> bool:
    return not (t.startswith("^") or "=" in t or t.endswith((".SN", ".NYB")))


def _td_symbol(t: str) -> str:
    return t.replace("-", ".")          # BRK-B (Yahoo) → BRK.B (Twelve Data)


def _get_json(url: str) -> dict:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "cio-personal"}), timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def parse_td(payload: dict) -> pd.Series | None:
    vals = payload.get("values") if isinstance(payload, dict) else None
    if not vals:
        return None
    s = pd.Series({pd.Timestamp(v["datetime"]): float(v["close"]) for v in vals if v.get("close") not in (None, "")}).sort_index()
    return s if len(s) > 50 else None


def twelvedata_history(tickers: list[str], period: str = "2y") -> dict[str, pd.Series]:
    key = os.environ.get("TWELVEDATA_API_KEY")
    if not key:
        return {}
    n = _PERIOD_DAYS.get(period, 520)
    out = {}
    for t in [x for x in tickers if td_supported(x)][:TD_MAX_PER_RUN]:
        q = urllib.parse.urlencode({"symbol": _td_symbol(t), "interval": "1day", "outputsize": min(n, 5000), "apikey": key})
        try:
            d = _get_json(f"{TD_URL}?{q}")
        except Exception as e:  # red o cuota: el resto se pide a Yahoo
            log.warning("Twelve Data falló para %s: %s", t, e)
            break
        if d.get("status") == "error":
            log.info("Twelve Data sin %s: %s", t, d.get("message"))
            if d.get("code") == 429:
                break
            continue
        s = parse_td(d)
        if s is not None:
            out[t] = s
        time.sleep(0.1)
    return out
