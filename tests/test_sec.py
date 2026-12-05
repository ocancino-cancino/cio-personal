from cio_app import sec


def f(start, end, val, form, filed): return {"start": start, "end": end, "val": val, "form": form, "filed": filed}
def i(end, val, form, filed): return {"end": end, "val": val, "form": form, "filed": filed}


def _facts():
    rev = [f("2025-01-01", "2025-12-31", 400, "10-K", "2026-02-10"),
           f("2025-01-01", "2025-09-30", 290, "10-Q", "2025-10-30"), f("2026-01-01", "2026-09-30", 330, "10-Q", "2026-10-30"),
           f("2025-07-01", "2025-09-30", 100, "10-Q", "2025-10-30"), f("2026-07-01", "2026-09-30", 120, "10-Q", "2026-10-30"),
           f("2026-04-01", "2026-06-30", 110, "10-Q", "2026-07-30"), f("2026-01-01", "2026-03-31", 100, "10-Q", "2026-04-30"),
           f("2025-10-01", "2025-12-31", 110, "10-K", "2026-02-10")]
    ni = [f(x["start"], x["end"], x["val"] * 0.2, x["form"], x["filed"]) for x in rev]
    ocf = [f("2025-01-01", "2025-12-31", 120, "10-K", "2026-02-10"), f("2025-01-01", "2025-09-30", 90, "10-Q", "2025-10-30"),
           f("2026-01-01", "2026-09-30", 100, "10-Q", "2026-10-30")]
    capex = [f(x["start"], x["end"], x["val"] * 0.25, x["form"], x["filed"]) for x in ocf]
    eps = [f(x["start"], x["end"], x["val"] / 100, x["form"], x["filed"]) for x in rev]
    return {"facts": {"dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [{"end": "2026-10-20", "val": 1000}]}}},
                      "us-gaap": {"Revenues": {"units": {"USD": rev}}, "NetIncomeLoss": {"units": {"USD": ni}},
                                  "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": ocf}},
                                  "PaymentsToAcquirePropertyPlantAndEquipment": {"units": {"USD": capex}},
                                  "EarningsPerShareDiluted": {"units": {"USD/shares": eps}},
                                  "CashAndCashEquivalentsAtCarryingValue": {"units": {"USD": [i("2026-09-30", 50, "10-Q", "2026-10-30")]}},
                                  "LongTermDebtNoncurrent": {"units": {"USD": [i("2026-09-30", 80, "10-Q", "2026-10-30")]}},
                                  "StockholdersEquity": {"units": {"USD": [i("2026-09-30", 200, "10-Q", "2026-10-30")]}}}}}


def test_ttm_from_xbrl(monkeypatch):
    monkeypatch.setattr(sec, "cik_map", lambda: {"TEST": "0000000001"})
    monkeypatch.setattr(sec, "_get", lambda url, kind, key: _facts())
    monkeypatch.setattr(sec, "user_agent", lambda: "Test test@example.com")
    r = sec.fundamentals("TEST")
    assert abs(r["totalRevenue"] - 440) < 1e-9          # 400 + 330 - 290
    assert abs(r["revenueGrowth"] - 0.2) < 1e-9        # 120 vs 100
    assert abs(r["freeCashflow"] - (130 - 32.5)) < 1e-9
    assert abs(r["trailingEps"] - 4.4) < 1e-9
    assert r["totalCash"] == 50 and r["totalDebt"] == 80
    m = sec.merge("TEST", {"currentPrice": 10, "totalRevenue": 300})
    assert m["_fund_source"].startswith("SEC EDGAR")
    assert m["_fund_flags"]                             # discrepancia > 15% con Yahoo
    assert m["marketCap"] == 10000


def test_merge_falls_back_to_yahoo_without_user_agent(monkeypatch):
    monkeypatch.setattr(sec, "user_agent", lambda: "")
    y = {"currentPrice": 10, "totalRevenue": 300}
    m = sec.merge("TEST", y)
    assert m["totalRevenue"] == 300
