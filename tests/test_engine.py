import pandas as pd
import pytest
from cio_app import engine, config as K


@pytest.mark.parametrize("profile", list(K.PROFILES))
def test_demo_run_every_profile(profile, holdings):
    for h in (None, holdings):
        r = engine.run(profile, h, 5000, "demo", 100000)
        assert abs(r.target["Peso objetivo %"].sum() - 100) < 1e-6
        assert r.memo and isinstance(r.triggers, list)
        assert r.metrics["after"]["equity"] >= 0


def test_new_portfolio_buys_only():
    r = engine.run("moderado", None, 0, "demo", 100000)
    assert len(r.trades) and (r.trades["Monto USD"] > 0).all()
    assert r.trades["Monto USD"].sum() <= 100000 + 1e-6


def test_chilean_holding_valued_in_usd():
    h = pd.DataFrame([{"ticker": "VOO", "shares": 10, "avg_cost": 300, "broker": "", "estrategia": "core", "fecha_entrada": ""},
                      {"ticker": "FALABELLA.SN", "shares": 1000, "avg_cost": 3, "broker": "", "estrategia": "core", "fecha_entrada": ""}])
    r = engine.run("moderado", h, 0, "demo", 100000)
    clp = r.metrics["usdclp"]
    local = float(r.histories["FALABELLA.SN"].iloc[-1])
    row = r.current.set_index("Ticker").loc["FALABELLA.SN"]
    assert row["Precio"] == pytest.approx(local / clp)
    assert row["Valor"] == pytest.approx(1000 * local / clp)
    assert r.metrics["total_current"] == pytest.approx(r.current["Valor"].sum())


def test_contribution_in_band_never_sells(monkeypatch):
    """Si la cartera ya está en su objetivo, un aporte nuevo solo compra."""
    r0 = engine.run("conservador", None, 0, "demo", 100000)
    h = pd.DataFrame([{"ticker": t, "shares": m / p, "avg_cost": p, "broker": "", "estrategia": "core", "fecha_entrada": ""}
                      for t, m, p in zip(r0.target["Ticker"], r0.target["Monto objetivo"], r0.target["Precio"])])
    r = engine.run("conservador", h, 10000, "demo", 100000)
    assert not r.rebalance_needed
    assert len(r.trades) == 0 or (r.trades["Monto USD"] > 0).all()
    assert r.trades["Monto USD"].sum() == pytest.approx(10000) if len(r.trades) else True


def test_sales_carry_tax_estimate(holdings):
    r = engine.run("conservador", holdings, 0, "demo", 100000)
    sells = r.trades[r.trades["Monto USD"] < 0]
    assert len(sells)
    assert "Impuesto est. USD" in r.trades and sells["Impuesto est. USD"].notna().all()
    assert r.metrics["est_tax"] == pytest.approx(sells["Impuesto est. USD"].sum())


def test_triggers_are_deterministic(holdings):
    a = engine.run("moderado", holdings, 0, "demo", 100000).triggers
    b = engine.run("moderado", holdings, 0, "demo", 100000).triggers
    assert a == b


def test_stages_individually():
    core, caza, alpha = engine.prepare_holdings(pd.DataFrame([
        {"ticker": " voo ", "shares": 1, "avg_cost": 1, "estrategia": "core"},
        {"ticker": "nvda", "shares": 1, "avg_cost": 1, "estrategia": "CAZA"},
        {"ticker": "aapl", "shares": 1, "avg_cost": 1, "estrategia": "alpha"}]))
    assert list(core["ticker"]) == ["VOO"] and list(caza["ticker"]) == ["NVDA"] and alpha == ["AAPL"]
    hist = {"CLP=X": pd.Series([900.0, 1000.0]), "X.SN": pd.Series([5000.0, 10000.0]), "VOO": pd.Series([1.0, 2.0])}
    assert engine.usd_prices(hist) == {"CLP=X": 1000.0, "X.SN": 10.0, "VOO": 2.0}


def test_backtest_demo():
    b = engine.run_backtest("demo", True, 5)
    assert b["ok"] and b["months"] >= 12 and "CAGR" in b["strategy"]
