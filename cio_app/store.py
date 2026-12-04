"""Persistencia local: posiciones, registro de decisiones e historial de alertas (CSV en la carpeta data/)."""
from __future__ import annotations
import os
from datetime import datetime
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
REPORTS = os.path.join(ROOT, "reports")
os.makedirs(DATA, exist_ok=True); os.makedirs(REPORTS, exist_ok=True)
HOLD = os.path.join(DATA, "holdings.csv")
LOG = os.path.join(DATA, "decisiones.csv")
ALERTS = os.path.join(DATA, "historial_alertas.csv")
SETTINGS = os.path.join(DATA, "settings.csv")


def load_holdings() -> pd.DataFrame:
    if os.path.exists(HOLD):
        df = pd.read_csv(HOLD)
        for c in ["ticker", "shares", "avg_cost", "broker", "estrategia", "fecha_entrada"]:
            if c not in df:
                df[c] = "" if c in ("ticker", "broker", "fecha_entrada") else ("core" if c == "estrategia" else 0.0)
        df["shares"] = pd.to_numeric(df["shares"], errors="coerce").fillna(0)
        df["avg_cost"] = pd.to_numeric(df["avg_cost"], errors="coerce").fillna(0)
        df["broker"] = df["broker"].fillna("").astype(str)
        df["estrategia"] = df["estrategia"].fillna("core").replace("", "core").astype(str)
        df["fecha_entrada"] = df["fecha_entrada"].fillna("").astype(str)
        return df[df["shares"] > 0][["ticker", "shares", "avg_cost", "broker", "estrategia", "fecha_entrada"]]
    return pd.DataFrame(columns=["ticker", "shares", "avg_cost", "broker", "estrategia", "fecha_entrada"])


def save_holdings(df: pd.DataFrame):
    df = df.dropna(subset=["ticker"])
    df = df[df["ticker"].astype(str).str.strip() != ""]
    df.to_csv(HOLD, index=False)


def load_log() -> pd.DataFrame:
    return pd.read_csv(LOG) if os.path.exists(LOG) else pd.DataFrame(columns=["fecha", "tipo", "detalle", "sustento"])


def append_log(tipo: str, detalle: str, sustento: str = ""):
    df = load_log()
    df = pd.concat([pd.DataFrame([{"fecha": datetime.now().strftime("%Y-%m-%d %H:%M"), "tipo": tipo, "detalle": detalle, "sustento": sustento}]), df])
    df.to_csv(LOG, index=False)


def record_alerts(alerts: pd.DataFrame, mode: str):
    if mode != "live" or alerts is None or not len(alerts):
        return
    a = alerts[["Ticker", "Precio", "Score", "Categoría", "Acción"]].copy()
    a.insert(0, "fecha", datetime.now().strftime("%Y-%m-%d"))
    old = pd.read_csv(ALERTS) if os.path.exists(ALERTS) else pd.DataFrame()
    out = pd.concat([old, a]).drop_duplicates(subset=["fecha", "Ticker"], keep="last")
    out.to_csv(ALERTS, index=False)


def load_alert_history() -> pd.DataFrame:
    return pd.read_csv(ALERTS) if os.path.exists(ALERTS) else pd.DataFrame()


def get_setting(key, default):
    if os.path.exists(SETTINGS):
        s = pd.read_csv(SETTINGS).set_index("key")["value"].to_dict()
        return type(default)(s.get(key, default)) if key in s else default
    return default


def set_settings(**kw):
    cur = pd.read_csv(SETTINGS).set_index("key")["value"].to_dict() if os.path.exists(SETTINGS) else {}
    cur.update(kw)
    pd.DataFrame([{"key": k, "value": v} for k, v in cur.items()]).to_csv(SETTINGS, index=False)
