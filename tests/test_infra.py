import json
import pandas as pd
import pytest
from cio_app import cache, providers, service, store


def test_cache_roundtrip_types():
    s = pd.Series([1.0, 2.5], index=pd.to_datetime(["2026-01-01", "2026-01-02"]))
    cache.put("t", "serie", s)
    pd.testing.assert_series_equal(cache.get("t", "serie"), s, check_names=False, check_freq=False)
    df = pd.DataFrame({"cash": [1.0, 2.0]}, index=pd.to_datetime(["2026-01-01", "2026-01-02"]))
    cache.put("t", "df", df)
    assert cache.get("t", "df")["cash"].tolist() == [1.0, 2.0]
    cache.put("t", "d", {"a": [1, 2], "b": None})
    assert cache.get("t", "d") == {"a": [1, 2], "b": None}
    assert cache.cached("t", "nuevo", lambda: {"x": 1}) == {"x": 1}


def test_cache_ignores_corrupt_file():
    p = cache.path("t", "malo")
    open(p, "w").write("{no es json")
    assert cache.get("t", "malo") is None


def test_twelvedata_parsing_and_fallback(monkeypatch):
    vals = [{"datetime": str(d.date()), "close": str(100 + i)} for i, d in enumerate(pd.bdate_range("2026-01-01", periods=60))]
    monkeypatch.setenv("TWELVEDATA_API_KEY", "x")
    calls = []

    def fake(url):
        calls.append(url)
        return {"values": vals[::-1]} if "MSFT" in url else {"status": "error", "code": 404, "message": "no"}
    monkeypatch.setattr(providers, "_get_json", fake)
    out = providers.twelvedata_history(["MSFT", "ZZZ", "^GSPC", "X.SN"])
    assert list(out) == ["MSFT"] and out["MSFT"].is_monotonic_increasing and len(out["MSFT"]) == 60
    assert len(calls) == 2                                           # índices y .SN no se piden a Twelve Data
    assert providers._td_symbol("BRK-B") == "BRK.B"


def test_service_is_json_serializable(fresh_db, holdings):
    store.save_holdings(holdings)
    out = service.portfolio("moderado", "demo")
    json.dumps(out)
    assert out["trades"] and out["metrics"]["total_after"] > 0
    assert service.positions()[0]["ticker"] == "VOO"


def test_api_routes(fresh_db):
    fastapi = pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    import api
    c = TestClient(api.app)
    assert c.post("/transacciones", json={"fecha": "2026-01-05", "tipo": "COMPRA", "ticker": "VOO", "cantidad": 1, "precio": 500}).json() == {"ok": True}
    assert c.get("/transacciones").json()[0]["ticker"] == "VOO"
    assert c.get("/parametros", params={"modo": "demo"}).status_code == 200


def test_service_calendar_fed_news_json(fresh_db, holdings):
    store.save_holdings(holdings)
    cal, fed, nw = service.economic_calendar("demo"), service.fed_barometer("demo"), service.important_news("demo")
    json.dumps([cal, fed, nw], ensure_ascii=False)
    assert cal["events"] and "Sorpresa" in cal["events"][0]
    assert fed["probabilities"][0]["Reunión"] and fed["summary"]
    assert any(i["tu_cartera"] for i in nw["items"])


def test_api_calendar_fed_news(fresh_db):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    import api
    c = TestClient(api.app)
    for route in ["/calendario", "/fed", "/noticias"]:
        assert c.get(route, params={"modo": "demo"}).status_code == 200, route
