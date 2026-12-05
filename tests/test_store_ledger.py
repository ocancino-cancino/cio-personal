import pandas as pd
import pytest
from cio_app import store, ledger


def test_csv_migration(fresh_db):
    pd.DataFrame([{"ticker": "VOO", "shares": 5, "avg_cost": 400, "broker": "IB"}]).to_csv(fresh_db / "holdings.csv", index=False)
    pd.DataFrame([{"key": "perfil", "value": "agresivo"}]).to_csv(fresh_db / "settings.csv", index=False)
    done = store.migrate()
    assert set(done) == {"holdings", "settings"}
    assert (fresh_db / "holdings.csv.migrado").exists() and not (fresh_db / "holdings.csv").exists()
    h = store.load_holdings()
    assert list(h["ticker"]) == ["VOO"] and h.loc[0, "estrategia"] == "core"
    assert store.get_setting("perfil", "moderado") == "agresivo"


def test_settings_log_and_alert_history(fresh_db):
    store.set_settings(capital=12345.0, perfil="maximo")
    assert store.get_setting("capital", 1.0) == 12345.0
    assert store.get_setting("nada", 7) == 7
    store.append_log("A", "uno"); store.append_log("B", "dos")
    assert list(store.load_log()["tipo"]) == ["B", "A"]           # más reciente primero
    al = pd.DataFrame([{"Ticker": "MSFT", "Precio": 1.0, "Score": 80, "Categoría": "x", "Acción": "COMPRAR"}])
    store.record_alerts(al, "demo"); assert not len(store.load_alert_history())
    store.record_alerts(al, "live"); store.record_alerts(al, "live")
    assert len(store.load_alert_history()) == 1


def test_price_alerts_roundtrip(fresh_db):
    from cio_app import watch
    assert watch.add_alert("msft", "sobre", 10)
    assert not watch.add_alert("MSFT", "sobre", 10)              # duplicada
    df = watch.load_alerts()
    assert len(df) == 1 and bool(df.loc[0, "activa"])
    watch.delete_alert(df.loc[0, "id"]); assert not len(watch.load_alerts())


def _flat_hist(days, prices: dict, clp=None):
    idx = pd.bdate_range(days[0], days[1])
    h = {t: pd.Series(p, index=idx, dtype=float) if not callable(p) else pd.Series([p(i) for i in range(len(idx))], index=idx, dtype=float)
         for t, p in prices.items()}
    if clp is not None:
        h["CLP=X"] = pd.Series(clp, index=idx, dtype=float)
    return h


def test_positions_average_cost_and_realized(fresh_db):
    tx = pd.DataFrame([
        {"fecha": "2026-01-05", "tipo": "COMPRA", "ticker": "AAA", "cantidad": 10, "precio": 100},
        {"fecha": "2026-02-05", "tipo": "COMPRA", "ticker": "AAA", "cantidad": 10, "precio": 200},
        {"fecha": "2026-03-05", "tipo": "VENTA", "ticker": "AAA", "cantidad": 5, "precio": 300, "comision": 10},
    ])
    pos, real = ledger.positions(tx)
    assert pos.loc[0, "shares"] == 15 and pos.loc[0, "avg_cost"] == pytest.approx(150)
    assert real.loc[0, "Ganancia USD"] == pytest.approx(5 * 300 - 10 - 5 * 150)


def test_positions_convert_clp(fresh_db):
    tx = pd.DataFrame([{"fecha": "2026-01-05", "tipo": "COMPRA", "ticker": "X.SN", "cantidad": 100, "precio": 1000}])
    fxh = {"CLP=X": pd.Series([1000.0], index=[pd.Timestamp("2026-01-01")])}
    pos, _ = ledger.positions(tx, fxh)
    assert pos.loc[0, "avg_cost"] == pytest.approx(1.0)
    with pytest.raises(ValueError):
        ledger.positions(tx, {})


def test_xirr_known_value():
    r = ledger.xirr([(pd.Timestamp("2025-01-01"), -1000), (pd.Timestamp("2026-01-01"), 1100)])
    assert r == pytest.approx(0.10, abs=2e-3)
    assert ledger.xirr([(pd.Timestamp("2025-01-01"), -1000)]) is None


def test_performance_twr_ignores_contributions():
    # el activo duplica su precio; se aporta más dinero a mitad de camino
    days = ("2025-01-01", "2026-01-01")
    idx = pd.bdate_range(*days); n = len(idx)
    h = _flat_hist(days, {"AAA": lambda i: 100 + 100 * i / (n - 1), "SPY": 50.0})
    mid = str(idx[n // 2].date())
    p_mid = 100 + 100 * (n // 2) / (n - 1)
    tx = pd.DataFrame([{"fecha": str(idx[0].date()), "tipo": "COMPRA", "ticker": "AAA", "cantidad": 10, "precio": 100},
                       {"fecha": mid, "tipo": "COMPRA", "ticker": "AAA", "cantidad": 10, "precio": p_mid}])
    p = ledger.performance(tx, h)
    assert p["ok"]
    assert p["twr"] == pytest.approx(1.0, rel=1e-6)                # +100%: lo que hizo el activo
    assert p["net_contrib"] == pytest.approx(1000 + 10 * p_mid)    # aportes implícitos
    assert p["value"] == pytest.approx(20 * 200)
    assert p["bench_twr"] == pytest.approx(0.0, abs=1e-9)          # SPY plano
    assert p["bench_value"] == pytest.approx(p["net_contrib"])
    assert p["irr"] > 0


def test_performance_in_clp_includes_fx():
    days = ("2025-01-01", "2025-12-31")
    idx = pd.bdate_range(*days); n = len(idx)
    h = _flat_hist(days, {"AAA": 100.0, "SPY": 100.0})
    h["CLP=X"] = pd.Series([800 + 200 * i / (n - 1) for i in range(n)], index=idx)   # el dólar sube 25%
    tx = pd.DataFrame([{"fecha": str(idx[0].date()), "tipo": "COMPRA", "ticker": "AAA", "cantidad": 10, "precio": 100}])
    usd = ledger.performance(tx, h, base="USD"); clp = ledger.performance(tx, h, base="CLP")
    assert usd["twr"] == pytest.approx(0.0, abs=1e-9)
    assert clp["twr"] == pytest.approx(0.25, rel=1e-6)


def test_signal_hit_rate():
    idx = pd.bdate_range("2025-01-01", periods=200)
    hist = {"UP": pd.Series(range(100, 300), index=idx, dtype=float), "DOWN": pd.Series(range(300, 100, -1), index=idx, dtype=float),
            "SPY": pd.Series(100.0, index=idx)}
    h = pd.DataFrame([{"fecha": "2025-01-01", "Ticker": "UP", "Acción": "COMPRAR"}, {"fecha": "2025-01-01", "Ticker": "DOWN", "Acción": "VENDER / REDUCIR"},
                      {"fecha": "2025-01-01", "Ticker": "DOWN", "Acción": "COMPRAR"}])
    det, summ = ledger.signals_hit_rate(h, hist)
    s = summ.set_index("Señal")
    assert s.loc["VENTA", "Acierto 21d"] == 1.0 and s.loc["COMPRA", "Acierto 21d"] == 0.5
    assert s.loc["COMPRA", "Medidas 126d"] == 2
