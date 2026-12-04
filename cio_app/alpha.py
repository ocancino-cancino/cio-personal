"""
Estrategia Alpha: cartera concentrada (20 acciones, equiponderada, 100% renta variable) con
rebalanceo mensual por ranking multifactor. Es el mismo tipo de estrategia que ProPicks o Alpha Picks:
la ventaja viene de concentrarse en los factores con evidencia académica (momentum, revisiones,
calidad, valor, crecimiento), no de una "IA mágica".

Incluye un backtest HONESTO con precios (momentum + baja volatilidad + cercanía al máximo de 52 semanas),
con costos, contra el S&P 500. Limitaciones explícitas: sesgo de supervivencia (universo actual) y
sin fundamentales históricos punto-en-el-tiempo (los factores fundamentales no se pueden backtestear con yfinance).
"""
from __future__ import annotations
import numpy as np
import pandas as pd

ALPHA_N = 20
ALPHA_BUFFER = 40            # una acción ya en cartera se mantiene mientras su ranking sea ≤ 40 (menos rotación)
ALPHA_MIN_MCAP = 2e9
FACTOR_W = {"Momentum": 25, "Revisiones": 20, "Calidad": 20, "Valor": 20, "Crecimiento": 15}
COST = 0.0010                # costo por lado (10 pb)


def _pct(s: pd.Series) -> pd.Series:
    return s.rank(pct=True) * 100


def rank_universe(stocks: list, catalysts: dict) -> pd.DataFrame:
    rows = []
    for s in stocks:
        info, t, sc = s["info"], s["tech"], s["score"]["parts"]
        mc = info.get("marketCap") or 0
        cs = catalysts.get(s["ticker"])
        q = [x for x in (sc.get("Ventajas competitivas*"), sc.get("Calidad financiera"), sc.get("Flujo de caja")) if x is not None]
        rows.append({"Ticker": s["ticker"], "Empresa": s["name"], "Sector": s["sector"], "Precio": t["price"], "mcap": mc,
                     "mom": (t.get("mom12_1") or 0) + 0.5 * (t.get("ret3m") or 0), "near_high": t["off_high"],
                     "rev": (cs["parts"].get("Revisiones de estimaciones") if cs else None),
                     "qual": float(np.mean(q)) if q else None, "val": sc.get("Valoración"), "gro": sc.get("Crecimiento"),
                     "evitar": s["signal"]["category"] == "Evitar", "above200": t["above200"], "score": s["score"]["total"],
                     "cagr": s["val"].get("cagr3y")})
    df = pd.DataFrame(rows)
    if not len(df):
        return df
    df = df[(df["mcap"] >= ALPHA_MIN_MCAP) | (df["mcap"] == 0)]
    f = pd.DataFrame(index=df.index)
    f["Momentum"] = (_pct(df["mom"]) * 0.7 + _pct(df["near_high"]) * 0.3)
    f["Revisiones"] = _pct(df["rev"].fillna(df["rev"].median() if df["rev"].notna().any() else 50))
    f["Calidad"] = _pct(df["qual"].fillna(50))
    f["Valor"] = _pct(df["val"].fillna(50))
    f["Crecimiento"] = _pct(df["gro"].fillna(50))
    df = pd.concat([df, f], axis=1)
    df["Score Alpha"] = sum(df[k] * w for k, w in FACTOR_W.items()) / sum(FACTOR_W.values())
    df.loc[df["evitar"], "Score Alpha"] -= 25          # castigo: el análisis fundamental la rechaza
    df = df.sort_values("Score Alpha", ascending=False).reset_index(drop=True)
    df.insert(0, "Rank", range(1, len(df) + 1))
    return df


def _why(r) -> str:
    top = sorted(FACTOR_W, key=lambda k: -r[k])[:2]
    weak = [k for k in FACTOR_W if r[k] < 30]
    txt = f"Rank {int(r['Rank'])} · score alpha {r['Score Alpha']:.0f}. Destaca en {top[0]} (percentil {r[top[0]]:.0f}) y {top[1]} ({r[top[1]]:.0f})"
    if weak:
        txt += f"; débil en {', '.join(weak)}"
    return txt + "."


def select(ranked: pd.DataFrame, current: list[str]) -> dict:
    if not len(ranked):
        return {"picks": ranked, "enter": [], "exit": [], "keep": []}
    by = ranked.set_index("Ticker")
    keep = [t for t in current if t in by.index and by.loc[t, "Rank"] <= ALPHA_BUFFER and not by.loc[t, "evitar"]]
    picks = list(keep)
    for t in ranked["Ticker"]:
        if len(picks) >= ALPHA_N:
            break
        if t not in picks and not by.loc[t, "evitar"]:
            sec = by.loc[t, "Sector"]
            if sum(1 for p in picks if by.loc[p, "Sector"] == sec) >= 6:   # máximo 6 por sector (30%)
                continue
            picks.append(t)
    out = ranked[ranked["Ticker"].isin(picks)].copy()
    out["Peso %"] = 100 / max(1, len(picks))
    out["Sustento"] = out.apply(_why, axis=1)
    enter = [{"Ticker": t, "Sustento": "ENTRA · " + _why(by.loc[t].to_dict() | {"Rank": by.loc[t, "Rank"]})} for t in picks if t not in current]
    exit_ = []
    for t in current:
        if t not in picks:
            if t in by.index:
                r = by.loc[t]
                reason = "el análisis fundamental la clasifica como Evitar" if r["evitar"] else f"cayó al rank {int(r['Rank'])} (> {ALPHA_BUFFER})"
                exit_.append({"Ticker": t, "Sustento": f"SALE · {reason}; score alpha {r['Score Alpha']:.0f}. Lo reemplaza una candidata mejor rankeada."})
            else:
                exit_.append({"Ticker": t, "Sustento": "SALE · sin datos o fuera del universo analizable."})
    return {"picks": out, "enter": enter, "exit": exit_, "keep": [t for t in picks if t in current]}


# ---------------------------------------------------------------------------
# Backtest (solo precios: momentum 12-1, baja volatilidad, cercanía al máximo 52s)
# ---------------------------------------------------------------------------
def backtest(hist: dict[str, pd.Series], bench: pd.Series, n: int = ALPHA_N, regime_filter: bool = True, start_years: int = 10) -> dict:
    px = pd.DataFrame(hist).sort_index().ffill()
    if bench is None or px.shape[1] < n + 5:
        return {"ok": False, "msg": "Datos insuficientes para el backtest."}
    me = px.resample("ME").last()
    b = bench.resample("ME").last().reindex(me.index).ffill()
    daily_vol = px.pct_change().rolling(126).std()
    vol_me = daily_vol.resample("ME").last()
    hi_me = px.rolling(252).max().resample("ME").last()
    b_ma200 = bench.rolling(200).mean().resample("ME").last().reindex(me.index)
    start = me.index[-1] - pd.DateOffset(years=start_years)
    dates = [d for d in me.index if d >= start]
    rets, brets, held, turns, exposure = [], [], [], [], []
    prev = set()
    for i in range(len(dates) - 1):
        d, nx = dates[i], dates[i + 1]
        loc = me.index.get_loc(d)
        if loc < 13:
            continue
        mom = me.iloc[loc - 1] / me.iloc[loc - 12] - 1                      # 12-1 meses
        sc = (mom.rank(pct=True) * 0.5 + (-vol_me.loc[d]).rank(pct=True) * 0.2 + (me.loc[d] / hi_me.loc[d]).rank(pct=True) * 0.3)
        valid = sc.dropna()
        valid = valid[me.loc[d, valid.index].notna() & me.loc[nx, valid.index].notna()]
        if len(valid) < n:
            continue
        ranked = valid.sort_values(ascending=False)
        keep = [t for t in prev if t in ranked.index[: n * 2]]
        pick = keep + [t for t in ranked.index if t not in keep][: n - len(keep)]
        r = (me.loc[nx, pick] / me.loc[d, pick] - 1).mean()
        risk_on = (not regime_filter) or (b.loc[d] >= b_ma200.loc[d] if pd.notna(b_ma200.loc[d]) else True)
        expo = 1.0 if risk_on else 0.3                                       # bajo MM200: 30% invertido, 70% en T-bills
        cash = 0.035 / 12
        turn = len(set(pick) ^ prev) / (2 * n) if prev else 1.0
        rets.append(expo * r + (1 - expo) * cash - turn * 2 * COST * expo)
        brets.append(b.loc[nx] / b.loc[d] - 1)
        held.append((nx, pick)); turns.append(turn); exposure.append(expo)
        prev = set(pick)
    if len(rets) < 12:
        return {"ok": False, "msg": "Historia insuficiente (se necesitan 2+ años de precios mensuales)."}
    idx = [h[0] for h in held]
    s, bs = pd.Series(rets, index=idx), pd.Series(brets, index=idx)

    def stats(x):
        eq = (1 + x).cumprod(); yrs = len(x) / 12
        cagr = eq.iloc[-1] ** (1 / yrs) - 1; vol = x.std() * np.sqrt(12)
        dd = (eq / eq.cummax() - 1).min()
        sharpe = (x.mean() * 12 - 0.03) / vol if vol else None
        return {"CAGR": cagr, "Volatilidad": vol, "Máx. caída": dd, "Sharpe": sharpe, "Total": eq.iloc[-1] - 1}
    st, bst = stats(s), stats(bs)
    roll = ((1 + s).rolling(12).apply(np.prod, raw=True) - (1 + bs).rolling(12).apply(np.prod, raw=True)).dropna()
    return {"ok": True, "strategy": st, "bench": bst, "excess_cagr": st["CAGR"] - bst["CAGR"], "hit_months": float((s > bs).mean()),
            "worst_12m_rel": float(roll.min()) if len(roll) else None, "best_12m_rel": float(roll.max()) if len(roll) else None,
            "turnover": float(np.mean(turns)), "avg_exposure": float(np.mean(exposure)),
            "curve": pd.DataFrame({"Estrategia Alpha": (1 + s).cumprod(), "S&P 500": (1 + bs).cumprod()}),
            "last_picks": held[-1][1], "months": len(s), "regime_filter": regime_filter}
