"""
Motor del portafolio: régimen de mercado → inclinaciones tácticas → rotación de fondos →
selección del satélite → objetivo por instrumento → detección de rebalanceo → órdenes
(entran / salen / aumentan / reducen) con el sustento de cada cambio.
"""
from __future__ import annotations
from dataclasses import dataclass, field
import numpy as np
from datetime import date
import pandas as pd
from . import config as K
from .analytics import analyze_stock, fund_score, technicals, catalyst_score, caza_signal
from .data import Market
from . import alpha as AL
from . import fx, params, tax

FUND_CLASS = {f["t"]: c for c, fs in K.FUNDS.items() for f in fs}
FUND_META = {f["t"]: f for fs in K.FUNDS.values() for f in fs}


@dataclass
class Result:
    asof: str
    mode: str
    profile: str
    regime: dict
    tilts: dict
    class_target: dict
    fund_table: pd.DataFrame
    stocks: list
    screener: pd.DataFrame
    alerts: pd.DataFrame
    target: pd.DataFrame
    current: pd.DataFrame
    trades: pd.DataFrame
    rebalance_needed: bool
    triggers: list
    metrics: dict
    memo: str
    errors: list = field(default_factory=list)
    caza_ideas: pd.DataFrame = field(default_factory=pd.DataFrame)
    caza_trades: pd.DataFrame = field(default_factory=pd.DataFrame)
    caza_metrics: dict = field(default_factory=dict)
    catalysts: dict = field(default_factory=dict)
    discovered: list = field(default_factory=list)
    alpha_ranked: pd.DataFrame = field(default_factory=pd.DataFrame)
    alpha_sel: dict = field(default_factory=dict)
    macro: dict = field(default_factory=dict)
    histories: dict = field(default_factory=dict)


def _classify(t: str) -> str:
    return FUND_CLASS.get(t, "sat")


def _metrics(class_w: dict, sat_er: float | None = None) -> dict:
    eq = sum(class_w.get(c, 0) for c in K.EQUITY_CLASSES)
    rets = dict(K.EXP_RETURN)
    if sat_er is not None:
        rets["sat"] = sat_er
    er = sum(class_w.get(c, 0) * rets[c] for c in class_w) / 100
    stress = {n: sum(class_w.get(c, 0) * sh.get(c, 0) for c in class_w) / 100 for n, sh in K.STRESS.items()}
    return {"equity": eq, "exp_return": er, "stress": stress}


# ---------------------------------------------------------------------------
# Etapas del motor. run() las encadena; cada una se puede probar por separado.
# ---------------------------------------------------------------------------
def prepare_holdings(holdings: pd.DataFrame | None) -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    """Normaliza las posiciones y las separa en core, caza y alpha."""
    holdings = holdings if holdings is not None and len(holdings) else pd.DataFrame(columns=["ticker", "shares", "avg_cost", "broker"])
    holdings = holdings.copy()
    holdings["ticker"] = holdings["ticker"].astype(str).str.upper().str.strip()
    holdings = holdings[holdings["ticker"] != ""]
    if "estrategia" not in holdings:
        holdings["estrategia"] = "core"
    holdings["estrategia"] = holdings["estrategia"].fillna("core").astype(str).str.lower().str.strip()
    if "fecha_entrada" not in holdings:
        holdings["fecha_entrada"] = None
    caza_h = holdings[holdings["estrategia"] == "caza"].copy()
    alpha_cur = list(holdings.loc[holdings["estrategia"] == "alpha", "ticker"])
    core = holdings[~holdings["estrategia"].isin(["caza", "alpha"])].copy()
    return core, caza_h, alpha_cur


def usd_prices(hist: dict[str, pd.Series]) -> dict[str, float]:
    """Último precio de cada ticker convertido a USD (las acciones .SN cotizan en CLP)."""
    rates = fx.spot_rates(hist)
    out = {}
    for t, s in hist.items():
        v = fx.to_usd(float(s.iloc[-1]), fx.currency_of(t), rates)
        if v is not None:
            out[t] = v
    return out


def market_regime(hist: dict, px: dict) -> tuple[dict, dict]:
    spx = hist.get("^GSPC") if "^GSPC" in hist else hist.get("SPY")
    vix = px.get("^VIX")
    regime = {"spx_above200": bool(spx is not None and technicals(spx)["above200"]), "vix": vix, "fed_hawkish": K.FED_HAWKISH}
    regime["leverage_ok"] = regime["spx_above200"] and (vix is not None and vix < 20) and not K.FED_HAWKISH
    macro = {}
    for name, t in K.MACRO.items():
        if t in hist:
            s = hist[t]
            macro[name] = {"last": float(s.iloc[-1]), "chg1m": float(s.iloc[-1] / s.iloc[-22] - 1) if len(s) > 22 else None,
                           "above200": bool(s.iloc[-1] > s.tail(200).mean())}
    return regime, macro


def rotate_funds(hist: dict, holdings: pd.DataFrame, px: dict) -> tuple[dict, dict, pd.DataFrame]:
    """Elige el mejor fondo de cada clase, con histéresis frente al fondo actual."""
    rows, chosen, reasons = [], {}, {}
    for c, funds in K.FUNDS.items():
        cand = []
        for f in funds:
            if f["t"] in hist:
                fs = fund_score(hist[f["t"]], f["ter"])
                cand.append((f, fs))
                rows.append({"Clase": K.CLASSES[c], "Ticker": f["t"], "Fondo": f["n"], "UCITS": f["ucits"], "TER %": f["ter"], "Score": fs["total"],
                             "Mom 12-1m": fs["tech"]["mom12_1"], "Ret 6m": fs["tech"]["ret6m"], "Sobre MM200": fs["tech"]["above200"],
                             "Vol": fs["tech"]["vol"], "_class": c})
        if not cand:
            continue
        held_in_c = holdings[holdings["ticker"].map(_classify) == c]
        if len(held_in_c):
            vals = held_in_c.assign(v=held_in_c.apply(lambda r: r["shares"] * px.get(r["ticker"], 0), axis=1)).sort_values("v", ascending=False)
            inc_t = vals.iloc[0]["ticker"]
        else:
            inc_t = funds[0]["t"]
        inc = next(((f, fs) for f, fs in cand if f["t"] == inc_t), cand[0])
        best = max(cand, key=lambda x: x[1]["total"])
        if best[0]["t"] != inc[0]["t"] and best[1]["total"] >= inc[1]["total"] + K.FUND_SWITCH_MIN_GAP:
            chosen[c] = best[0]["t"]
            bt, it = best[1]["tech"], inc[1]["tech"]
            reasons[best[0]["t"]] = [f"Reemplaza a {inc[0]['t']} en {K.CLASSES[c]}: score {best[1]['total']:.0f} vs {inc[1]['total']:.0f} "
                                     f"(umbral +{K.FUND_SWITCH_MIN_GAP}). Momentum 12-1m {_p(bt['mom12_1'])} vs {_p(it['mom12_1'])}; "
                                     f"{'sobre' if bt['above200'] else 'bajo'} MM200 vs {'sobre' if it['above200'] else 'bajo'}; "
                                     f"TER {best[0]['ter']}% vs {inc[0]['ter']}%."]
            reasons[inc[0]["t"]] = [f"Sale de {K.CLASSES[c]}: lo reemplaza {best[0]['t']}, que muestra mejor score ({best[1]['total']:.0f} vs {inc[1]['total']:.0f})."]
        else:
            chosen[c] = inc[0]["t"]
    fund_table = pd.DataFrame(rows)
    if len(fund_table):
        fund_table["Elegido"] = fund_table.apply(lambda r: r["Ticker"] == chosen.get(r["_class"]), axis=1)
    return chosen, reasons, fund_table


def tactical_allocation(profile: str, hist: dict, chosen: dict, regime: dict, reasons: dict) -> tuple[dict, dict]:
    """Pesos por clase: estratégico del perfil + inclinaciones tácticas + sleeve apalancado."""
    base = dict(K.PROFILES[profile])
    tilts = {}
    for c in ["us", "intl", "em", "cl", "oro"]:
        if base.get(c, 0) <= 0 or c not in chosen:
            continue
        t = technicals(hist[chosen[c]])
        sig = (1 if t["above200"] else -1) + (1 if (t["mom12_1"] or 0) > 0 else -1)
        size = min(K.TACTICAL_TILT_PP if c != "oro" else 2, max(1.0, round(base[c] * 0.3, 1)))
        tilt = size if sig == 2 else -size if sig == -2 else 0
        tilt = max(tilt, -base[c])
        if tilt:
            tilts[c] = (tilt, f"{K.CLASSES[c]}: {'sobre' if t['above200'] else 'bajo'} MM200 y momentum 12-1m {_p(t['mom12_1'])} "
                              f"→ {'sobreponderar' if tilt > 0 else 'subponderar'} {abs(tilt)} pp")
    class_w = dict(base)
    for c, (tl, _) in tilts.items():
        class_w[c] += tl
    net = sum(tl for tl, _ in tilts.values())
    # El neto se compensa contra liquidez y TIPS respetando la liquidez mínima
    class_w["liq"] -= net / 2; class_w["rfr"] -= net / 2
    if class_w["rfr"] < 0:
        class_w["liq"] += class_w["rfr"]; class_w["rfr"] = 0
    if class_w["liq"] < K.MIN_LIQUIDITY[profile]:
        gap = K.MIN_LIQUIDITY[profile] - class_w["liq"]; class_w["liq"] += gap
        for c in sorted(tilts, key=lambda c: -tilts[c][0]):
            if tilts[c][0] > 0 and gap > 0:
                cut = min(gap, tilts[c][0]); class_w[c] -= cut; gap -= cut
    if profile in K.LEVERAGE_PROFILES and regime["leverage_ok"]:
        class_w["tac"] = 8; class_w["us"] -= 8
        reasons["UPRO"] = ["Se cumplen las condiciones: S&P sobre MM200, VIX < 20 y Fed sin sesgo alcista. Sleeve táctico de 8% (sustituye VOO). Stop: salir si el S&P cierra bajo su MM200."]
    return tilts, class_w


def analyze_universe(m: Market, universe: list[str], hist: dict, held: set) -> list:
    stocks = []
    for t in universe:
        if t in hist:
            info = m.info(t, float(hist[t].iloc[-1]))
            if m.mode == "live" and not info:
                m.errors.append(f"Sin fundamentales para {t}")
                continue
            stocks.append(analyze_stock(t, hist[t], info, held=t in held))
    return stocks


def build_satellite(profile: str, stocks: list, held: set, held_stocks: list, cur_w: dict, class_w: dict, chosen: dict, reasons: dict) -> tuple[dict, float | None]:
    """Selecciona las acciones del satélite (modifica class_w con el saldo no usado)."""
    sat_budget = class_w.get("sat", 0); sat_w = {}
    maxw = K.MAX_STOCK_WEIGHT[profile]
    if sat_budget > 0:
        by_t = {s["ticker"]: s for s in stocks}
        unit = sat_budget / max(1, K.MAX_SAT_POSITIONS[profile])
        MULT = {"Compra potencial de alta convicción": 1.5, "Compra potencial": 1.0, "Compra gradual": 0.5}
        # 1) Posiciones existentes
        for t in held_stocks:
            s = by_t.get(t)
            if not s:
                continue
            cat, cw = s["signal"]["category"], cur_w.get(t, 0)
            if cat in ("Evitar",) or s["score"]["total"] < K.SCORE_EXIT:
                sat_w[t] = 0; reasons[t] = [_stock_reason(s, "SALE")]
            elif cat == "Reducir exposición":
                sat_w[t] = round(cw / 2, 2); reasons[t] = [_stock_reason(s, "REDUCE")]
            else:
                sat_w[t] = min(cw, maxw)
                tw = min(maxw, unit * MULT.get(cat, 0))
                if cat.startswith("Compra") and cw < tw * (1 - K.BAND_REL):
                    sat_w[t] = tw
                    reasons[t] = [_stock_reason(s, "AUMENTA")]
                elif cw > maxw:
                    reasons[t] = [f"Recorta a {maxw}%: límite de concentración del IPS por acción."]
        # 2) Nuevas oportunidades
        used = sum(sat_w.values()); slots = K.MAX_SAT_POSITIONS[profile] - sum(1 for v in sat_w.values() if v > 0)
        sectors = {}
        for t, v in sat_w.items():
            if v > 0 and t in by_t:
                sectors[by_t[t]["sector"]] = sectors.get(by_t[t]["sector"], 0) + 1
        cands = sorted([s for s in stocks if s["ticker"] not in held and s["signal"]["category"].startswith("Compra")],
                       key=lambda s: (-["Compra potencial de alta convicción", "Compra potencial", "Compra gradual"].index(s["signal"]["category"]) * 100 + s["score"]["total"]), reverse=True)
        for s in cands:
            if slots <= 0 or used >= sat_budget - 0.5:
                break
            if sectors.get(s["sector"], 0) >= 3:
                continue
            mult = MULT[s["signal"]["category"]]
            w = min(maxw, unit * mult, sat_budget - used)
            if w < 0.5:
                continue
            sat_w[s["ticker"]] = round(w, 2); used += w; slots -= 1
            sectors[s["sector"]] = sectors.get(s["sector"], 0) + 1
            reasons[s["ticker"]] = [_stock_reason(s, "ENTRA")]
        leftover = sat_budget - sum(sat_w.values())
        if leftover > 0.01:
            to_eq = leftover * K.SAT_LEFTOVER_TO_EQUITY[profile]
            class_w["us"] += to_eq; class_w["liq"] += leftover - to_eq
            if to_eq > 0.01:
                reasons.setdefault(chosen.get("us", "VOO"), []).append(
                    f"Recibe {to_eq:.1f} pp del satélite: no hay suficientes acciones que cumplan el umbral, así que se mantiene la exposición a renta variable vía índice en vez de forzar compras.")
            if leftover - to_eq > 0.01:
                reasons.setdefault(chosen.get("liq", "SGOV"), []).append(
                    f"Recibe {leftover - to_eq:.1f} pp del satélite sin oportunidades que cumplan el umbral (score ≥ {K.SCORE_GRADUAL} y margen de seguridad): munición para futuras compras.")
        class_w["sat"] = sum(sat_w.values())
    by_t_all = {s["ticker"]: s for s in stocks}
    sel = [(by_t_all[t]["val"]["cagr3y"], w) for t, w in sat_w.items() if w > 0 and t in by_t_all and by_t_all[t]["val"]["cagr3y"] is not None]
    sat_er = None
    if sel:
        sat_er = max(6.0, min(25.0, sum(c * w for c, w in sel) / sum(w for _, w in sel) * 100 * K.SAT_RETURN_HAIRCUT))
    return sat_w, sat_er


def instrument_targets(class_w: dict, sat_w: dict, chosen: dict, tilts: dict, reasons: dict, total_after: float, px: dict) -> tuple[dict, pd.DataFrame]:
    tgt = {}
    for c, w in class_w.items():
        if c == "sat" or w <= 0.001:
            continue
        t = chosen.get(c) or (K.FUNDS[c][0]["t"] if c in K.FUNDS else None)
        if t:
            tgt[t] = tgt.get(t, 0) + w
    for t, w in sat_w.items():
        if w > 0:
            tgt[t] = w
    s_ = sum(tgt.values())
    tgt = {t: w * 100 / s_ for t, w in tgt.items()}
    for c, (tl, txt) in tilts.items():
        if chosen.get(c):
            reasons.setdefault(chosen[c], []).append("Inclinación táctica: " + txt)
    target = pd.DataFrame([{"Ticker": t, "Clase": K.CLASSES[_classify(t)], "_class": _classify(t), "Peso objetivo %": w,
                            "Monto objetivo": w / 100 * total_after, "Precio": px.get(t)} for t, w in sorted(tgt.items(), key=lambda x: -x[1])])
    return tgt, target


def current_positions(holdings: pd.DataFrame, px: dict, total_cur: float) -> pd.DataFrame:
    return pd.DataFrame([{"Ticker": r.ticker, "Clase": K.CLASSES[_classify(r.ticker)], "_class": _classify(r.ticker), "Acciones": r.shares,
                          "Costo medio": r.avg_cost, "Precio": px.get(r.ticker), "Valor": r.shares * px.get(r.ticker, 0),
                          "Peso actual %": (r.shares * px.get(r.ticker, 0)) / total_cur * 100 if total_cur else 0,
                          "Broker": getattr(r, "broker", "")} for r in holdings.itertuples()],
                        columns=["Ticker", "Clase", "_class", "Acciones", "Costo medio", "Precio", "Valor", "Peso actual %", "Broker"])


def detect_triggers(cur: pd.DataFrame, class_w: dict, tgt: dict, held: set, cur_w: dict, total_cur: float, total_after: float,
                    chosen: dict, reasons: dict, stocks: list, sat_w: dict, new_cash: float) -> list[str]:
    cur_class = cur.groupby("_class")["Valor"].sum().div(total_cur).mul(100).to_dict() if total_cur else {}
    triggers = []
    if total_cur == 0:
        triggers.append("Portafolio nuevo: construir posiciones iniciales (entrada escalonada recomendada para renta variable).")
    else:
        for c in sorted(set(list(cur_class) + list(class_w))):
            d = cur_class.get(c, 0) - class_w.get(c, 0)
            if abs(d) > K.BAND_CLASS_PP:
                triggers.append(f"{K.CLASSES[c]} fuera de banda: {cur_class.get(c,0):.1f}% vs objetivo {class_w.get(c,0):.1f}% ({d:+.1f} pp).")
        for t in sorted(set(list(tgt) + list(held))):
            cw = cur_w.get(t, 0) * total_after / total_cur if total_cur else 0
            tw = tgt.get(t, 0)
            if tw > 0 and abs(cw - tw) / tw > K.BAND_REL and abs(cw - tw) > 1:
                triggers.append(f"{t}: peso {cw:.1f}% vs objetivo {tw:.1f}% (desvío relativo {abs(cw-tw)/tw*100:.0f}%).")
    for c, t in chosen.items():
        if class_w.get(c, 0) > 0 and t in reasons and any(r.startswith("Reemplaza") for r in reasons[t]):
            triggers.append(f"Rotación de fondo en {K.CLASSES[c]}: entra {t}.")
    for s in stocks:
        if s["ticker"] in held and s["signal"]["action"] in ("VENDER", "VENDER / REDUCIR"):
            triggers.append(f"Señal de venta en {s['ticker']}: {s['signal']['category']}.")
        if s["ticker"] in sat_w and s["ticker"] not in held and sat_w[s["ticker"]] > 0:
            triggers.append(f"Nueva oportunidad: {s['ticker']} ({s['signal']['category']}, score {s['score']['total']:.0f}).")
    if new_cash > 0:
        triggers.append(f"Nuevo aporte de USD {new_cash:,.0f} por asignar.")
    return triggers


def propose_trades(profile: str, cur: pd.DataFrame, tgt: dict, held: set, reasons: dict, total_cur: float, total_after: float,
                   new_cash: float, px: dict, triggers: list) -> tuple[pd.DataFrame, bool]:
    trades = []
    thr = max(K.MIN_TRADE_USD, K.MIN_TRADE_PCT / 100 * total_after)
    for t in sorted(set(tgt) | held):
        cv = float(cur.loc[cur["Ticker"] == t, "Valor"].sum()) if len(cur) else 0.0
        tv = tgt.get(t, 0) / 100 * total_after
        d = tv - cv
        if abs(d) < thr:
            continue
        act = "ENTRA" if cv == 0 else "SALE" if tv == 0 else "AUMENTA" if d > 0 else "REDUCE"
        why = list(reasons.get(t) or [])
        is_switch = any(w.startswith(("Reemplaza", "Sale de")) for w in why)
        if act in ("AUMENTA", "REDUCE") and not is_switch:
            why.insert(0, f"Rebalanceo: peso actual {cv/total_after*100:.1f}% vs objetivo {tgt.get(t,0):.1f}% ({(cv/total_after*100-tgt.get(t,0)):+.1f} pp)"
                          + (" tras el aporte." if new_cash > 0 else ".") + (" Contexto:" if why else ""))
        if not why:
            if act in ("AUMENTA", "REDUCE"):
                why = [("Aporte nuevo: completa su peso objetivo." if (new_cash > 0 and d > 0) else "Rebalanceo a su peso objetivo por desvío de banda.")]
            elif act == "ENTRA":
                why = [f"Posición estructural del perfil {profile} en {K.CLASSES[_classify(t)]}."]
            else:
                why = ["Ya no forma parte del portafolio objetivo."]
        trades.append({"Acción": act, "Ticker": t, "Clase": K.CLASSES[_classify(t)], "Monto USD": d, "Unidades aprox.": d / px[t] if px.get(t) else None,
                       "Peso actual %": cv / total_after * 100, "Peso objetivo %": tgt.get(t, 0), "Sustento": " ".join(why)})
    trades = pd.DataFrame(trades)
    if len(trades):
        order = {"SALE": 0, "REDUCE": 1, "ENTRA": 2, "AUMENTA": 3}
        trades = trades.sort_values(by=["Acción", "Monto USD"], key=lambda col: col.map(order) if col.name == "Acción" else -col.abs()).reset_index(drop=True)
    structural = [tr for tr in triggers if not tr.startswith("Nuevo aporte")]
    if len(trades) and total_cur > 0 and not structural:
        # Sin gatillos de rebalanceo: solo se invierte el aporte en los activos bajo su objetivo, sin ventas.
        buys = trades[trades["Monto USD"] > 0].copy()
        if new_cash > 0 and len(buys):
            buys["Monto USD"] = buys["Monto USD"] / buys["Monto USD"].sum() * new_cash
            buys["Unidades aprox."] = buys.apply(lambda r: r["Monto USD"] / px[r["Ticker"]] if px.get(r["Ticker"]) else None, axis=1)
            buys["Sustento"] = "Aporte nuevo asignado al activo más bajo su peso objetivo. " + buys["Sustento"]
            trades = buys.reset_index(drop=True)
        else:
            trades = trades.iloc[0:0]
    rebalance_needed = bool(structural) and bool(len(trades))
    return trades, rebalance_needed


def screener_table(stocks: list, hist: dict, held: set) -> tuple[pd.DataFrame, pd.DataFrame]:
    from .screen import _checks
    scr = pd.DataFrame([{"Empresa": s["name"], "Ticker": s["ticker"], "Sector": s["sector"], "Precio": s["tech"]["price"],
                         "Fecha dato": str(pd.Timestamp(hist[s["ticker"]].index[-1]).date()), "Alertas de datos": "; ".join(_checks(hist[s["ticker"]], s["info"])), "Valor intrínseco": s["val"]["iv"],
                         "Upside base": s["val"]["upside"], "CAGR esperado 3a": s["val"]["cagr3y"], "Riesgo": "Alto" if s["signal"]["high_risk"] else ("Medio" if s["tech"]["vol"] > 0.30 else "Bajo"),
                         "Score": s["score"]["total"], "Categoría": s["signal"]["category"], "Acción": s["signal"]["action"], "Entrada ≤": s["signal"]["entry"],
                         "Venta ≥": s["signal"]["exit"], "En cartera": s["ticker"] in held, "Fuente fundamentales": str(s["info"].get("_fund_source", "Yahoo Finance")).split(" (")[0]} for s in stocks])
    if len(scr):
        scr = scr.sort_values("Score", ascending=False).reset_index(drop=True)
        scr.insert(0, "Ranking", range(1, len(scr) + 1))
    alerts = scr[(scr["Acción"].isin(["COMPRAR", "COMPRAR POR TRAMOS"])) | ((scr["En cartera"]) & (scr["Acción"].isin(["VENDER", "VENDER / REDUCIR"])))] if len(scr) else scr
    return scr, alerts


def run(profile: str, holdings: pd.DataFrame | None = None, new_cash: float = 0.0, mode: str = "live", capital_if_empty: float = 100_000,
        caza_capital: float | None = None) -> Result:
    m = Market(mode)
    mkt_params = params.apply(mode)
    holdings, caza_h, alpha_cur = prepare_holdings(holdings)
    held = set(holdings["ticker"])
    fund_tickers = list(FUND_CLASS)
    held_stocks = [t for t in held if t not in FUND_CLASS]
    discovered = [t for t in m.discover(K.DISCOVERY_MAX) if t not in K.STOCK_UNIVERSE and t not in FUND_CLASS]
    universe = list(dict.fromkeys(K.STOCK_UNIVERSE + held_stocks + discovered + list(caza_h["ticker"]) + alpha_cur))
    hist = m.history(fund_tickers + universe + list(K.MACRO.values()) + ["SPY"] + fx.FX_TICKERS)
    if not any(t in hist for t in fund_tickers):
        raise RuntimeError("No se pudieron descargar precios de mercado (¿sin conexión a internet o Yahoo Finance bloqueado?). "
                           "Revisa tu conexión o usa el modo Demo para probar la app. Detalle: " + "; ".join(m.errors[:3]))
    px = usd_prices(hist)                     # precios en USD: base de toda la valorización de la cartera
    for t in held | set(caza_h["ticker"]):
        if t in hist and t not in px:
            m.errors.append(f"Sin tipo de cambio para valorizar {t} ({fx.currency_of(t)}): se omite.")

    regime, macro = market_regime(hist, px)
    chosen, reasons, fund_table = rotate_funds(hist, holdings, px)
    tilts, class_w = tactical_allocation(profile, hist, chosen, regime, reasons)
    stocks = analyze_universe(m, universe, hist, held)

    total_cur = float(sum(r.shares * px.get(r.ticker, 0) for r in holdings.itertuples()))
    total_after = (total_cur if total_cur > 0 else capital_if_empty) + new_cash
    cur_w = {r.ticker: r.shares * px.get(r.ticker, 0) / total_after * 100 for r in holdings.itertuples()} if total_after else {}
    sat_w, sat_er = build_satellite(profile, stocks, held, held_stocks, cur_w, class_w, chosen, reasons)
    tgt, target = instrument_targets(class_w, sat_w, chosen, tilts, reasons, total_after, px)

    cur = current_positions(holdings, px, total_cur)
    triggers = detect_triggers(cur, class_w, tgt, held, cur_w, total_cur, total_after, chosen, reasons, stocks, sat_w, new_cash)
    trades, rebalance_needed = propose_trades(profile, cur, tgt, held, reasons, total_cur, total_after, new_cash, px, triggers)
    trades = tax.annotate_trades(trades, holdings, px)

    scr, alerts = screener_table(stocks, hist, held)
    cur_class = cur.groupby("_class")["Valor"].sum().div(total_cur).mul(100).to_dict() if total_cur else {}
    metrics = {"before": _metrics(cur_class, sat_er) if cur_class else None, "after": _metrics(class_w, sat_er), "sat_er": sat_er,
               "turnover": float(trades["Monto USD"].abs().sum()) if len(trades) else 0.0, "total_current": total_cur, "total_after": total_after,
               "est_tax": float(trades["Impuesto est. USD"].sum()) if len(trades) and "Impuesto est. USD" in trades else 0.0,
               "usdclp": fx.spot_rates(hist).get("CLP"), "market_params": mkt_params}
    metrics["est_cost"] = metrics["turnover"] * K.EST_COST_PCT / 100
    # ---------------- Caza de oportunidades (sleeve adicional) ----------------
    caza_ideas, caza_trades, caza_m, cats = _caza(m, profile, stocks, hist, px, caza_h, sat_w, total_after, caza_capital)
    core_val = total_after
    tot_val = core_val + caza_m["budget"]
    metrics["total_er"] = (core_val * metrics["after"]["exp_return"] + caza_m["budget"] * caza_m["er"]) / tot_val if tot_val else metrics["after"]["exp_return"]
    metrics["total_er_low"] = (core_val * metrics["after"]["exp_return"] + caza_m["budget"] * caza_m["er_low"]) / tot_val if tot_val else metrics["after"]["exp_return"]
    for _, r_ in caza_trades.iterrows():
        if r_["Acción"] != "COMPRA TÁCTICA":
            triggers.append(f"Caza: {r_['Acción']} en {r_['Ticker']} ({r_['Estado']}).")
    if len(caza_trades) and (caza_trades["Acción"] != "COMPRA TÁCTICA").any():
        rebalance_needed = True
    alpha_ranked = AL.rank_universe(stocks, cats)
    alpha_sel = AL.select(alpha_ranked, alpha_cur)
    if alpha_cur and (alpha_sel["enter"] or alpha_sel["exit"]):
        triggers.append(f"Estrategia Alpha: rebalanceo mensual ({len(alpha_sel['enter'])} entran, {len(alpha_sel['exit'])} salen).")
    memo = build_memo(profile, regime, tilts, trades, triggers, metrics, mode, caza_m, caza_trades)
    return Result(date.today().isoformat(), mode, profile, regime, tilts, class_w, fund_table, stocks, scr, alerts, target, cur, trades,
                  rebalance_needed, triggers, metrics, memo, errors=m.errors, macro=macro, histories=hist, caza_ideas=caza_ideas,
                  caza_trades=caza_trades, caza_metrics=caza_m, catalysts=cats, discovered=discovered, alpha_ranked=alpha_ranked, alpha_sel=alpha_sel)



def run_backtest(mode: str = "live", regime_filter: bool = True, years: int = 10) -> dict:
    m = Market(mode)
    h = m.history_long(K.STOCK_UNIVERSE + ["SPY"], years=years + 2)
    bench = h.pop("SPY", None)
    res = AL.backtest(h, bench, regime_filter=regime_filter, start_years=years)
    res["errors"] = m.errors[:10]
    res["universe"] = len(h)
    return res


def _caza(m, profile, stocks, hist, px, caza_h, sat_w, core_total, caza_capital):
    budget = caza_capital if caza_capital is not None else K.CAZA_DEFAULT_PCT[profile] / 100 * core_total
    held = {r.ticker: r for r in caza_h.itertuples()}
    cur_val = float(sum(r.shares * px.get(r.ticker, 0) for r in caza_h.itertuples()))
    budget = max(budget, cur_val)
    bench = hist.get("VOO") if "VOO" in hist else hist.get("^GSPC")
    b3 = technicals(bench)["ret3m"] if bench is not None else None
    pool = sorted([s for s in stocks if s["score"]["total"] >= 45 or s["ticker"] in held],
                  key=lambda s: -(s["score"]["total"] + 100 * (s["tech"].get("ret3m") or 0)))
    if m.mode == "live":
        pool = pool[:K.CATALYST_DEEP_MAX] + [s for s in pool[K.CATALYST_DEEP_MAX:] if s["ticker"] in held]
    rows, cats = [], {}
    for s in pool:
        t = s["ticker"]
        cs = catalyst_score(m.catalyst(t), s["tech"], b3)
        cats[t] = cs
        h = held.get(t)
        days = None
        if h is not None and getattr(h, "fecha_entrada", None) and str(h.fecha_entrada) not in ("None", "nan", ""):
            try:
                days = (pd.Timestamp(date.today()) - pd.Timestamp(h.fecha_entrada)).days
            except Exception:
                days = None
        sg = caza_signal(s, cs, held_cost=(h.avg_cost if h is not None and h.avg_cost > 0 else None), held_days=days)
        if h is None and t in sat_w and sat_w[t] > 0 and sg["action"] == "COMPRA TÁCTICA":
            sg = {**sg, "action": "VIGILAR", "status": "Ya incluida en el satélite", "why": sg["why"] + ["Ya se compra en el satélite: no duplicar exposición"]}
        rows.append({"Ticker": t, "Empresa": s["name"], "Sector": s["sector"], "Precio": s["tech"]["price"], "Catalizadores": cs["total"], "Calidad": s["score"]["total"],
                     "Acción": sg["action"], "Estado": sg["status"], "Objetivo": sg["target"], "Stop": sg["stop"], "R/R": sg["rr"], "Potencial": sg["potential"],
                     "Riesgo al stop": -sg["stop_dist"], "Esperado por operación": sg["exp_trade"], "Próximos resultados": cs["next_earnings"],
                     "Sustento": " · ".join(sg["why"]), "Fuente objetivo": sg["tsrc"], "En cartera caza": h is not None,
                     "_valor": (h.shares * px.get(t, 0)) if h is not None else 0.0, "_rank": 0.6 * cs["total"] + 0.4 * s["score"]["total"]})
    ideas = pd.DataFrame(rows)
    trades = []
    if len(ideas):
        ideas = ideas.sort_values(["Acción", "_rank"], key=lambda c: c.map({"COMPRA TÁCTICA": 0, "TOMAR UTILIDAD 50%": 1, "VENDER": 1, "MANTENER": 2, "VIGILAR": 3, "DESCARTAR": 4}) if c.name == "Acción" else -c).reset_index(drop=True)
        for r in ideas[ideas["En cartera caza"]].to_dict("records"):
            if r["Acción"] in ("VENDER", "TOMAR UTILIDAD 50%"):
                amt = -r["_valor"] if r["Acción"] == "VENDER" else -r["_valor"] / 2
                trades.append({"Acción": r["Acción"], "Ticker": r["Ticker"], "Monto USD": amt, "Estado": r["Estado"], "Objetivo": r["Objetivo"], "Stop": r["Stop"], "Sustento": r["Sustento"]})
        active = int(((ideas["En cartera caza"]) & (ideas["Acción"] == "MANTENER")).sum())
        freed = -sum(t["Monto USD"] for t in trades)
        avail = budget - cur_val + freed
        slots = K.CAZA_MAX_POS - active
        unit = budget / K.CAZA_MAX_POS
        for r in ideas[(ideas["Acción"] == "COMPRA TÁCTICA") & (~ideas["En cartera caza"])].to_dict("records"):
            if budget <= 0 or slots <= 0 or avail < unit * 0.3:
                break
            amt = min(avail, unit * (1.25 if r["R/R"] >= 3 else 1.0), budget * K.CAZA_MAX_IDEA_PCT / 100)
            trades.append({"Acción": "COMPRA TÁCTICA", "Ticker": r["Ticker"], "Monto USD": amt,
                           "Estado": f"Catalizadores {r['Catalizadores']:.0f} · calidad {r['Calidad']:.0f} · R/R {r['R/R']:.1f}",
                           "Objetivo": r["Objetivo"], "Stop": r["Stop"],
                           "Sustento": r["Sustento"] + f". Objetivo según {r['Fuente objetivo']}; horizonte 1–6 meses; salida: stop, objetivo (vender 50%), deterioro del catalizador o {K.CAZA_TIME_STOP_DAYS} días sin avance."})
            avail -= amt; slots -= 1
    trades = pd.DataFrame(trades, columns=["Acción", "Ticker", "Monto USD", "Estado", "Objetivo", "Stop", "Sustento"])
    # Retorno esperado del sleeve (supuestos explícitos)
    buys = trades[trades["Acción"] == "COMPRA TÁCTICA"] if len(trades) else trades
    invested = (float(buys["Monto USD"].sum()) if len(buys) else 0.0) + float(ideas.loc[ideas["Acción"] == "MANTENER", "_valor"].sum() if len(ideas) else 0)
    sel = ideas[ideas["Ticker"].isin(list(buys["Ticker"]) if len(buys) else []) | (ideas["Acción"] == "MANTENER")] if len(ideas) else ideas
    def er_at(hit):
        if not len(sel):
            return K.EXP_RETURN["liq"]
        per = float(np.mean([hit * p - (1 - hit) * abs(sd) for p, sd in zip(sel["Potencial"], sel["Riesgo al stop"])]))
        ann = min(0.30, max(-0.10, per * K.CAZA_TRADES_PER_YEAR)) * 100
        dep = min(1.0, invested / budget) if budget else 0
        return dep * ann + (1 - dep) * K.EXP_RETURN["liq"]
    cm = {"budget": budget, "current": cur_val, "invested": invested, "er": er_at(K.CAZA_HIT_RATE), "er_low": er_at(0.35),
          "n_buy": int(len(buys)), "n_exit": int(len(trades) - len(buys)) if len(trades) else 0}
    return ideas.drop(columns=["_valor", "_rank"]) if len(ideas) else ideas, trades, cm, cats


def _p(x):
    return "N/D" if x is None else f"{x*100:+.1f}%"


def _stock_reason(s, act):
    v, sc, sg = s["val"], s["score"], s["signal"]
    base = (f"{s['ticker']} · {sg['category']} (score {sc['total']:.0f}/100). Valor intrínseco {v['iv']:.2f} vs precio {s['tech']['price']:.2f} "
            f"(margen {v['mos']*100:.0f}%; método {v['method']}). " if v["iv"] else f"{s['ticker']} · {sg['category']} (score {sc['total']:.0f}). ")
    if act in ("ENTRA", "AUMENTA"):
        best = sorted([(k, x) for k, x in sc["parts"].items() if x is not None], key=lambda kx: -kx[1])[:2]
        return base + "Fortalezas: " + ", ".join(f"{k} {x:.0f}" for k, x in best) + f". {sg['timing']}. Invalidación: score < {K.SCORE_DETERIORATION} o precio > {sg['exit']:.2f}." if sg["exit"] else base
    return base + "Motivo: " + "; ".join(sg["why"]) + "."


def build_memo(profile, regime, tilts, trades, triggers, metrics, mode, cm=None, ctr=None) -> str:
    a, b = metrics["after"], metrics["before"]
    L = [f"MEMO AL COMITÉ · {date.today().isoformat()} · Perfil {profile}" + (" · DATOS SIMULADOS (DEMO)" if mode == "demo" else "")]
    L.append(f"Régimen: S&P {'sobre' if regime['spx_above200'] else 'bajo'} su MM200; VIX {regime['vix']:.1f}; Fed {'con sesgo alcista' if regime['fed_hawkish'] else 'neutral'}. "
             f"Sleeve apalancado: {'habilitado' if regime['leverage_ok'] else 'NO habilitado'}." if regime.get("vix") is not None else "Régimen: datos incompletos.")
    if tilts:
        L.append("Inclinaciones tácticas: " + " | ".join(t for _, t in tilts.values()) + ".")
    else:
        L.append("Sin inclinaciones tácticas: señales mixtas, se mantiene la asignación estratégica.")
    if len(trades):
        ins = trades[trades["Acción"] == "ENTRA"]["Ticker"].tolist(); outs = trades[trades["Acción"] == "SALE"]["Ticker"].tolist()
        L.append(f"Cambios propuestos: {len(trades)} órdenes. Entran: {', '.join(ins) or '—'}. Salen: {', '.join(outs) or '—'}. "
                 f"Rotación: USD {metrics['turnover']:,.0f}; costo estimado USD {metrics['est_cost']:,.0f}; impuesto estimado sobre ganancias realizadas USD {metrics.get('est_tax', 0):,.0f} (estimación, validar con asesor tributario).")
    else:
        L.append("No se proponen cambios: mantener también es una decisión.")
    if b:
        L.append(f"Impacto: renta variable {b['equity']:.0f}% → {a['equity']:.0f}%; retorno esperado {b['exp_return']:.1f}% → {a['exp_return']:.1f}%; "
                 f"crisis de RV {b['stress']['Crisis de renta variable']:.1f}% → {a['stress']['Crisis de renta variable']:.1f}%.")
    else:
        L.append(f"Portafolio objetivo: renta variable {a['equity']:.0f}%, retorno esperado {a['exp_return']:.1f}% anual (estimación propia), "
                 f"caída estimada en una crisis de RV {a['stress']['Crisis de renta variable']:.1f}%.")
    if metrics.get("sat_er") is not None:
        L.append(f"Satélite: retorno esperado {metrics['sat_er']:.1f}% (CAGR modelado de las acciones elegidas × {K.SAT_RETURN_HAIRCUT}).")
    if cm and cm["budget"] > 0:
        buys = ", ".join(ctr[ctr["Acción"] == "COMPRA TÁCTICA"]["Ticker"]) if ctr is not None and len(ctr) else ""
        L.append(f"Caza de oportunidades (capital adicional USD {cm['budget']:,.0f}): {cm['n_buy']} compras tácticas{(' (' + buys + ')') if buys else ''}, {cm['n_exit']} salidas. "
                 f"Retorno esperado del sleeve {cm['er']:.1f}% con acierto de {K.CAZA_HIT_RATE*100:.0f}% ({cm['er_low']:.1f}% si el acierto es 35%). "
                 f"Retorno esperado total (core + caza): {metrics['total_er']:.1f}% (rango {metrics['total_er_low']:.1f}%–{metrics['total_er']:.1f}%).")
    L.append("Gatillos: " + " ".join(triggers[:10]) if triggers else "Gatillos: ninguno.")
    L.append("Todas las órdenes requieren tu aprobación. Las señales se basan en datos de Yahoo Finance (fuente secundaria): verifica las cifras clave en los reportes oficiales antes de ejecutar.")
    return "\n\n".join(L)
