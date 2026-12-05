"""Configuración de pruebas: carpetas temporales para datos y caché, y bloqueo de red (todo corre sin internet)."""
import os, socket, sys, tempfile

_TMP = tempfile.mkdtemp(prefix="cio_tests_")
os.environ["CIO_DATA_DIR"] = os.path.join(_TMP, "data")
os.environ["CIO_CACHE_DIR"] = os.path.join(_TMP, "cache")
os.environ["CIO_REPORTS_DIR"] = os.path.join(_TMP, "reports")
os.environ["CIO_DEFAULT_MODE"] = "demo"
os.environ.pop("ANTHROPIC_API_KEY", None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd  # noqa: E402
import pytest  # noqa: E402

_real_connect = socket.socket.connect


def _guard(self, address, *a, **k):
    host = address[0] if isinstance(address, tuple) else address
    if host not in ("127.0.0.1", "::1", "localhost") and not str(host).startswith("/"):
        raise RuntimeError(f"Las pruebas no deben usar la red (intento de conectar a {host}).")
    return _real_connect(self, address, *a, **k)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.setattr(socket.socket, "connect", _guard)


@pytest.fixture
def fresh_db(monkeypatch, tmp_path):
    """Base de datos vacía y aislada para una prueba."""
    from cio_app import store
    monkeypatch.setattr(store, "DATA", str(tmp_path))
    monkeypatch.setattr(store, "DB", str(tmp_path / "cio.db"))
    monkeypatch.setattr(store, "_migrated", False)
    return tmp_path


@pytest.fixture
def holdings():
    return pd.DataFrame([
        {"ticker": "VOO", "shares": 100, "avg_cost": 300, "broker": "IB", "estrategia": "core", "fecha_entrada": "2025-01-10"},
        {"ticker": "SGOV", "shares": 200, "avg_cost": 100, "broker": "IB", "estrategia": "core", "fecha_entrada": "2025-01-10"},
        {"ticker": "MSFT", "shares": 30, "avg_cost": 200, "broker": "IB", "estrategia": "core", "fecha_entrada": "2025-02-01"},
        {"ticker": "NVDA", "shares": 10, "avg_cost": 100, "broker": "IB", "estrategia": "caza", "fecha_entrada": "2026-09-01"},
    ])
