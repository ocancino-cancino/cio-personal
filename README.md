# CIO Personal: portafolio dinámico, alertas y rebalanceo (estilo WarrenAI)

App en Python (Streamlit) que aplica tu **IPS vivo**:

- Arma el portafolio según tu perfil (conservador, moderado o agresivo).
- **Avisa cuándo rebalancear**, qué fondos **entran** y cuáles **salen**, con el **sustento de cada cambio**.
- Escanea acciones, las valoriza y da **alertas de compra y venta**.
- Incluye una ficha de cada acción al estilo WarrenAI.

## 1. Instalación (una sola vez)

1. Instala Python 3.10 o superior desde [python.org](https://www.python.org/downloads/). En Windows, marca la opción "Add Python to PATH".
2. Descomprime esta carpeta donde quieras.
3. Inicia la app:
   - **Windows:** doble clic en `iniciar_windows.bat`.
   - **Mac:** doble clic en `iniciar_mac.command`. Si macOS lo bloquea, haz clic derecho → Abrir.

La primera vez se instalan las dependencias, lo que toma unos minutos. Luego se abre el navegador en `http://localhost:8501`.

**Alternativa manual:**

```
python -m venv .venv
.venv\Scripts\activate        (Mac: source .venv/bin/activate)
pip install -r requirements.txt        (o requirements-lock.txt para las versiones exactas probadas)
streamlit run app.py
```

**¿Vienes de una versión anterior?** Copia tu carpeta `data/` a la nueva versión antes de abrirla. La primera vez, la app importa tus CSV (posiciones, registro, alertas, tesis, preferencias) a la base `data/cio.db` y los deja renombrados como `*.csv.migrado` como respaldo.

## 2. Uso diario

1. **Barra lateral:** elige el perfil, la moneda para mostrar (USD o CLP), tu capital inicial (si aún no tienes posiciones) y el monto de un nuevo aporte.
2. **Mis posiciones:** registra cada instrumento (ticker, cantidad, costo medio y broker) y presiona Guardar. Desde ahí el motor compara tu cartera real con el objetivo.
3. **Transacciones y rentabilidad:** registra compras, ventas, aportes, retiros y dividendos. La app calcula tu rentabilidad real: TWR (la de tus decisiones), TIR (la de tu bolsillo) y cuánto tendrías si cada aporte hubiera ido al S&P 500. También muestra las ganancias realizadas con su impuesto estimado. El botón «Crear transacciones iniciales» convierte tus posiciones actuales en el punto de partida.
4. **Panel:** muestra el semáforo de rebalanceo, el memo al comité, los gatillos detectados y los parámetros de mercado usados.
5. **Portafolio y rebalanceo:** muestra las órdenes propuestas con el sustento de cada una y el impuesto estimado de cada venta.
   - ENTRA, SALE, AUMENTA o REDUCE.
   - Pruebas de estrés.
   - Rotación de fondos por clase de activo.
   - Estado del sleeve apalancado.
6. **Alertas:** compras que cumplen los umbrales y señales de venta en tu cartera.
7. **Screener:** ranking de todo el universo, con score 0–100 y categoría.
8. **Ficha de acción:** gráfico con MM50 y MM200 y las zonas de compra y venta; DCF en 3 escenarios; reverse DCF; desglose del score; ratios clave.
9. **Registro:** cada aprobación queda guardada con fecha y sustento.

Las órdenes **nunca se ejecutan solas**: tú las apruebas y las ejecutas en tus brokers.

## 3. Cómo decide

| Módulo | Regla |
|---|---|
| Asignación estratégica | Pesos por perfil del IPS v1 (`config.py → PROFILES`). |
| Inclinación táctica | Hasta ±3 pp por clase según tendencia (precio vs MM200) y momentum 12-1m. Se compensa contra liquidez y TIPS, respetando la liquidez mínima. |
| Rotación de fondos | Score por fondo: momentum 40%, tendencia 20%, volatilidad 10%, drawdown 10%, costo (TER) 20%. Reemplaza al fondo actual solo si lo supera por **12+ puntos**, para evitar rotación excesiva. |
| Valoración de acciones | DCF de 10 años con 3 escenarios, WACC = rf + β × prima de riesgo (mínimo 8%), y múltiplos según crecimiento. El DCF da el valor de la empresa y se le resta la deuda neta (deuda − caja) por acción; en bancos y aseguradoras no se ajusta. Valor intrínseco = 60% DCF + 40% múltiplos. Incluye reverse DCF. |
| Score 0–100 | Valoración 20 · Crecimiento 20 · Calidad financiera 15 · Ventajas competitivas* 15 · FCF 10 · Catalizadores* 10 · Riesgo 10. *Aproximados con datos cuantitativos. |
| Compra | Precio ≤ valor intrínseco × (1 − margen exigido de 20%, o 30% si es de alto riesgo) y score ≥ 75. Alta convicción: score ≥ 82 y 10 pp más de margen. Compra gradual: margen ≥ 10% y score ≥ 70. |
| Venta | Precio > valor intrínseco + 20% (sobrevalorada), score < 55 (reducir) o < 45 (salir). **Nunca solo porque bajó.** |
| Rebalanceo | Desvío por clase > ±5 pp, desvío relativo por posición > 25%, rotación de fondo, señal de venta o nueva oportunidad. Si solo hay un aporte nuevo y todo está en banda, se compra lo que está más bajo su peso objetivo, **sin vender**. |
| Satélite | Hasta 6 acciones (moderado) o 10 (agresivo), máximo 8% / 12% por acción y 3 por sector. Si no hay oportunidades suficientes, el saldo queda en liquidez: **no se fuerzan compras**. |
| Apalancado (UPRO) | Solo perfil agresivo, 8%. Requiere S&P sobre MM200, VIX < 20 y Fed sin sesgo alcista (se calcula solo; ver «Parámetros de mercado»). |
| Monedas | El motor trabaja en USD. Las acciones chilenas (.SN) cotizan en CLP y se convierten con el USD/CLP del día antes de sumar la cartera. |
| Impuestos (estimación) | Ganancia = (precio − costo medio) × unidades vendidas. Acciones .SN con presencia bursátil: impuesto único del 10% (art. 107 LIR). Acciones y ETFs extranjeros: tu tasa marginal de Global Complementario (`TAX_MARGINAL_RATE` en config, 23% por defecto). Avisa cuando vender cuesta más del 2% del monto en impuestos. Ojo: el art. 107 está en discusión en la reforma tributaria 2026. |

Todo es editable en `cio_app/config.py`: universo de acciones, fondos candidatos, umbrales, supuestos de retorno, escenarios de estrés y supuestos tributarios.

**Parámetros de mercado automáticos:** en modo en vivo, la tasa libre de riesgo (Treasury 10 años, FRED `DGS10`), el sesgo de la Fed (alza de la tasa Fed en 6 meses o bono a 2 años sobre la tasa Fed, FRED `DFF`/`DGS2`) y la TPM de Chile (mindicador.cl, datos del Banco Central) se actualizan solos. Si una fuente falla, se usa el valor de `config.py` y el Panel lo avisa. Para forzar el sesgo de la Fed, usa `FED_HAWKISH_OVERRIDE`.

## 3b. Estrategia Alpha (para intentar superar al S&P 500)

Cartera de 20 acciones, equiponderada y 100% en renta variable, que se rebalancea cada mes según un ranking multifactor: Momentum 25, Revisiones 20, Calidad 20, Valor 20 y Crecimiento 15. Es el tipo de estrategia detrás de ProPicks y Alpha Picks.

Antes de confiarle dinero, corre su backtest contra el S&P 500, desde la pestaña "Estrategia Alpha" o con este comando:

```
python run.py --backtest
```

- **Limitaciones del backtest:** usa solo factores de precio y el universo actual, lo que introduce sesgo de supervivencia.
- **Cómo seguirla:** registra sus acciones con estrategia = `alpha` y la app te dirá cada mes cuáles entran y cuáles salen.

**¿Aciertan las señales?** En «Señales de compra/venta», el botón «Medir acierto» toma cada alerta guardada en modo en vivo y mide su retorno contra el S&P 500 a 1, 3 y 6 meses. Una compra acierta si le gana al S&P; una venta, si el S&P le gana a la acción.

## 4. Alertas automáticas

`run.py` corre el análisis completo sin abrir la app y deja un reporte en `reports/`:

```
python run.py --perfil moderado
python run.py --perfil agresivo --aporte 5000
python run.py --demo                # prueba sin internet
python run.py --rentabilidad        # solo tu rentabilidad real vs S&P 500 (--moneda CLP para verla en pesos)
```

El reporte incluye la rentabilidad real si tienes transacciones registradas.

**Programarlo:**
- **Windows:** Programador de tareas → Crear tarea básica → diaria a las 18:30 → Programa: `ruta\.venv\Scripts\python.exe`, Argumentos: `run.py`, Iniciar en: la carpeta de la app.
- **Mac:** `crontab -e` y agrega:
  `30 18 * * 1-5 cd /ruta/cio && .venv/bin/python run.py`

**Email (opcional):** define estas variables de entorno: `SMTP_HOST`, `SMTP_PORT` (587), `SMTP_USER`, `SMTP_PASS` y `ALERT_TO`. En Gmail, usa una "contraseña de aplicación". Recibirás un correo con el asunto "REBALANCEO REQUERIDO · N compras, M ventas".

## 4b. Datos oficiales y seguimiento (nuevo)
- **Fundamentales SEC (fuente principal para EE.UU.)**: en la barra lateral escribe tu nombre y email en "SEC User-Agent" (ej. `Orlando Pérez orlando@mail.com`); la SEC lo exige. La app lee los 10-K/10-Q (XBRL), calcula los últimos 12 meses y usa Yahoo solo de respaldo. Si ambas fuentes difieren más de 15% en ingresos, la Ficha y el Screener lo marcan como "discrepancia". Las acciones chilenas (.SN) siguen con Yahoo.
- **Cobre LME oficial**: el análisis del cobre usa el precio contado y a 3 meses de la LME más los inventarios (fuente: Westmetall, publicación diaria). Si no está disponible, vuelve a COMEX y lo indica. Compara siempre con la LME directa antes de una decisión grande.
- **Alertas de precio**: pestaña "Alertas de precio". Tipos: sube sobre, cae bajo, stop, objetivo, variación diaria en %. Se revisan al abrir la app; cada una suena una vez. El botón crea stop y objetivo para las compras tácticas propuestas. Para recibir email sin abrir la app, programa `python run.py --alertas` cada 15 minutos en el Programador de tareas (Windows) o cron (Mac).
- **Tesis y catalizadores**: pestaña "Tesis y catalizadores". Anota por qué compraste, qué invalidaría la tesis y a qué precio, y el objetivo. La app marca cada tesis como vigente o a revisar (precio bajo invalidación, objetivo alcanzado, score bajo 55, señal de reducir/evitar, resultados en ≤14 días) y lista los próximos resultados de tus tesis y posiciones.
- **Respaldo**: tus posiciones, transacciones, alertas, tesis y registro están en `data/cio.db` (SQLite). Copia la carpeta `data/` antes de reemplazar la app por una versión nueva.
- **Proveedor de precios alternativo**: con una API key de [Twelve Data](https://twelvedata.com) en la variable `TWELVEDATA_API_KEY` y `PRICE_PROVIDER = "twelvedata"` en config, las acciones y ETFs de EE.UU. se descargan desde Twelve Data; lo demás (índices, futuros, tipos de cambio, Bolsa de Santiago) sigue en Yahoo.

## 4c. Calendario económico, barómetro de la Fed y noticias (nuevo)
- **Calendario económico** (pestaña propia, estilo Investing): eventos de esta semana y la próxima con hora de Chile, país, importancia (★ a ★★★), dato efectivo, previsión y anterior. Filtra por semana, importancia y país. Fuente: feed semanal público de Forex Factory, más las reuniones de la Fed y del Banco Central de Chile (fechas oficiales en `config.py`: `FOMC_DECISIONS`, `RPM_DECISIONS`). El feed no trae el dato efectivo: la app lo completa desde FRED para desempleo, IPC, nóminas, ventas minoristas y tasa de la Fed; en los demás queda en blanco. La columna «Sorpresa» compara dato y previsión sin juzgar si es bueno o malo.
- **Barómetro Fed** (estilo CME FedWatch): probabilidad de recorte, mantención o alza en la próxima reunión del FOMC y del rango objetivo en las siguientes, con la trayectoria implícita de la tasa. Se calcula con los futuros de fondos federales a 30 días (ZQ) de Yahoo y el rango y la tasa efectiva de FRED. Es una estimación propia con la misma lógica que CME, no su cifra oficial.
- **Noticias**: titulares de la Fed (comunicados oficiales) y de Yahoo Finance para el S&P 500, bonos, petróleo, oro, cobre, USD/CLP, el dólar y tus posiciones. Se ordenan por importancia (Fed, inflación, empleo, aranceles, cobre, Chile…), marcan las que tocan tu cartera y fusionan repetidas. Filtra por importancia, tema, «solo mi cartera» o texto.
- El **Panel** muestra arriba la agenda de la semana: próximos eventos de alta importancia y lo que descuenta el mercado para la Fed.
- **Mantención:** cuando la Fed o el Banco Central publiquen el calendario de un año nuevo, agrega las fechas a `config.py`. Si FRED no responde, el rango de la Fed sale de `FED_TARGET_FALLBACK`: actualízalo después de cada decisión.

## 5. Claude (opcional)

Con la variable `ANTHROPIC_API_KEY` definida (se obtiene en console.anthropic.com):
- El Panel ofrece un análisis crítico de los cambios propuestos, como memo al comité.
- La Ficha permite preguntarle a Claude sobre cada acción.
- `run.py` agrega ese análisis al reporte.

## 6. Para desarrolladores

```
cio_app/            lógica, sin Streamlit
  engine.py         motor del portafolio en etapas (prepare_holdings → rotate_funds → tactical_allocation → build_satellite → propose_trades …)
  analytics.py      técnicos, valoración (DCF con deuda neta), score y señales
  ledger.py         transacciones, posiciones, TWR, TIR, ganancias realizadas y acierto de señales
  fx.py · tax.py · params.py   monedas, impuestos estimados y parámetros de mercado automáticos
  econ_calendar.py · fedwatch.py · news.py   calendario económico, barómetro de la Fed y noticias
  store.py          SQLite (data/cio.db) con migración desde CSV
  cache.py          caché en disco en JSON · providers.py: Twelve Data
  service.py        núcleo para cualquier interfaz (devuelve JSON)
  ui/               una página de Streamlit por pestaña
app.py              interfaz Streamlit · api.py: API REST opcional (FastAPI) · run.py: ejecución programada
tests/              pruebas (pytest), corren sin internet en modo demo
```

- **Pruebas:** `pip install -r requirements-dev.txt` y luego `python -m pytest`. Bloquean el acceso a la red, así que nunca dependen de Yahoo. GitHub Actions las corre en cada cambio (`.github/workflows/tests.yml`).
- **API REST:** `pip install -r requirements-api.txt` y `uvicorn api:app`. Documentación en `http://localhost:8000/docs`. Incluye `/calendario`, `/fed` y `/noticias`. Escucha solo en tu computador: no la expongas a internet sin autenticación.
- **Variables de entorno útiles:** `CIO_DATA_DIR`, `CIO_CACHE_DIR`, `CIO_REPORTS_DIR` (carpetas), `CIO_DEFAULT_MODE=demo` (abrir en modo demo).

## 7. Limitaciones (léelas)

- **Datos:** Yahoo Finance vía yfinance, una fuente secundaria gratuita. Puede tener errores, rezagos o campos vacíos (se muestran como N/D). Verifica las cifras clave en los reportes oficiales (10-K, 10-Q, CMF) antes de ejecutar.
- **Modelo:** el valor intrínseco es un modelo cuantitativo con supuestos estándar. Úsalo como filtro y punto de partida, no como verdad. Las "ventajas competitivas" y los "catalizadores" se aproximan con datos; requieren tu juicio cualitativo.
- **Shocks y retornos:** los shocks de estrés y los retornos esperados por clase son supuestos del analista, no pronósticos.
- **Impuestos:** la app ESTIMA el impuesto de cada venta con supuestos simples (costo medio en USD, tasa única o marginal). El SII mide la ganancia en pesos y hay exenciones y casos especiales: valida con tu asesor tributario antes de vender.
- **Rentabilidad:** depende de que registres todas las transacciones. Si una compra no tiene aporte previo, se asume un aporte ese día.
- **Calendario, Fed y noticias:** dependen de fuentes públicas gratuitas (Forex Factory, Yahoo, FRED, federalreserve.gov) que pueden cambiar de formato o fallar; la app lo avisa y sigue funcionando. Las probabilidades de la Fed son una estimación con precios que pueden venir con retraso.
- **Modo demo:** genera datos simulados solo para probar la interfaz. No los uses para decidir.
