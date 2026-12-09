"""Recorre la interfaz Streamlit completa en modo demo y verifica que ninguna pestaña falle."""
import os
import pytest
from streamlit.testing.v1 import AppTest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.py")


@pytest.fixture(scope="module")
def at():
    a = AppTest.from_file(APP, default_timeout=300)
    a.run()
    return a


def _ok(at):
    assert not at.exception, [e.value for e in at.exception]


def test_loads_in_demo(at):
    _ok(at)
    assert any(m.label == "Valor del portafolio" for m in at.metric)


def test_profiles_and_currency(at):
    for p in ["agresivo", "maximo", "conservador"]:
        at.sidebar.selectbox[0].set_value(p).run(); _ok(at)
    at.sidebar.selectbox[1].set_value("CLP").run(); _ok(at)


def test_buttons(at):
    for label in ["Correr backtest", "Correr screener", "Generar informe PDF"]:
        b = [x for x in at.button if x.label == label]
        assert b, label
        b[0].click().run(); _ok(at)
    assert len(at.session_state["pdf"]) > 10_000


def test_transactions_tab_with_data(holdings):
    from cio_app import ledger, store
    store.save_holdings(holdings)
    ledger.save_tx(ledger.from_holdings(holdings, default_date="2025-01-10"))
    ledger.add_tx("2025-06-02", "VENTA", "MSFT", 10, 400)
    a = AppTest.from_file(APP, default_timeout=300)
    a.run()
    _ok(a)
    labels = [m.label for m in a.metric]
    assert "TWR (gestión)" in labels and "S&P 500 con tus mismos aportes" in labels
    a.sidebar.selectbox[1].set_value("CLP").run(); _ok(a)


def test_calendar_fed_news_tabs(at):
    _ok(at)
    heads = [h.value for h in at.subheader]
    for h in ["Calendario económico", "Barómetro de tasas de la Fed", "Noticias importantes"]:
        assert h in heads, h
    assert any(m.label == "Prob. de mantener" for m in at.metric)
    at.selectbox(key="cal_imp").set_value("★").run(); _ok(at)
    at.toggle(key="nw_mine").set_value(True).run(); _ok(at)
