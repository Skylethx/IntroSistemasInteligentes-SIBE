@echo off
cd /d "%~dp0"
if not exist .venv (
  py -3 -m venv .venv 2>nul || python -m venv .venv
)
call .venv\Scripts\activate.bat
if exist wheels (
  pip install --no-index --find-links wheels -r requirements-demo.txt
) else (
  pip install -r requirements-demo.txt
)
start "" http://localhost:8501
streamlit run app\streamlit_app.py --server.headless true --browser.gatherUsageStats false
