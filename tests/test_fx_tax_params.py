import pandas as pd
import pytest
from cio_app import fx, tax, params, config as K


def test_currency_by_suffix_and_info():
    assert fx.currency_of("FALABELLA.SN") == "CLP"
    assert fx.currency_of("MSFT") == "USD"
    assert fx.currency_of("X", {"currency": "eur"}) == "EUR"


def test_to_usd_and_back():
    rates = {"USD": 1.0, "CLP": 950.0}
    assert fx.to_usd(9500, "CLP", rates) == pytest.approx(10)
    assert fx.from_usd(10, "CLP", rates) == pytest.approx(9500)
    assert fx.to_usd(5, "USD", rates) == 5
    assert fx.to_usd(5, "EUR", rates) is None            # sin tipo de cambio: no se inventa


def test_series_to_usd_uses_daily_rate():
    idx = pd.bdate_range("2026-01-01", periods=5)
    s = pd.Series([1000.0] * 5, index=idx)
    rate = pd.Series([1000, 1000, 500, 500, 500.0], index=idx)
    out = fx.series_to_usd(s, "CLP", {"CLP=X": rate})
    assert list(out) == [1, 1, 2, 2, 2]


def test_tax_rates_and_sale_estimate():
    assert tax.rate_for("SQM-B.SN")[0] == K.TAX_RATE_CL_107
    assert tax.rate_for("VOO")[0] == K.TAX_MARGINAL_RATE
    e = tax.estimate_sale("VOO", 10, 500, 300)
    assert e["gain"] == 2000 and e["tax"] == pytest.approx(2000 * K.TAX_MARGINAL_RATE)
    assert tax.estimate_sale("VOO", 10, 200, 300)["tax"] == 0       # pérdida: sin impuesto
    assert tax.estimate_sale("VOO", 10, 200, 0)["gain"] is None     # sin costo conocido


def test_annotate_trades_only_sales():
    trades = pd.DataFrame([{"Acción": "REDUCE", "Ticker": "VOO", "Monto USD": -5000.0}, {"Acción": "ENTRA", "Ticker": "SGOV", "Monto USD": 3000.0}])
    h = pd.DataFrame([{"ticker": "VOO", "shares": 100, "avg_cost": 250.0}])
    out = tax.annotate_trades(trades, h, {"VOO": 500.0, "SGOV": 100.0})
    assert out.loc[0, "Ganancia realizada est. USD"] == pytest.approx(10 * 250)
    assert pd.isna(out.loc[1, "Impuesto est. USD"])


def test_params_demo_uses_config():
    p = params.fetch("demo")
    assert p["RISK_FREE"]["valor"] == params._DEFAULTS["RISK_FREE"] and p["RISK_FREE"]["fuente"] == "config.py"


def test_fed_hawkish_rules():
    idx = pd.bdate_range("2025-01-01", "2026-01-01")
    flat = pd.Series(4.0, index=idx)
    assert params.fed_is_hawkish(flat, 3.9) is False
    assert params.fed_is_hawkish(flat, 4.5) is True               # el 2 años descuenta alzas
    rising = pd.Series([3.5] * (len(idx) - 50) + [4.0] * 50, index=idx)
    assert params.fed_is_hawkish(rising, 3.0) is True
    assert params.fed_is_hawkish(None, 3.0) is None


def test_params_live_falls_back_when_sources_fail(monkeypatch):
    monkeypatch.setattr(params, "_fred_last", lambda s: (None, None, None))
    monkeypatch.setattr(params, "_tpm", lambda: None)
    p = params.fetch("live")
    assert all(v["fuente"] == "config.py" and v["aviso"] for v in p.values())
