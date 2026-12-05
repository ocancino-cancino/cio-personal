"""Contexto compartido por las páginas de la interfaz."""
from __future__ import annotations
from dataclasses import dataclass
import pandas as pd


@dataclass
class Ctx:
    R: object                 # engine.Result
    mode: str                 # "live" | "demo"
    holdings: pd.DataFrame
    profile: str
    price_alerts: pd.DataFrame
    base: str = "USD"         # moneda para mostrar
    usdclp: float | None = None

    def rate(self) -> float:
        return (self.usdclp or 0) if self.base == "CLP" else 1.0

    def money(self, usd: float | None, decimals: int = 0) -> str:
        """Formatea un monto en USD en la moneda elegida para mostrar."""
        if usd is None:
            return "N/D"
        if self.base == "CLP" and self.usdclp:
            return f"CLP {usd * self.usdclp:,.{decimals}f}"
        return f"USD {usd:,.{decimals}f}"
