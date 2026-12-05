"""
Parámetros de mercado automáticos: tasa libre de riesgo (Treasury 10 años), Fed funds y sesgo de la Fed
desde FRED, y TPM de Chile desde mindicador.cl (datos del Banco Central). Si una fuente falla, se usa el
valor de config.py y se avisa. En modo demo se usan siempre los valores de config.py.

apply(mode) actualiza config.RISK_FREE, config.FED_HAWKISH y config.CHILE_TPM para esta ejecución y
devuelve un resumen con la fuente y la fecha de cada dato.
"""
from __future__ import annotations
import json, urllib.request
from datetime import date
import pandas as pd
from . import config as K
from . import cache

MINDICADOR_TPM = "https://mindicador.cl/api/tpm"
STALE_DAYS = 10        # un dato diario más viejo que esto se marca como desactualizado

_DEFAULTS = {"RISK_FREE": K.RISK_FREE, "FED_HAWKISH": K.FED_HAWKISH, "CHILE_TPM": K.CHILE_TPM}


def _fred_last(series: str):
    from .macro import fred
    s = fred(series, "live")
    if s is None or not len(s):
        return None, None, None
    return float(s.iloc[-1]), pd.Timestamp(s.index[-1]).date(), s


def _tpm():
    def fetch():
        req = urllib.request.Request(MINDICADOR_TPM, headers={"User-Agent": "cio-personal"})
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.loads(r.read().decode("utf-8"))
        serie = d.get("serie") or []
        return {"valor": float(serie[0]["valor"]), "fecha": str(serie[0]["fecha"])[:10]} if serie else None
    try:
        return cache.cached("tpm", "cl", fetch)
    except Exception:
        return None


def fed_is_hawkish(dff: pd.Series | None, dgs2: float | None) -> bool | None:
    """Sesgo alcista si la Fed subió la tasa en los últimos 6 meses o si el bono a 2 años
    supera a la tasa Fed en más de 25 pb (el mercado descuenta alzas)."""
    if dff is None or not len(dff):
        return None
    last = float(dff.iloc[-1])
    past = dff[dff.index <= dff.index[-1] - pd.DateOffset(months=6)]
    raised = bool(len(past) and last > float(past.iloc[-1]) + 0.05)
    priced = dgs2 is not None and dgs2 > last + 0.25
    return raised or priced


def fetch(mode: str = "live") -> dict:
    out = {"RISK_FREE": {"valor": _DEFAULTS["RISK_FREE"], "fuente": "config.py", "fecha": None, "aviso": None},
           "FED_HAWKISH": {"valor": _DEFAULTS["FED_HAWKISH"], "fuente": "config.py", "fecha": None, "aviso": None},
           "CHILE_TPM": {"valor": _DEFAULTS["CHILE_TPM"], "fuente": "config.py", "fecha": None, "aviso": None}}
    if mode == "demo":
        return out
    today = date.today()
    v, d, _ = _fred_last("DGS10")
    if v is not None:
        out["RISK_FREE"] = {"valor": v / 100, "fuente": "FRED DGS10", "fecha": str(d), "aviso": None}
        if (today - d).days > STALE_DAYS:
            out["RISK_FREE"]["aviso"] = f"Dato del {d}: puede estar desactualizado."
    else:
        out["RISK_FREE"]["aviso"] = "FRED no disponible: se usa el valor de config.py."
    _, d_ff, dff = _fred_last("DFF")
    v2, _, _ = _fred_last("DGS2")
    hk = fed_is_hawkish(dff, v2)
    if hk is not None:
        out["FED_HAWKISH"] = {"valor": hk, "fuente": "FRED DFF/DGS2", "fecha": str(d_ff), "aviso": None}
    else:
        out["FED_HAWKISH"]["aviso"] = "FRED no disponible: se usa el valor de config.py."
    t = _tpm()
    if t:
        out["CHILE_TPM"] = {"valor": t["valor"], "fuente": "mindicador.cl (BCCh)", "fecha": t["fecha"], "aviso": None}
    else:
        out["CHILE_TPM"]["aviso"] = "mindicador.cl no disponible: se usa el valor de config.py."
    if getattr(K, "FED_HAWKISH_OVERRIDE", None) is not None:
        out["FED_HAWKISH"] = {"valor": bool(K.FED_HAWKISH_OVERRIDE), "fuente": "config.py (FED_HAWKISH_OVERRIDE)", "fecha": None, "aviso": None}
    return out


def apply(mode: str = "live") -> dict:
    p = fetch(mode)
    for k, d in p.items():
        setattr(K, k, d["valor"])
    return p
