#!/usr/bin/env bash
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
source .venv/bin/activate
if [ -d wheels ]; then pip install --no-index --find-links wheels -r requirements-demo.txt
else pip install -r requirements-demo.txt; fi
(sleep 4; xdg-open http://localhost:8501 2>/dev/null || open http://localhost:8501 2>/dev/null) &
streamlit run app/streamlit_app.py --server.headless true --browser.gatherUsageStats false
