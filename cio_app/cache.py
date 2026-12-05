"""
Caché en disco en JSON (antes pickle: cargar un pickle ajeno puede ejecutar código).
- Precios: se renuevan cada config.PRICE_TTL_MIN minutos.
- Fundamentales, catálogos, noticias y macro: una vez al día.
La carpeta se puede cambiar con la variable de entorno CIO_CACHE_DIR.
"""
from __future__ import annotations
import io, json, os, time
from datetime import date, datetime
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.environ.get("CIO_CACHE_DIR") or os.path.join(ROOT, ".cache")
os.makedirs(CACHE_DIR, exist_ok=True)
PRICE_KINDS = ("px", "pxl", "macro")


def bucket(kind: str) -> str:
    from . import config as K
    if kind in PRICE_KINDS:
        now = datetime.now()
        b = (now.hour * 60 + now.minute) // max(1, K.PRICE_TTL_MIN)
        return f"{date.today().isoformat()}_{b}"
    return date.today().isoformat()


def path(kind: str, key: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch in "-._" else "_" for ch in str(key))
    return os.path.join(CACHE_DIR, f"{kind}_{safe}_{bucket(kind)}.json")


def _default(o):
    if isinstance(o, pd.Series):
        return {"__t": "series", "name": o.name if isinstance(o.name, (str, int, float)) else None,
                "index": [pd.Timestamp(i).isoformat() if isinstance(o.index, pd.DatetimeIndex) else i for i in o.index],
                "dt": isinstance(o.index, pd.DatetimeIndex), "values": [None if pd.isna(v) else float(v) for v in o.values]}
    if isinstance(o, pd.DataFrame):
        return {"__t": "frame", "json": o.to_json(orient="split", date_format="iso")}
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return None if np.isnan(o) else float(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, (pd.Timestamp, datetime, date)):
        return o.isoformat()
    if isinstance(o, np.ndarray):
        return o.tolist()
    return str(o)


def _hook(d):
    t = d.get("__t")
    if t == "series":
        idx = pd.to_datetime(d["index"]) if d.get("dt") else d["index"]
        return pd.Series(d["values"], index=idx, name=d.get("name"), dtype=float)
    if t == "frame":
        df = pd.read_json(io.StringIO(d["json"]), orient="split")
        try:
            df.index = pd.to_datetime(df.index)
        except (ValueError, TypeError):
            pass
        return df
    return d


def dump(p: str, obj) -> None:
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, default=_default, ensure_ascii=False)
    os.replace(tmp, p)


def load(p: str):
    with open(p, encoding="utf-8") as f:
        return json.load(f, object_hook=_hook)


def get(kind: str, key: str):
    """Valor en caché o None si no existe (o el archivo está corrupto)."""
    p = path(kind, key)
    if not os.path.exists(p):
        return None
    try:
        return load(p)
    except (ValueError, OSError):
        return None


def put(kind: str, key: str, val) -> None:
    if val is not None:
        dump(path(kind, key), val)


def cached(kind: str, key: str, fn):
    v = get(kind, key)
    if v is not None:
        return v
    v = fn()
    put(kind, key, v)
    return v


def last_download_time() -> str | None:
    fs = [os.path.join(CACHE_DIR, f) for f in os.listdir(CACHE_DIR) if f.startswith("px_")]
    return datetime.fromtimestamp(max(os.path.getmtime(f) for f in fs)).strftime("%d-%m-%Y %H:%M") if fs else None


def purge_old(days: int = 3) -> None:
    lim = time.time() - days * 86400
    for f in os.listdir(CACHE_DIR):
        fp = os.path.join(CACHE_DIR, f)
        try:
            if os.path.getmtime(fp) < lim or f.endswith(".pkl"):
                os.remove(fp)
        except OSError:
            pass


def clear() -> None:
    for f in os.listdir(CACHE_DIR):
        try:
            os.remove(os.path.join(CACHE_DIR, f))
        except OSError:
            pass
