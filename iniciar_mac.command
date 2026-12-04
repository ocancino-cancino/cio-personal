#!/bin/bash
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  echo "Creando entorno por primera vez..."
  python3 -m venv .venv
  source .venv/bin/activate
  pip install -r requirements.txt
else
  source .venv/bin/activate
fi
(sleep 8 && open http://localhost:8501) &
streamlit run app.py --server.headless true --browser.gatherUsageStats false
