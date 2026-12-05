"""
Monedas: cada ticker se valoriza en su moneda de cotización y se convierte a USD (moneda base del motor).
Hoy cubre CLP (Bolsa de Santiago, sufijo .SN). Para agregar otra bolsa, suma su sufijo y su par en Yahoo.
"""
from __future__ import annotations
import pandas as pd

# sufijo del ticker → moneda de cotización
SUFFIX_CCY = {".SN": "CLP"}
# moneda → ticker de Yahoo que entrega "unidades de esa moneda por 1 USD"
FX_TICKER = {"CLP": "CLP=X"}
FX_TICKERS = list(FX_TICKER.values())


def currency_of(ticker: str, info: dict | None = None) -> str:
    """Moneda de cotización: la que informe la fuente de datos o, si no, la del sufijo del ticker."""
    if info and info.get("currency"):
        return str(info["currency"]).upper()
    t = str(ticker).upper()
    for suf, ccy in SUFFIX_CCY.items():
        if t.endswith(suf):
            return ccy
    return "USD"


def spot_rates(hist: dict[str, pd.Series]) -> dict[str, float]:
    """Último tipo de cambio disponible (unidades de moneda por 1 USD)."""
    out = {"USD": 1.0}
    for ccy, t in FX_TICKER.items():
        s = hist.get(t)
        if s is not None and len(s):
            out[ccy] = float(s.iloc[-1])
    return out


def to_usd(value: float | None, ccy: str, rates: dict[str, float]) -> float | None:
    if value is None:
        return None
    if ccy == "USD":
        return value
    r = rates.get(ccy)
    return value / r if r else None


def from_usd(value_usd: float | None, ccy: str, rates: dict[str, float]) -> float | None:
    if value_usd is None:
        return None
    if ccy == "USD":
        return value_usd
    r = rates.get(ccy)
    return value_usd * r if r else None


def series_to_usd(s: pd.Series, ccy: str, fx_hist: dict[str, pd.Series]) -> pd.Series | None:
    """Convierte una serie de precios a USD con el tipo de cambio de cada día (rellenado hacia adelante)."""
    if ccy == "USD":
        return s
    f = fx_hist.get(FX_TICKER.get(ccy, ""))
    if f is None or not len(f):
        return None
    f = f.reindex(s.index.union(f.index)).sort_index().ffill().reindex(s.index)
    return s / f
