"""
Persistencia local en SQLite (data/cio.db): posiciones, transacciones, registro de decisiones, historial de
alertas, alertas de precio, tesis y preferencias.

- SQLite tolera que la app y run.py (programado) escriban a la vez, cosa que los CSV no.
- Migración automática: si existen los CSV de versiones anteriores (holdings.csv, decisiones.csv, ...),
  se importan la primera vez y se renombran a *.csv.migrado (quedan como respaldo).
- La carpeta se puede cambiar con la variable de entorno CIO_DATA_DIR.
"""
from __future__ import annotations
import os, sqlite3
from contextlib import closing
from datetime import datetime
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get("CIO_DATA_DIR") or os.path.join(ROOT, "data")
REPORTS = os.environ.get("CIO_REPORTS_DIR") or os.path.join(ROOT, "reports")
os.makedirs(DATA, exist_ok=True); os.makedirs(REPORTS, exist_ok=True)
DB = os.path.join(DATA, "cio.db")

HOLD_COLS = ["ticker", "shares", "avg_cost", "broker", "estrategia", "fecha_entrada"]
LOG_COLS = ["fecha", "tipo", "detalle", "sustento"]
# tabla → (CSV de versiones anteriores, columnas)
TABLES = {
    "holdings": ("holdings.csv", HOLD_COLS),
    "decisiones": ("decisiones.csv", LOG_COLS),
    "historial_alertas": ("historial_alertas.csv", ["fecha", "Ticker", "Precio", "Score", "Categoría", "Acción"]),
    "settings": ("settings.csv", ["key", "value"]),
    "alertas_precio": ("alertas_precio.csv", ["id", "ticker", "tipo", "nivel", "nota", "activa", "creada", "disparada", "precio_disparo"]),
    "tesis": ("tesis.csv", ["ticker", "fecha", "precio_ref", "conviccion", "tesis", "catalizadores", "invalidacion", "precio_invalidacion", "objetivo"]),
    "transacciones": (None, ["id", "fecha", "tipo", "ticker", "cantidad", "precio", "moneda", "comision", "broker", "estrategia", "nota"]),
}
_migrated = False


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(DB, timeout=30)
    con.execute("PRAGMA journal_mode=WAL")
    return con


def _exists(con, name: str) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def migrate() -> list[str]:
    """Importa los CSV antiguos que aún no tengan tabla. Devuelve las tablas migradas."""
    global _migrated
    done = []
    with closing(connect()) as con:
        for name, (csv, cols) in TABLES.items():
            p = os.path.join(DATA, csv) if csv else None
            if p and os.path.exists(p) and not _exists(con, name):
                df = pd.read_csv(p, dtype=str if name in ("alertas_precio", "settings") else None)
                for c in cols:
                    if c not in df:
                        df[c] = None
                with con:
                    df[cols].to_sql(name, con, index=False)
                os.replace(p, p + ".migrado")
                done.append(name)
    _migrated = True
    return done


def read_table(name: str) -> pd.DataFrame:
    if not _migrated:
        migrate()
    cols = TABLES[name][1]
    with closing(connect()) as con:
        if not _exists(con, name):
            return pd.DataFrame(columns=cols)
        df = pd.read_sql(f'SELECT * FROM "{name}"', con)
    for c in cols:
        if c not in df:
            df[c] = None
    return df[cols]


def write_table(name: str, df: pd.DataFrame) -> None:
    if not _migrated:
        migrate()
    cols = TABLES[name][1]
    df = df.copy()
    for c in cols:
        if c not in df:
            df[c] = None
    with closing(connect()) as con, con:
        df[cols].to_sql(name, con, index=False, if_exists="replace")


def append_row(name: str, row: dict) -> None:
    df = read_table(name)
    write_table(name, pd.concat([df, pd.DataFrame([row])], ignore_index=True) if len(df) else pd.DataFrame([row]))


# ---------------------------------------------------------------- Posiciones
def load_holdings() -> pd.DataFrame:
    df = read_table("holdings")
    if not len(df):
        return pd.DataFrame(columns=HOLD_COLS)
    df["ticker"] = df["ticker"].fillna("").astype(str).str.upper().str.strip()
    df["shares"] = pd.to_numeric(df["shares"], errors="coerce").fillna(0)
    df["avg_cost"] = pd.to_numeric(df["avg_cost"], errors="coerce").fillna(0)
    df["broker"] = df["broker"].fillna("").astype(str)
    df["estrategia"] = df["estrategia"].fillna("core").replace("", "core").astype(str)
    df["fecha_entrada"] = df["fecha_entrada"].fillna("").astype(str)
    return df[(df["shares"] > 0) & (df["ticker"] != "")][HOLD_COLS].reset_index(drop=True)


def save_holdings(df: pd.DataFrame):
    df = df.dropna(subset=["ticker"])
    df = df[df["ticker"].astype(str).str.strip() != ""].copy()
    df["ticker"] = df["ticker"].astype(str).str.upper().str.strip()
    write_table("holdings", df)


# ---------------------------------------------------------------- Registro de decisiones
def load_log() -> pd.DataFrame:
    return read_table("decisiones").iloc[::-1].reset_index(drop=True)


def append_log(tipo: str, detalle: str, sustento: str = ""):
    append_row("decisiones", {"fecha": datetime.now().strftime("%Y-%m-%d %H:%M"), "tipo": tipo, "detalle": detalle, "sustento": sustento})


# ---------------------------------------------------------------- Historial de alertas
def record_alerts(alerts: pd.DataFrame, mode: str):
    if mode != "live" or alerts is None or not len(alerts):
        return
    a = alerts[["Ticker", "Precio", "Score", "Categoría", "Acción"]].copy()
    a.insert(0, "fecha", datetime.now().strftime("%Y-%m-%d"))
    old = read_table("historial_alertas")
    out = pd.concat([old, a]) if len(old) else a
    write_table("historial_alertas", out.drop_duplicates(subset=["fecha", "Ticker"], keep="last"))


def load_alert_history() -> pd.DataFrame:
    df = read_table("historial_alertas")
    return df if len(df) else pd.DataFrame()


# ---------------------------------------------------------------- Preferencias
def get_setting(key, default):
    df = read_table("settings")
    s = dict(zip(df["key"], df["value"])) if len(df) else {}
    if key not in s or s[key] is None:
        return default
    try:
        return type(default)(s[key])
    except (TypeError, ValueError):
        return default


def set_settings(**kw):
    df = read_table("settings")
    cur = dict(zip(df["key"], df["value"])) if len(df) else {}
    cur.update({k: str(v) for k, v in kw.items()})
    write_table("settings", pd.DataFrame([{"key": k, "value": v} for k, v in cur.items()]))
