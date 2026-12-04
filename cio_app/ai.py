"""Integración opcional con Claude (API de Anthropic). Se activa si existe ANTHROPIC_API_KEY."""
from __future__ import annotations
import json, os
from . import config as K

SYSTEM = ("Eres el CIO personal y analista senior de inversiones de un inversionista chileno con moneda base USD. "
          "Respondes en español, de forma crítica, objetiva y concisa, como ante un comité de inversiones. "
          "No inventes cifras: usa solo los datos entregados y di explícitamente cuando falte información. "
          "Diferencia hechos, estimaciones y supuestos. No prometas rentabilidades. Cuestiona las hipótesis cuando corresponda.")


def available() -> bool:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return False
    try:
        import anthropic  # noqa: F401
        return True
    except ImportError:
        return False


def _ask(prompt: str, max_tokens=1500) -> str:
    import anthropic
    client = anthropic.Anthropic()
    msg = client.messages.create(model=K.CLAUDE_MODEL, max_tokens=max_tokens, system=SYSTEM, messages=[{"role": "user", "content": prompt}])
    return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")


def committee_memo(result) -> str:
    trades = result.trades.to_dict("records") if len(result.trades) else []
    payload = {"perfil": result.profile, "regimen": result.regime, "inclinaciones": {k: v[1] for k, v in result.tilts.items()},
               "gatillos": result.triggers, "ordenes": trades, "metricas": result.metrics}
    return _ask("Redacta un memo breve al comité (máx. 350 palabras) que explique y cuestione estos cambios propuestos al portafolio: "
                "por qué se hacen, qué riesgos agregan o quitan, qué podría salir mal y qué evidencia invalidaría la decisión.\n\nDATOS:\n"
                + json.dumps(payload, default=str, ensure_ascii=False))


def stock_brief(a: dict, question: str = "") -> str:
    payload = {"ticker": a["ticker"], "nombre": a["name"], "sector": a["sector"], "tecnicos": a["tech"], "valoracion": a["val"],
               "score": a["score"], "senal": a["signal"], "fundamentales": a["info"]}
    q = question or ("Entrega una tesis breve: por qué existe (o no) la oportunidad, qué interpreta mal el mercado, qué crecimiento descuenta el precio, "
                     "catalizadores, riesgos y condiciones de invalidación.")
    return _ask(q + "\n\nDATOS (Yahoo Finance, fuente secundaria; pueden tener errores):\n" + json.dumps(payload, default=str, ensure_ascii=False))


def client_summary(result) -> str:
    payload = {"perfil": result.profile, "metricas": result.metrics, "ordenes": result.trades.to_dict("records") if len(result.trades) else [],
               "inclinaciones": {k: v[1] for k, v in result.tilts.items()}, "macro": result.macro, "caza": result.caza_metrics}
    return _ask("Redacta el resumen ejecutivo (4 a 6 párrafos breves, sin títulos ni viñetas) de un informe de portafolio para un CLIENTE no experto, "
                "en español de Chile, tono profesional y cercano. Explica qué se propone, por qué, qué retorno se estima (como estimación, nunca promesa), "
                "qué riesgos existen y qué caída temporal podría ocurrir en una crisis. Usa solo estos datos:\n" + json.dumps(payload, default=str, ensure_ascii=False))
