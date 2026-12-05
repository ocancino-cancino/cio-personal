import pandas as pd
from cio_app.analytics import valuation, analyze_stock


TECH = {"price": 100.0}
BASE = {"sharesOutstanding": 1e9, "freeCashflow": 5e9, "beta": 1.0, "earningsGrowth": 0.08, "revenueGrowth": 0.08,
        "forwardEps": 5.0, "sector": "Technology"}


def test_net_debt_lowers_equity_value():
    no_debt = valuation({**BASE, "totalDebt": 0, "totalCash": 0}, TECH)
    debt = valuation({**BASE, "totalDebt": 20e9, "totalCash": 0}, TECH)
    cash = valuation({**BASE, "totalDebt": 0, "totalCash": 20e9}, TECH)
    assert debt["scenarios"]["base"] < no_debt["scenarios"]["base"] < cash["scenarios"]["base"]
    assert debt["net_debt_ps"] == 20 and cash["net_debt_ps"] == -20
    assert abs((no_debt["scenarios"]["base"] - debt["scenarios"]["base"]) - 20) < 1e-6   # exactamente la deuda neta por acción


def test_financials_are_not_adjusted():
    v = valuation({**BASE, "sector": "Financial Services", "totalDebt": 500e9, "totalCash": 0}, TECH)
    assert v["net_debt_ps"] == 0 and not v["nd_adjusted"]


def test_negative_equity_falls_back_to_multiples():
    v = valuation({**BASE, "totalDebt": 1e12, "totalCash": 0}, TECH)
    assert v["scenarios"]["base"] is None
    assert v["method"].startswith("Múltiplos")


def test_reverse_dcf_consistent_with_net_debt():
    a = valuation({**BASE, "totalDebt": 0, "totalCash": 0}, TECH)
    b = valuation({**BASE, "totalDebt": 30e9, "totalCash": 0}, TECH)
    assert b["implied_growth"] > a["implied_growth"]          # con deuda, el precio exige más crecimiento


def test_analyze_stock_runs_on_series():
    s = pd.Series(range(100, 400), index=pd.bdate_range("2025-01-01", periods=300), dtype=float)
    a = analyze_stock("TEST", s, {**BASE, "currentPrice": 399.0, "marketCap": 4e11}, held=False)
    assert 0 <= a["score"]["total"] <= 100 and a["signal"]["action"]
