from streamlit.testing.v1 import AppTest
at = AppTest.from_file("../app.py", default_timeout=300)
at.run()
at.sidebar.radio[0].set_value("Demo (simulados)").run()
print("exc:", [e.value for e in at.exception])
print("metrics:", [(m.label, m.value) for m in at.metric][:8])
for p in ["agresivo", "maximo", "conservador"]:
    at.sidebar.selectbox[0].set_value(p).run(); print("exc", p, [e.value for e in at.exception])
at.sidebar.toggle[0].set_value(False).run(); print("exc caza manual:", [e.value for e in at.exception])
at.text_input[0].set_value("ZZZZ").run(); print("exc ficha:", [e.value for e in at.exception])
at.tabs[7].button[0].click().run(); print("exc backtest:", [e.value for e in at.exception]); print("bt metrics:", [(m.label,m.value) for m in at.metric if 'CAGR' in m.label])
at.tabs[2].button[0].click().run(); print("exc screen:", [e.value for e in at.exception]); print("screen metrics:", [(m.label,m.value) for m in at.metric if 'venta' in m.label.lower() or 'comprar' in m.label.lower()])
print("analisis metrics:", [(m.label,m.value) for m in at.metric if m.label in ("Técnico","Valor justo (modelo)","Soporte")])
for k in ["usdclp","oro","litio","ipsa"]:
    at.selectbox(key=None) if False else None
btn=[b for b in at.button if b.label=="Generar informe PDF"][0]; btn.click().run()
print("exc pdf:", [e.value for e in at.exception], "pdf bytes:", len(at.session_state["pdf"]) if "pdf" in at.session_state else 0)
