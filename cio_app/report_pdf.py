"""
Informe en PDF para clientes: explica en lenguaje claro qué se propone, por qué, qué riesgos tiene
y qué dicen los activos base (cobre, USD/CLP). Gráficos con matplotlib, maquetación con reportlab.
"""
from __future__ import annotations
import io, os
from datetime import date
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle)
from . import config as K

# Fuente con acentos y símbolos (DejaVu viene incluida con matplotlib)
_F = os.path.join(matplotlib.get_data_path(), "fonts", "ttf")
pdfmetrics.registerFont(TTFont("DV", os.path.join(_F, "DejaVuSans.ttf")))
pdfmetrics.registerFont(TTFont("DVB", os.path.join(_F, "DejaVuSans-Bold.ttf")))

INK, MUT, ACC, LINE, BG = colors.HexColor("#111214"), colors.HexColor("#5b5f66"), colors.HexColor("#ff4f00"), colors.HexColor("#cfd1d5"), colors.HexColor("#f3f4f6")
ST = {
    "h1": ParagraphStyle("h1", fontName="DVB", fontSize=22, leading=26, textColor=INK, spaceAfter=6),
    "h2": ParagraphStyle("h2", fontName="DVB", fontSize=14, leading=18, textColor=INK, spaceBefore=12, spaceAfter=6),
    "h3": ParagraphStyle("h3", fontName="DVB", fontSize=11, leading=14, textColor=INK, spaceBefore=8, spaceAfter=3),
    "p": ParagraphStyle("p", fontName="DV", fontSize=10, leading=14.5, textColor=INK, spaceAfter=6, alignment=TA_LEFT),
    "s": ParagraphStyle("s", fontName="DV", fontSize=8.5, leading=11.5, textColor=MUT, spaceAfter=4),
    "cell": ParagraphStyle("cell", fontName="DV", fontSize=8.5, leading=11, textColor=INK),
    "cellb": ParagraphStyle("cellb", fontName="DVB", fontSize=8.5, leading=11, textColor=INK),
    "box": ParagraphStyle("box", fontName="DV", fontSize=10, leading=14.5, textColor=INK, backColor=BG, borderPadding=8, spaceBefore=4, spaceAfter=10),
}
ROLE = {
    "liq": "Reserva de liquidez: protege ante necesidades de caja y permite aprovechar caídas del mercado. Hoy rinde cerca de la tasa de los bonos del Tesoro de corto plazo.",
    "rfr": "Bonos del Tesoro protegidos contra la inflación (TIPS): ofrecen un rendimiento real positivo y amortiguan el portafolio si la inflación sorprende al alza.",
    "rfn": "Bonos del Tesoro tradicionales: suelen subir cuando las acciones caen por una recesión, aportando estabilidad.",
    "rfc": "Bonos corporativos de alta calidad: agregan algo de rendimiento sobre los bonos del gobierno con riesgo de crédito acotado.",
    "us": "Acciones de EE.UU. diversificadas: el motor principal de crecimiento de largo plazo.",
    "intl": "Acciones de países desarrollados fuera de EE.UU.: diversifican geográficamente y reducen la dependencia de un solo mercado.",
    "em": "Acciones de mercados emergentes: mayor potencial de crecimiento, con más volatilidad.",
    "cl": "Acciones chilenas, medidas en dólares: exposición al ciclo local y al cobre, con riesgo cambiario.",
    "oro": "Oro: cobertura frente a crisis, inflación y debilidad del dólar; suele moverse distinto a las acciones.",
    "sat": "Acciones seleccionadas por análisis fundamental: buscan superar al mercado con empresas de calidad compradas con descuento.",
    "tac": "Posición táctica apalancada: solo se activa bajo condiciones de mercado muy específicas y por plazos cortos.",
}
GLOSSARY = [
    ("Valor intrínseco", "Estimación del valor de una empresa según los flujos de caja que generará en el futuro, traídos a valor presente."),
    ("Margen de seguridad", "Diferencia entre el valor intrínseco y el precio. Un margen alto protege si nuestras estimaciones resultan optimistas."),
    ("Media móvil de 200 días (MM200)", "Promedio del precio de los últimos 200 días. Si el precio está sobre ella, la tendencia de largo plazo es alcista."),
    ("RSI", "Indicador de 0 a 100 que mide la fuerza de las alzas recientes. Sobre 70 sugiere sobrecompra; bajo 30, sobreventa."),
    ("Rebalanceo", "Ajustar el portafolio para devolverlo a sus pesos objetivo cuando el mercado los ha desviado."),
    ("Prueba de estrés", "Simulación de cuánto podría caer el portafolio en un escenario adverso, para dimensionar el riesgo antes de que ocurra."),
    ("Relación riesgo/retorno (R/R)", "Cuánto se espera ganar si la tesis se cumple, por cada unidad que se arriesga perder hasta el stop."),
    ("Stop", "Precio en el que se vende para limitar la pérdida si la tesis no se cumple."),
    ("UCITS", "Fondos domiciliados en Europa (p. ej., Irlanda) que suelen ser más eficientes tributariamente para inversionistas no estadounidenses."),
]


def _p(t, s="p"):
    return Paragraph(str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"), ST[s])


def _table(rows, widths, header=True, zebra=True):
    data = [[c if not isinstance(c, str) else _p(c, "cellb" if (header and i == 0) else "cell") for c in r] for i, r in enumerate(rows)]
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    sty = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
    if header:
        sty += [("LINEBELOW", (0, 0), (-1, 0), 1, INK)]
    if zebra:
        sty += [("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, BG])]
    t.setStyle(TableStyle(sty))
    return t


def _img(fig, w=17):
    b = io.BytesIO(); fig.savefig(b, format="png", dpi=170, bbox_inches="tight"); plt.close(fig); b.seek(0)
    im = Image(b); r = im.imageHeight / im.imageWidth
    im.drawWidth = w * cm; im.drawHeight = w * cm * r
    return im


def _pie(class_w):
    pal = {"liq": "#9aa0a6", "rfr": "#4a6fa5", "rfn": "#86a2cc", "rfc": "#b9c7dd", "us": "#ff4f00", "intl": "#ff8a4c", "em": "#ffb48a", "cl": "#9a3412", "oro": "#c9a227", "sat": "#3f3f46", "tac": "#e11d48"}
    items = [(k, v) for k, v in class_w.items() if v > 0.05]
    fig, ax = plt.subplots(figsize=(7.5, 3.4))
    ax.barh([K.CLASSES[k] for k, _ in items][::-1], [v for _, v in items][::-1], color=[pal[k] for k, _ in items][::-1])
    for i, (_, v) in enumerate(items[::-1]):
        ax.text(v + 0.4, i, f"{v:.1f}%", va="center", fontsize=8)
    ax.spines[["top", "right"]].set_visible(False); ax.tick_params(labelsize=8); ax.set_xlabel("% del portafolio", fontsize=8)
    return fig


def _price_fig(s, title, unit):
    s = s.dropna().tail(400)
    fig, ax = plt.subplots(figsize=(7.5, 2.6))
    ax.plot(s.index, s.values, color="#111214", lw=1.3, label="Precio")
    ax.plot(s.index, s.rolling(50).mean(), color="#86a2cc", lw=1, label="Media 50 días")
    full = s
    ax.plot(s.index, full.rolling(200, min_periods=120).mean(), color="#ff4f00", lw=1.1, label="Media 200 días")
    ax.set_title(f"{title} ({unit})", fontsize=9, loc="left"); ax.legend(fontsize=7, frameon=False, ncol=3, loc="upper left")
    ax.spines[["top", "right"]].set_visible(False); ax.tick_params(labelsize=7)
    return fig


def _pct(x, d=1):
    return "N/D" if x is None or x != x else f"{x*100:+.{d}f}%"


def _clean_reason(txt: str) -> str:
    """Convierte el sustento técnico en una explicación más legible para un cliente."""
    rep = {"MM200": "media de 200 días", "MM50": "media de 50 días", "pp": "puntos porcentuales", "TER": "costo anual del fondo", "score": "puntaje"}
    for a, b in rep.items():
        txt = txt.replace(a, b)
    return txt


def macro_reading(macro: dict) -> list[str]:
    out = []
    def g(k):
        return macro.get(k) or {}
    sp, vix, tnx, dxy, clp, au, cu = g("S&P 500"), g("VIX"), g("Treasury 10A (%)"), g("Dólar (DXY)"), g("USD/CLP"), g("Oro"), g("Cobre")
    if sp:
        out.append(f"La bolsa de EE.UU. (S&P 500) se ubica en {sp['last']:,.0f} puntos, {_pct(sp.get('chg1m'))} en el último mes, y "
                   + ("mantiene su tendencia de largo plazo alcista." if sp.get("above200") else "está bajo su promedio de 200 días, lo que exige más cautela al aumentar acciones."))
    if vix:
        out.append(f"El índice de volatilidad (VIX) está en {vix['last']:.1f}: " + ("un nivel de calma relativa." if vix["last"] < 18 else "un nivel de nerviosismo moderado." if vix["last"] < 25 else "un nivel de estrés elevado en los mercados."))
    if tnx:
        out.append(f"El bono del Tesoro a 10 años rinde {tnx['last']:.2f}%. Con tasas en este nivel, la renta fija vuelve a ofrecer retornos atractivos y compite con las acciones, por eso mantiene un rol relevante en el portafolio.")
    if dxy:
        out.append(f"El dólar global (DXY) se mueve {_pct(dxy.get('chg1m'))} en el mes. Un dólar fuerte suele presionar a los commodities y a los mercados emergentes.")
    if clp:
        out.append(f"El tipo de cambio USD/CLP está en ${clp['last']:,.0f} ({_pct(clp.get('chg1m'))} en el mes). Como el portafolio se mide en dólares, un peso débil abarata las compras de activos chilenos en USD.")
    if cu:
        out.append(f"El cobre cotiza en USD {cu['last']:.2f}/lb (COMEX), {_pct(cu.get('chg1m'))} en el mes; es clave para Chile y para el peso.")
    if au:
        out.append(f"El oro está en USD {au['last']:,.0f}/oz ({_pct(au.get('chg1m'))} en el mes), útil como protección del portafolio.")
    return out


def build(R, client: str = "", assets: list | None = None, screen=None, ai_text: str | None = None) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.8 * cm, bottomMargin=1.8 * cm,
                            title="Informe de portafolio", author="CIO Personal")
    E = []
    a, b, cm_ = R.metrics["after"], R.metrics["before"], R.caza_metrics
    prof = K.PROFILE_NAMES[R.profile]
    # ---------------- Portada / resumen
    E += [_p("Informe de portafolio", "h1"),
          _p(f"{('Preparado para ' + client + ' · ') if client else ''}{date.today().strftime('%d-%m-%Y')} · Perfil {prof} · Moneda base: dólares (USD)", "s")]
    if R.mode == "demo":
        E.append(_p("ATENCIÓN: este informe se generó con datos SIMULADOS (modo demo). No debe usarse para tomar decisiones.", "box"))
    E.append(_p("Resumen ejecutivo", "h2"))
    if ai_text:
        for par in [x for x in ai_text.split("\n") if x.strip()]:
            E.append(_p(par))
    else:
        n_tr = len(R.trades)
        ins = ", ".join(R.trades[R.trades["Acción"] == "ENTRA"]["Ticker"]) if n_tr else ""
        outs = ", ".join(R.trades[R.trades["Acción"] == "SALE"]["Ticker"]) if n_tr else ""
        E.append(_p(f"Este informe resume la situación del portafolio, el contexto de mercado y los ajustes que proponemos. "
                    f"El portafolio sigue un perfil {prof.lower()}: busca hacer crecer el patrimonio en el largo plazo, con una exposición a acciones de {a['equity']:.0f}% "
                    f"y el resto en renta fija, oro y liquidez para amortiguar las caídas."))
        E.append(_p(f"Con los supuestos actuales, estimamos un retorno anual de {a['exp_return']:.1f}% para el portafolio principal"
                    + (f" y de {R.metrics['total_er_low']:.1f}%–{R.metrics['total_er']:.1f}% incluyendo el capital destinado a oportunidades tácticas" if cm_.get("budget") else "")
                    + ". Es una estimación basada en supuestos razonables, no una promesa: los mercados pueden entregar resultados mejores o peores, sobre todo en plazos cortos."))
        if n_tr:
            E.append(_p(f"Proponemos {n_tr} ajustes" + (f": incorporar {ins}" if ins else "") + (f"; salir de {outs}" if outs else "")
                        + ". Cada cambio tiene un fundamento explicado más abajo. Ninguna operación se ejecuta sin su aprobación."))
        else:
            E.append(_p("Hoy no proponemos cambios: el portafolio está dentro de sus rangos y no hay señales que justifiquen operar. Mantener también es una decisión activa."))
        E.append(_p(f"En un escenario de crisis bursátil (caída de 35% en las acciones), estimamos que el portafolio podría caer alrededor de "
                    f"{abs(a['stress']['Crisis de renta variable']):.0f}% de forma temporal. Conocer esta cifra de antemano ayuda a mantener la calma y no vender en el peor momento.", "box"))
    # ---------------- Contexto
    E.append(_p("Contexto de mercado", "h2"))
    for t in macro_reading(R.macro):
        E.append(_p("• " + t))
    E.append(_p(f"Lectura del régimen: la bolsa está {'sobre' if R.regime['spx_above200'] else 'bajo'} su promedio de 200 días y la Reserva Federal "
                f"{'mantiene un sesgo de subir tasas' if R.regime['fed_hawkish'] else 'no muestra sesgo de subir tasas'}. "
                + ("Por eso no usamos instrumentos apalancados." if not R.regime["leverage_ok"] else "Las condiciones permiten una pequeña posición táctica apalancada en perfiles agresivos.")))
    if R.tilts:
        E.append(_p("Ajustes tácticos según el mercado:", "h3"))
        for _, txt in R.tilts.values():
            E.append(_p("• " + _clean_reason(txt) + "."))
    # ---------------- Asignación
    E.append(PageBreak())
    E.append(_p("Cómo está construido el portafolio", "h2"))
    E.append(_p("El portafolio combina un núcleo diversificado de bajo costo con posiciones seleccionadas. Cada parte cumple un rol distinto: unas buscan crecimiento y otras estabilidad."))
    E.append(_img(_pie(R.class_target), 16))
    rows = [["Componente", "Peso", "Para qué sirve"]] + [[K.CLASSES[k], f"{v:.1f}%", ROLE.get(k, "")] for k, v in R.class_target.items() if v > 0.05]
    E.append(_table(rows, [3.6 * cm, 1.6 * cm, 11.8 * cm]))
    E.append(Spacer(1, 6))
    tg = R.target
    rows = [["Instrumento", "Clase", "Peso", "Monto USD"]] + [[r["Ticker"], r["Clase"], f"{r['Peso objetivo %']:.1f}%", f"{r['Monto objetivo']:,.0f}"] for r in tg.to_dict("records")]
    E.append(_p("Instrumentos del portafolio objetivo", "h3"))
    E.append(_table(rows, [3 * cm, 6 * cm, 2.5 * cm, 3.5 * cm]))
    E.append(_p("Para inversionistas residentes en Chile, muchos de estos ETFs tienen versiones UCITS domiciliadas en Irlanda, que suelen ser más eficientes en impuestos. Conviene confirmarlo con un asesor tributario.", "s"))
    # ---------------- Cambios
    E.append(_p("Cambios propuestos y su fundamento", "h2"))
    if len(R.trades):
        E.append(_p("A continuación, cada ajuste con su explicación. 'Entra' significa incorporar un instrumento nuevo; 'Sale', venderlo por completo; 'Aumenta' y 'Reduce', ajustar una posición existente."))
        rows = [["Acción", "Ticker", "Monto USD", "Por qué"]] + [[t["Acción"].capitalize(), t["Ticker"], f"{t['Monto USD']:,.0f}", _clean_reason(t["Sustento"])] for t in R.trades.to_dict("records")]
        E.append(_table(rows, [1.8 * cm, 2.6 * cm, 2.2 * cm, 10.4 * cm]))
        E.append(_p(f"Costos estimados de transacción: USD {R.metrics['est_cost']:,.0f}; impuesto estimado sobre ganancias realizadas: USD {R.metrics.get('est_tax', 0):,.0f} (estimación; el cálculo definitivo depende de tu situación tributaria). "
                    "Para las nuevas compras de acciones sugerimos entrar en tres tramos, para no depender del precio de un solo día.", "s"))
    else:
        E.append(_p("No hay cambios propuestos en esta revisión."))
    if len(R.caza_trades):
        E.append(_p("Oportunidades tácticas (capital adicional)", "h3"))
        E.append(_p("Además del portafolio principal, se asigna un capital separado a oportunidades de corto y mediano plazo impulsadas por noticias, resultados o mejoras en las expectativas de los analistas. "
                    "Cada una tiene un precio objetivo y un stop para limitar la pérdida si la idea no funciona."))
        rows = [["Acción", "Ticker", "Monto USD", "Objetivo", "Stop", "Por qué"]] + [[t["Acción"].capitalize(), t["Ticker"], f"{abs(t['Monto USD']):,.0f}", f"{t['Objetivo']:.2f}", f"{t['Stop']:.2f}", _clean_reason(t["Sustento"])[:420]] for t in R.caza_trades.to_dict("records")]
        E.append(_table(rows, [2.2 * cm, 2.4 * cm, 1.9 * cm, 1.8 * cm, 1.6 * cm, 7.1 * cm]))
    # ---------------- Riesgo
    E.append(_p("Riesgos y escenarios", "h2"))
    E.append(_p("Las pruebas de estrés estiman cuánto podría variar el portafolio en escenarios adversos. No son pronósticos: sirven para dimensionar el riesgo y confirmar que es tolerable."))
    rows = [["Escenario", "Portafolio actual", "Portafolio propuesto", "Qué significa"]]
    expl = {"Crisis de renta variable": "Caída fuerte de las bolsas, como en 2008 o 2020.", "Inflación persistente + tasas": "La inflación no cede y los bancos centrales suben tasas; caen acciones y bonos a la vez.",
            "Corrección tecnológica / IA": "Las empresas tecnológicas corrigen tras un período de fuertes alzas.", "Dólar fuerte (+10%)": "El dólar se aprecia y golpea a emergentes, commodities y activos chilenos."}
    for n, v in a["stress"].items():
        rows.append([n, _pct(b["stress"][n] / 100) if b else "—", _pct(v / 100), expl.get(n, "")])
    E.append(_table(rows, [4.4 * cm, 2.6 * cm, 2.8 * cm, 7.2 * cm]))
    E.append(_p("Riesgos principales a vigilar: un alza adicional de tasas de interés, una corrección en las acciones tecnológicas, la evolución del dólar y del cobre, y eventos geopolíticos. "
                "La diversificación entre clases de activos y regiones busca que ningún evento aislado comprometa el patrimonio."))
    # ---------------- Activos base
    if assets:
        E.append(PageBreak())
        E.append(_p("Análisis de activos clave", "h2"))
        E.append(_p("Seguimos de cerca algunos activos que influyen directamente en los portafolios de inversionistas chilenos. Para cada uno combinamos el análisis técnico (tendencias y momentum del precio) con el análisis fundamental (los factores económicos que lo mueven)."))
        for A in assets:
            if not A or not A.get("ok"):
                continue
            T = A["tech"]
            blk = [_p(A["name"], "h3"),
                   _p(f"Conclusión: {A['verdict']}. Precio {T['price']:,.2f} {A['unit']} al {A['asof']}; variación de {_pct(T['ret1m'])} en 1 mes y {_pct(T['ret3m'])} en 3 meses."),
                   _img(_price_fig(A["series"], A["name"], A["unit"]), 16),
                   _p("Lectura técnica: " + _clean_reason("; ".join(T["why"])) + "."
                      + (f" Soporte cercano en {T['sup'][0]:,.2f} y resistencia en {T['res'][0]:,.2f}." if T["sup"] and T["res"] else ""))]
            for n in A["notes"][:4]:
                blk.append(_p("• " + _clean_reason(n)))
            E.append(KeepTogether(blk[:3])); E += blk[3:]
    # ---------------- Oportunidades destacadas
    top = R.alerts[R.alerts["Acción"].str.startswith("COMPRAR")].head(5) if len(R.alerts) else R.alerts
    if len(top):
        E.append(_p("Oportunidades destacadas del análisis fundamental", "h2"))
        E.append(_p("Empresas cuyo precio actual está por debajo de nuestra estimación de valor, con buen puntaje de calidad, crecimiento y solidez financiera. Son candidatas, no recomendaciones automáticas: cada una requiere revisar su tesis y sus riesgos."))
        rows = [["Empresa", "Precio", "Valor estimado", "Potencial", "Puntaje", "Lectura"]]
        for r in top.to_dict("records"):
            rows.append([f"{r['Empresa']} ({r['Ticker']})", f"{r['Precio']:.2f}", f"{r['Valor intrínseco']:.2f}" if r["Valor intrínseco"] == r["Valor intrínseco"] and r["Valor intrínseco"] is not None else "N/D",
                         _pct(r["Upside base"], 0), f"{r['Score']:.0f}/100", r["Categoría"]])
        E.append(_table(rows, [4.8 * cm, 1.8 * cm, 2.3 * cm, 1.9 * cm, 1.8 * cm, 4.4 * cm]))
    # ---------------- Glosario y aviso
    E.append(_p("Glosario", "h2"))
    E.append(_table([["Término", "Significado"]] + [[x, y] for x, y in GLOSSARY], [4.5 * cm, 12.5 * cm]))
    E.append(_p("Aviso importante", "h2"))
    E.append(_p("Este documento tiene fines informativos y no constituye una oferta ni una recomendación personalizada de compra o venta. Las estimaciones de retorno, los valores intrínsecos y las pruebas de estrés se basan en modelos y supuestos que pueden no cumplirse. "
                "Los resultados pasados no garantizan resultados futuros y toda inversión conlleva riesgo, incluida la posible pérdida de capital. Los datos de mercado provienen de fuentes públicas (Yahoo Finance, FRED) que pueden contener errores o rezagos. "
                "Antes de invertir, considere su situación financiera y tributaria, y consulte a un asesor si lo estima necesario.", "s"))

    def footer(c, d):
        c.saveState(); c.setFont("DV", 7.5); c.setFillColor(MUT)
        c.drawString(2 * cm, 1.1 * cm, f"Informe de portafolio · {date.today().strftime('%d-%m-%Y')}" + (f" · {client}" if client else ""))
        c.drawRightString(A4[0] - 2 * cm, 1.1 * cm, f"Página {d.page}")
        c.setStrokeColor(ACC); c.setLineWidth(2); c.line(2 * cm, A4[1] - 1.2 * cm, 4 * cm, A4[1] - 1.2 * cm)
        c.restoreState()
    doc.build(E, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
