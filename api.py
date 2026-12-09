"""
API REST opcional sobre el núcleo de CIO Personal (para una futura app web o móvil).

    pip install -r requirements-api.txt
    uvicorn api:app --reload        # documentación interactiva en http://localhost:8000/docs

Solo escucha en tu computador. No la expongas a internet sin agregar autenticación.
"""
from __future__ import annotations
from fastapi import FastAPI
from pydantic import BaseModel
from cio_app import service

app = FastAPI(title="CIO Personal API", version="1.0")


class Tx(BaseModel):
    fecha: str
    tipo: str
    ticker: str = ""
    cantidad: float = 0.0
    precio: float = 0.0
    moneda: str | None = None
    comision: float = 0.0
    broker: str = ""
    estrategia: str = "core"
    nota: str = ""


@app.get("/portafolio")
def portafolio(perfil: str | None = None, modo: str = "live", aporte: float = 0.0, capital: float | None = None):
    return service.portfolio(perfil, modo, aporte, capital)


@app.get("/posiciones")
def posiciones():
    return service.positions()


@app.put("/posiciones")
def guardar_posiciones(filas: list[dict]):
    service.save_positions(filas)
    return {"ok": True}


@app.get("/transacciones")
def transacciones():
    return service.transactions()


@app.post("/transacciones")
def nueva_transaccion(tx: Tx):
    service.add_transaction(**tx.model_dump())
    return {"ok": True}


@app.get("/rentabilidad")
def rentabilidad(modo: str = "live", moneda: str = "USD"):
    return service.performance(modo, moneda)


@app.get("/ganancias-realizadas")
def ganancias(modo: str = "live"):
    return service.realized_gains(modo)


@app.get("/senales/historial")
def senales(modo: str = "live"):
    return service.signal_track_record(modo)


@app.get("/parametros")
def parametros(modo: str = "live"):
    return service.market_params(modo)


@app.get("/calendario")
def calendario(modo: str = "live"):
    return service.economic_calendar(modo)


@app.get("/fed")
def fed(modo: str = "live"):
    return service.fed_barometer(modo)


@app.get("/noticias")
def noticias(modo: str = "live"):
    return service.important_news(modo)
