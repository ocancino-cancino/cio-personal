"""
Ejecución automática (para programar diaria o semanalmente):
    python run.py --perfil moderado            # datos en vivo
    python run.py --perfil agresivo --aporte 5000
    python run.py --demo                       # datos simulados, sin internet
    python run.py --rentabilidad               # solo la rentabilidad real (TWR, TIR) vs S&P 500
Genera un reporte en reports/ con alertas, rebalanceo y sustento. Envía email si configuras SMTP (ver README).
"""
import argparse, os, smtplib
from email.mime.text import MIMEText
import pandas as pd
from cio_app import engine, store, ai, service


def to_markdown(r) -> str:
    L = [f"# Reporte CIO · {r.asof} · perfil {r.profile}" + (" · DEMO (datos simulados)" if r.mode == "demo" else ""), ""]
    L += ["## Estado del rebalanceo", ("**REBALANCEO REQUERIDO**" if r.rebalance_needed else "Sin rebalanceo requerido."), ""]
    L += [f"- {t}" for t in r.triggers] + [""]
    L += ["## Memo al comité", r.memo, ""]
    if len(r.trades):
        L += ["## Órdenes propuestas (requieren tu aprobación)", "", "| Acción | Ticker | Clase | Monto USD | Peso actual | Objetivo | Sustento |", "|---|---|---|---:|---:|---:|---|"]
        for t in r.trades.to_dict("records"):
            L.append(f"| {t['Acción']} | {t['Ticker']} | {t['Clase']} | {t['Monto USD']:,.0f} | {t['Peso actual %']:.1f}% | {t['Peso objetivo %']:.1f}% | {t['Sustento']} |")
        L.append("")
    if len(r.alerts):
        L += ["## Alertas de acciones", "", "| Ticker | Precio | Valor intrínseco | Score | Categoría | Acción | Entrada ≤ | Venta ≥ |", "|---|---:|---:|---:|---|---|---:|---:|"]
        f2 = lambda x: f"{x:.2f}" if x is not None and pd.notna(x) else "N/D"
        for a in r.alerts.to_dict("records"):
            L.append(f"| {a['Ticker']} | {f2(a['Precio'])} | {f2(a['Valor intrínseco'])} | {a['Score']:.0f} | {a['Categoría']} | {a['Acción']} | {f2(a['Entrada ≤'])} | {f2(a['Venta ≥'])} |")
    if len(r.caza_trades):
        L += ["", "## Caza de oportunidades (capital adicional)", "", "| Acción | Ticker | Monto USD | Objetivo | Stop | Sustento |", "|---|---|---:|---:|---:|---|"]
        for t in r.caza_trades.to_dict("records"):
            L.append(f"| {t['Acción']} | {t['Ticker']} | {t['Monto USD']:,.0f} | {t['Objetivo']:.2f} | {t['Stop']:.2f} | {t['Sustento']} |")
    if r.metrics.get("est_tax"):
        L += ["", f"Impuesto estimado sobre ganancias realizadas de las ventas propuestas: USD {r.metrics['est_tax']:,.0f} (estimación; validar con asesor)."]
    if r.errors:
        L += ["", "## Avisos de datos", *[f"- {e}" for e in r.errors[:30]]]
    return "\n".join(L)


def performance_markdown(mode: str, base: str = "USD") -> str:
    p = service.performance(mode, base, as_json=False)
    if not p.get("ok"):
        return ""
    pct = lambda x: "N/D" if x is None else f"{x*100:+.1f}%"
    return "\n".join(["", f"## Rentabilidad real ({base}, desde {p['start']})",
                      f"- Valor actual: {base} {p['value']:,.0f} · aportes netos {base} {p['net_contrib']:,.0f} · ganancia {base} {p['gain']:+,.0f}",
                      f"- TWR {pct(p['twr'])} (anual {pct(p['twr_ann'])}) · TIR {pct(p['irr'])}",
                      f"- S&P 500 con los mismos aportes: {base} {p['bench_value']:,.0f} (TWR {pct(p['bench_twr'])}, TIR {pct(p['bench_irr'])})"])


def send_email(subject: str, body: str):
    host, to = os.environ.get("SMTP_HOST"), os.environ.get("ALERT_TO")
    if not (host and to):
        return False
    msg = MIMEText(body, "plain", "utf-8"); msg["Subject"] = subject; msg["From"] = os.environ.get("SMTP_USER", to); msg["To"] = to
    with smtplib.SMTP(host, int(os.environ.get("SMTP_PORT", 587))) as s:
        s.starttls(); s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"]); s.send_message(msg)
    return True


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--perfil", default=store.get_setting("perfil", "moderado"), choices=["conservador", "moderado", "agresivo", "maximo"])
    ap.add_argument("--caza", type=float, default=None, help="capital para caza de oportunidades (USD); por defecto, % del perfil")
    ap.add_argument("--aporte", type=float, default=0.0)
    ap.add_argument("--capital", type=float, default=store.get_setting("capital", 100000.0))
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--backtest", action="store_true", help="corre el backtest de la Estrategia Alpha vs S&P 500")
    ap.add_argument("--pdf", action="store_true", help="genera además el informe PDF para cliente en reports/")
    ap.add_argument("--alertas", action="store_true", help="solo revisa las alertas de precio (rápido; ideal cada 15 minutos)")
    ap.add_argument("--cliente", default="", help="nombre del cliente para el PDF")
    ap.add_argument("--rentabilidad", action="store_true", help="solo calcula la rentabilidad real desde las transacciones registradas")
    ap.add_argument("--moneda", default=store.get_setting("moneda", "USD"), choices=["USD", "CLP"], help="moneda de la rentabilidad")
    a = ap.parse_args()
    if a.rentabilidad:
        print(performance_markdown("demo" if a.demo else "live", a.moneda) or "Aún no hay transacciones registradas.")
        raise SystemExit(0)
    if a.alertas:
        from cio_app import watch
        _, fired = watch.check_alerts("demo" if a.demo else "live")
        if fired:
            sent = send_email(f"CIO: {len(fired)} alerta(s) de precio", "\n".join(fired))
            print("\n".join(fired) + ("\n(email enviado)" if sent else ""))
        else:
            print("Sin alertas activadas.")
        raise SystemExit(0)
    if a.backtest:
        b = engine.run_backtest("demo" if a.demo else "live")
        if not b.get("ok"):
            print(b.get("msg")); raise SystemExit(1)
        S, B = b["strategy"], b["bench"]
        print(f"Backtest {b['months']} meses · universo {b['universe']}{' · DEMO' if a.demo else ''}")
        print(f"Alpha:   CAGR {S['CAGR']*100:5.1f}% · vol {S['Volatilidad']*100:4.1f}% · máx. caída {S['Máx. caída']*100:5.1f}% · Sharpe {S['Sharpe']:.2f}")
        print(f"S&P 500: CAGR {B['CAGR']*100:5.1f}% · vol {B['Volatilidad']*100:4.1f}% · máx. caída {B['Máx. caída']*100:5.1f}% · Sharpe {B['Sharpe']:.2f}")
        print(f"Exceso CAGR {b['excess_cagr']*100:+.1f} pp · meses ganando {b['hit_months']*100:.0f}% · peor 12m relativo {b['worst_12m_rel']*100:+.0f} pp")
        raise SystemExit(0)
    r = engine.run(a.perfil, store.load_holdings(), a.aporte, "demo" if a.demo else "live", a.capital, a.caza)
    md = to_markdown(r)
    try:
        md += performance_markdown(r.mode, a.moneda)
    except Exception as e:  # la rentabilidad es un extra: no debe impedir el reporte
        md += f"\n\n(Rentabilidad no disponible: {e})"
    if ai.available() and len(r.trades):
        try:
            md += "\n\n## Análisis de Claude\n" + ai.committee_memo(r)
        except Exception as e:
            md += f"\n\n(Claude no disponible: {e})"
    path = os.path.join(store.REPORTS, f"reporte_{r.asof}_{a.perfil}{'_demo' if a.demo else ''}.md")
    open(path, "w", encoding="utf-8").write(md)
    store.record_alerts(r.alerts, r.mode)
    if a.pdf:
        from cio_app import report_pdf, macro
        pdf_path = path.replace(".md", ".pdf")
        open(pdf_path, "wb").write(report_pdf.build(r, a.cliente, [macro.analyze("cobre", r.mode), macro.analyze("usdclp", r.mode)]))
        print(f"PDF: {pdf_path}")
    n_buy = (int((r.alerts["Acción"].str.startswith("COMPRAR")).sum()) if len(r.alerts) else 0) + r.caza_metrics.get("n_buy", 0)
    n_sell = int((r.alerts["Acción"].str.startswith("VENDER")).sum()) if len(r.alerts) else 0
    subj = f"CIO {r.asof}: {'REBALANCEO REQUERIDO · ' if r.rebalance_needed else ''}{n_buy} compras, {n_sell} ventas"
    sent = send_email(subj, md)
    print(subj); print(f"Reporte: {path}" + (" · email enviado" if sent else ""))
