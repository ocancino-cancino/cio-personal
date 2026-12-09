"""
Configuración del sistema CIO Personal (IPS vivo v1 · 30-nov-2026).
Todo lo que define la política de inversión vive aquí: perfiles, fondos candidatos,
universo de acciones, umbrales de señales y de rebalanceo. Edítalo sin tocar el resto del código.
"""

# ---------------------------------------------------------------------------
# Parámetros de mercado (actualízalos en cada revisión mensual)
# ---------------------------------------------------------------------------
RISK_FREE = 0.050          # Treasury 10 años aprox. (nov-2026)
EQUITY_RISK_PREMIUM = 0.045
TERMINAL_GROWTH = 0.025
MIN_WACC = 0.08
FED_HAWKISH = True         # ¿la Fed tiene sesgo alcista? (afecta el sleeve apalancado; en vivo se calcula solo)
CHILE_TPM = 4.50           # Tasa de Política Monetaria del Banco Central de Chile (%), actualizar tras cada RPM
SEC_USER_AGENT = ""        # "Nombre Apellido tu@email.com" (exigido por la SEC). También se puede ingresar en la barra lateral de la app.
PRICE_TTL_MIN = 15         # cada cuántos minutos se vuelven a descargar los precios (fundamentales: 1 vez al día)

# ---------------------------------------------------------------------------
# Clases de activo
# ---------------------------------------------------------------------------
CLASSES = {
    "liq":  "Liquidez",
    "rfr":  "RF real (TIPS)",
    "rfn":  "RF nominal",
    "rfc":  "Crédito IG",
    "us":   "RV EE.UU.",
    "intl": "RV desarrollados ex-EE.UU.",
    "em":   "RV emergentes",
    "cl":   "RV Chile (USD)",
    "oro":  "Oro",
    "sat":  "Satélite (acciones)",
    "tac":  "Táctico apalancado",
}
EQUITY_CLASSES = ["us", "intl", "em", "cl", "sat", "tac"]

# Pesos estratégicos por perfil (suman 100). El motor aplica inclinaciones tácticas encima.
PROFILES = {
    "conservador": {"liq": 15, "rfr": 25, "rfn": 10, "rfc": 5, "us": 23, "intl": 10, "em": 5, "cl": 0, "oro": 7, "sat": 0, "tac": 0},
    "moderado":    {"liq": 10, "rfr": 12, "rfn": 8,  "rfc": 0, "us": 30, "intl": 10, "em": 8, "cl": 2, "oro": 5, "sat": 15, "tac": 0},
    "agresivo":    {"liq": 10, "rfr": 5,  "rfn": 0,  "rfc": 0, "us": 25, "intl": 10, "em": 12, "cl": 3, "oro": 5, "sat": 30, "tac": 0},
    "maximo":      {"liq": 5,  "rfr": 0,  "rfn": 0,  "rfc": 0, "us": 22, "intl": 6,  "em": 10, "cl": 2, "oro": 5, "sat": 50, "tac": 0},
}
PROFILE_NAMES = {"conservador": "Conservador", "moderado": "Moderado", "agresivo": "Agresivo", "maximo": "Máximo crecimiento"}
MIN_LIQUIDITY = {"conservador": 15, "moderado": 10, "agresivo": 10, "maximo": 5}
MAX_STOCK_WEIGHT = {"conservador": 0, "moderado": 8, "agresivo": 12, "maximo": 10}     # % del portafolio total
MAX_SAT_POSITIONS = {"conservador": 0, "moderado": 6, "agresivo": 10, "maximo": 14}
LEVERAGE_PROFILES = ["agresivo", "maximo"]
SAT_LEFTOVER_TO_EQUITY = {"conservador": 0.0, "moderado": 0.5, "agresivo": 0.7, "maximo": 0.85}  # satélite sin llenar → % a RV EE.UU. (resto a liquidez)
SAT_RETURN_HAIRCUT = 0.6   # el retorno del satélite = CAGR modelado de las acciones elegidas × 0,6 (castigo por optimismo del modelo)
MAX_CHILE = 10
TACTICAL_TILT_PP = 3       # inclinación táctica máxima por clase (puntos porcentuales)

# Fondos candidatos por clase. El motor elige el mejor de cada clase (rotación con histéresis).
# ter = gasto anual aprox. en %, verificar en el sitio del emisor. ucits = alternativa domiciliada en Irlanda.
FUNDS = {
    "liq":  [{"t": "SGOV", "n": "iShares 0-3M Treasury", "ter": 0.09, "ucits": "IB01"},
             {"t": "BIL",  "n": "SPDR 1-3M T-Bill", "ter": 0.14, "ucits": "IB01"}],
    "rfr":  [{"t": "SCHP", "n": "Schwab US TIPS", "ter": 0.03, "ucits": "ITPS"},
             {"t": "VTIP", "n": "Vanguard Short-Term TIPS", "ter": 0.04, "ucits": "TP13"},
             {"t": "TIP",  "n": "iShares TIPS Bond", "ter": 0.18, "ucits": "ITPS"}],
    "rfn":  [{"t": "VGIT", "n": "Vanguard Interm. Treasury", "ter": 0.04, "ucits": "CBU7"},
             {"t": "IEF",  "n": "iShares 7-10Y Treasury", "ter": 0.15, "ucits": "CBU0"},
             {"t": "SHY",  "n": "iShares 1-3Y Treasury", "ter": 0.15, "ucits": "IBTS"}],
    "rfc":  [{"t": "VCIT", "n": "Vanguard Interm. Corp", "ter": 0.04, "ucits": "LQDE"},
             {"t": "LQD",  "n": "iShares IG Corporate", "ter": 0.14, "ucits": "LQDE"}],
    "us":   [{"t": "VOO",  "n": "Vanguard S&P 500", "ter": 0.03, "ucits": "CSPX"},
             {"t": "RSP",  "n": "Invesco S&P 500 Equal Weight", "ter": 0.20, "ucits": "XDEW"},
             {"t": "QUAL", "n": "iShares MSCI USA Quality", "ter": 0.15, "ucits": "IUQA"},
             {"t": "VTV",  "n": "Vanguard Value", "ter": 0.04, "ucits": "IUVL"}],
    "intl": [{"t": "IEFA", "n": "iShares Core MSCI EAFE", "ter": 0.07, "ucits": "SMEA"},
             {"t": "VEA",  "n": "Vanguard FTSE Developed", "ter": 0.06, "ucits": "VEVE"},
             {"t": "EFV",  "n": "iShares MSCI EAFE Value", "ter": 0.33, "ucits": "IEFV"}],
    "em":   [{"t": "IEMG", "n": "iShares Core MSCI EM", "ter": 0.09, "ucits": "EIMI"},
             {"t": "EMXC", "n": "iShares MSCI EM ex China", "ter": 0.25, "ucits": "EXCH"},
             {"t": "VWO",  "n": "Vanguard FTSE EM", "ter": 0.08, "ucits": "VFEM"}],
    "cl":   [{"t": "ECH",  "n": "iShares MSCI Chile", "ter": 0.58, "ucits": "—"}],
    "oro":  [{"t": "GLDM", "n": "SPDR Gold MiniShares", "ter": 0.10, "ucits": "SGLN"},
             {"t": "IAU",  "n": "iShares Gold Trust", "ter": 0.25, "ucits": "SGLN"}],
    "tac":  [{"t": "UPRO", "n": "ProShares UltraPro S&P 500 (3x)", "ter": 0.91, "ucits": "—"}],
}
FUND_SWITCH_MIN_GAP = 12   # puntos de score que un fondo debe superar al actual para reemplazarlo

# Universo de acciones a escanear (edítalo libremente). Incluye EE.UU., ADRs internacionales y Chile/Latam.
STOCK_UNIVERSE = [
    # Tecnología y semiconductores
    "MSFT", "GOOGL", "AMZN", "META", "NVDA", "AVGO", "TSM", "ASML", "AMD", "MU", "ADBE", "CRM", "NOW", "ORCL", "QCOM", "KLAC",
    # Financieras y pagos
    "V", "MA", "JPM", "BRK-B", "GS", "SCHW", "MELI", "NU",
    # Salud
    "UNH", "LLY", "NVO", "ABBV", "JNJ", "MRK", "TMO", "ISRG", "VRTX",
    # Consumo
    "COST", "WMT", "PG", "KO", "PEP", "MCD", "NKE",
    # Energía y materiales
    "XOM", "CVX", "COP", "SLB", "FCX", "SCCO", "BHP", "RIO", "LIN",
    # Industriales y defensa
    "CAT", "DE", "GE", "HON", "UNP", "LMT", "RTX",
    # Inmobiliario
    "PLD", "O",
    # Chile y Latam (ADRs)
    "SQM", "BCH", "BSAC", "LTM", "CCU", "ENIC",
    # Crecimiento y mid caps (caza de oportunidades)
    "CRWD", "PANW", "ANET", "VRT", "ETN", "UBER", "SHOP", "ABNB", "AXON", "FICO", "MPWR", "DDOG", "NET", "ZS", "ARM", "APP",
    "TTD", "HOOD", "DECK", "ONON", "DUOL", "TOST", "CAVA", "ELF", "CELH", "SPOT", "NFLX", "INTU", "LRCX", "AMAT",
]

# ---------------------------------------------------------------------------
# Caza de oportunidades (sleeve táctico ADICIONAL al portafolio)
# ---------------------------------------------------------------------------
CAZA_DEFAULT_PCT = {"conservador": 0, "moderado": 5, "agresivo": 15, "maximo": 25}  # % del valor del portafolio core
CAZA_MAX_POS = 8
CAZA_MAX_IDEA_PCT = 20     # % máximo del sleeve por idea
CAZA_MIN_CATALYST = 65     # score de catalizadores mínimo para compra táctica
CAZA_MIN_QUALITY = 50      # score fundamental mínimo (no compramos basura con buenas noticias)
CAZA_MIN_RR = 2.0          # relación objetivo/stop mínima
CAZA_STOP_RANGE = (0.07, 0.15)
CAZA_TIME_STOP_DAYS = 120
CAZA_HIT_RATE = 0.45       # tasa de acierto supuesta (sensibilidad: 35%)
CAZA_TRADES_PER_YEAR = 4   # rotación supuesta del capital del sleeve
CAZA_MIN_MCAP = 1e9        # liquidez mínima para operar tácticamente
# Descubrimiento dinámico (modo en vivo): screens predefinidos de Yahoo que amplían el universo
DISCOVERY_SCREENS = ["undervalued_growth_stocks", "growth_technology_stocks", "undervalued_large_caps", "aggressive_small_caps", "most_actives", "day_gainers"]
DISCOVERY_MAX = 60
CATALYST_DEEP_MAX = 70     # máximo de acciones a las que se les descarga detalle de catalizadores (velocidad)

# ---------------------------------------------------------------------------
# Señales de compra/venta (acciones)
# ---------------------------------------------------------------------------
MOS_REQUIRED = 0.20        # margen de seguridad exigido para comprar
MOS_REQUIRED_HIGH_RISK = 0.30
OVERVALUED_SELL = 0.20     # vender/reducir si el precio supera el valor intrínseco base en +20%
SCORE_BUY = 75
SCORE_HIGH_CONVICTION = 82
SCORE_GRADUAL = 70
SCORE_DETERIORATION = 55   # bajo esto: reducir exposición
SCORE_EXIT = 45            # bajo esto: liquidar

# ---------------------------------------------------------------------------
# Rebalanceo
# ---------------------------------------------------------------------------
BAND_CLASS_PP = 5.0        # desvío absoluto por clase que gatilla rebalanceo
BAND_REL = 0.25            # desvío relativo por posición
MIN_TRADE_USD = 100
MIN_TRADE_PCT = 1.0        # % del portafolio (evita micro-órdenes)
EST_COST_PCT = 0.10        # costo estimado de transacción (% del monto operado)

# Supuestos de retorno esperado anual por clase (%) y shocks de estrés (%), propios del analista.
EXP_RETURN = {"liq": 3.9, "rfr": 5.0, "rfn": 4.8, "rfc": 5.3, "us": 7.0, "intl": 7.5, "em": 8.5, "cl": 8.0, "oro": 4.0, "sat": 9.5, "tac": 12.0}  # "sat" se recalcula con las acciones elegidas
STRESS = {
    "Crisis de renta variable":        {"liq": .5, "rfr": 2, "rfn": 5, "rfc": -2, "us": -35, "intl": -35, "em": -40, "cl": -40, "oro": 5, "sat": -45, "tac": -80},
    "Inflación persistente + tasas":   {"liq": 1, "rfr": -3, "rfn": -8, "rfc": -9, "us": -15, "intl": -14, "em": -16, "cl": -15, "oro": 8, "sat": -22, "tac": -40},
    "Corrección tecnológica / IA":     {"liq": .5, "rfr": 1, "rfn": 3, "rfc": 0, "us": -20, "intl": -10, "em": -18, "cl": -8, "oro": 2, "sat": -28, "tac": -50},
    "Dólar fuerte (+10%)":             {"liq": 0, "rfr": 0, "rfn": 1, "rfc": 0, "us": 0, "intl": -8, "em": -12, "cl": -15, "oro": -6, "sat": -3, "tac": 0},
}

# Indicadores macro del panel
MACRO = {"S&P 500": "^GSPC", "VIX": "^VIX", "Treasury 10A (%)": "^TNX", "Dólar (DXY)": "DX-Y.NYB",
         "USD/CLP": "CLP=X", "Oro": "GC=F", "Cobre": "HG=F", "Petróleo WTI": "CL=F"}

# Claude (opcional): si existe la variable de entorno ANTHROPIC_API_KEY, los memos y la ficha usan Claude.
CLAUDE_MODEL = "claude-sonnet-5-5"

# ---------------------------------------------------------------------------
# Impuestos (estimación para persona natural residente en Chile; valida con tu asesor)
# ---------------------------------------------------------------------------
TAX_MARGINAL_RATE = 0.23   # tu tasa marginal del Global Complementario (aplica a acciones y ETFs extranjeros)
TAX_RATE_CL_107 = 0.10     # impuesto único art. 107 LIR para acciones chilenas con presencia bursátil
TAX_WARN_PCT = 2.0         # avisar si el impuesto estimado supera este % del monto vendido

# ---------------------------------------------------------------------------
# Parámetros de mercado automáticos (cio_app/params.py)
# ---------------------------------------------------------------------------
# RISK_FREE, FED_HAWKISH y CHILE_TPM se actualizan solos desde FRED y mindicador.cl en modo en vivo.
# Los valores de arriba quedan como respaldo. Para forzar el sesgo de la Fed, usa True o False aquí.
FED_HAWKISH_OVERRIDE = None

# ---------------------------------------------------------------------------
# Proveedor de precios (cio_app/data.py)
# ---------------------------------------------------------------------------
# "yahoo" (por defecto) o "twelvedata" (requiere la variable de entorno TWELVEDATA_API_KEY).
# Con Twelve Data, lo que no esté disponible allí se descarga igual desde Yahoo.
PRICE_PROVIDER = "yahoo"

# ---------------------------------------------------------------------------
# Calendario económico, barómetro de la Fed y noticias
# ---------------------------------------------------------------------------
TIMEZONE = "America/Santiago"     # zona horaria en que se muestran los eventos
# Reuniones del FOMC con decisión de tasa (día de la decisión). Fuente: federalreserve.gov (revisar cada año).
# En 2027 la reunión del 26-27 de octubre es de estrategia, sin decisión de tasa, por eso no aparece.
FOMC_DECISIONS = ["2026-01-28", "2026-03-18", "2026-04-29", "2026-06-17", "2026-07-29", "2026-09-16", "2026-10-28", "2026-12-09",
                  "2027-01-27", "2027-03-17", "2027-04-28", "2027-06-09", "2027-07-28", "2027-09-15", "2027-11-17"]
FOMC_SEP = ["2026-03-18", "2026-06-17", "2026-09-16", "2026-12-09"]   # reuniones con proyecciones económicas (dot plot)
FED_TARGET_FALLBACK = (3.75, 4.00)   # rango objetivo de respaldo si FRED no responde (actualizar tras cada FOMC)
# Reuniones de Política Monetaria del Banco Central de Chile (día de la decisión). Fuente: bcentral.cl.
RPM_DECISIONS = ["2026-01-27", "2026-03-24", "2026-04-28", "2026-06-16", "2026-07-28", "2026-09-08", "2026-10-27", "2026-12-15",
                 "2027-01-26", "2027-03-30", "2027-04-27", "2027-06-15", "2027-07-27", "2027-08-31", "2027-10-26", "2027-12-14"]
CAL_COUNTRIES = ["USD", "EUR", "CNY", "GBP", "JPY", "CAD", "AUD", "CHF", "NZD", "CLP"]
NEWS_MACRO_TICKERS = ["^GSPC", "^TNX", "CL=F", "GC=F", "HG=F", "CLP=X", "DX-Y.NYB"]
NEWS_MAX_HOLDINGS = 12               # posiciones de las que se buscan noticias
