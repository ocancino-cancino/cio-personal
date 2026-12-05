"""
Impacto tributario ESTIMADO de las ventas propuestas (persona natural residente en Chile).

Supuestos (editables en config.py → TAX_*), que debes validar con tu asesor tributario:
- Acciones chilenas con presencia bursátil (.SN): impuesto único de TAX_RATE_CL_107 sobre la ganancia (art. 107 LIR).
  Ojo: el régimen del art. 107 está en discusión en la reforma tributaria 2026.
- Acciones y ETFs extranjeros: la ganancia se suma a la base del Impuesto Global Complementario;
  se aproxima con tu tasa marginal TAX_MARGINAL_RATE.
- Ganancia = (precio actual − costo medio) × unidades vendidas, en USD. La ley la mide en pesos (incluye el
  efecto del tipo de cambio), así que esto es una aproximación. Las pérdidas no generan devolución aquí.
"""
from __future__ import annotations
import pandas as pd
from . import config as K


def rate_for(ticker: str) -> tuple[float, str]:
    if str(ticker).upper().endswith(".SN"):
        return K.TAX_RATE_CL_107, f"impuesto único art. 107 ({K.TAX_RATE_CL_107*100:.0f}%)"
    return K.TAX_MARGINAL_RATE, f"Global Complementario a tasa marginal {K.TAX_MARGINAL_RATE*100:.0f}%"


def estimate_sale(ticker: str, units: float, price_usd: float, avg_cost_usd: float) -> dict:
    gain = (price_usd - avg_cost_usd) * units if avg_cost_usd and avg_cost_usd > 0 else None
    rate, regime = rate_for(ticker)
    taxv = max(gain, 0) * rate if gain is not None else None
    return {"gain": gain, "tax": taxv, "rate": rate, "regime": regime}


def annotate_trades(trades: pd.DataFrame, holdings: pd.DataFrame, px: dict) -> pd.DataFrame:
    """Agrega 'Ganancia realizada est. USD' e 'Impuesto est. USD' a las ventas (SALE / REDUCE)."""
    if trades is None or not len(trades):
        return trades
    cost = {}
    if holdings is not None and len(holdings):
        for r in holdings.itertuples():
            cost[r.ticker] = float(r.avg_cost or 0)
    gains, taxes = [], []
    for r in trades.to_dict("records"):
        g = t = None
        if r["Monto USD"] < 0 and px.get(r["Ticker"]):
            units = -r["Monto USD"] / px[r["Ticker"]]
            e = estimate_sale(r["Ticker"], units, px[r["Ticker"]], cost.get(r["Ticker"], 0))
            g, t = e["gain"], e["tax"]
        gains.append(g); taxes.append(t)
    out = trades.copy()
    out["Ganancia realizada est. USD"] = gains
    out["Impuesto est. USD"] = taxes
    return out
