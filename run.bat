@echo off
REM Arranca la app web de DROPI MAX en http://127.0.0.1:8000
cd /d %~dp0
if not exist .venv python -m venv .venv
call .venv\Scripts\activate
pip install -q -r requirements.txt
python -m dropi_max.server
