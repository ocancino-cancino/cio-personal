@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Generando diagnostico.txt ...
(
  echo === Carpeta ===
  cd
  dir /b
  echo === Python ===
  py -3 --version
  python --version
  where python
  echo === Entorno ===
  if exist ".venv\Scripts\python.exe" (".venv\Scripts\python.exe" -c "import sys;print(sys.version)" & ".venv\Scripts\python.exe" -c "import streamlit, yfinance, pandas, plotly; print('paquetes OK', streamlit.__version__, yfinance.__version__)") else (echo sin .venv)
  echo === Ultimas lineas de instalacion_log.txt ===
  if exist instalacion_log.txt powershell -NoProfile -Command "Get-Content instalacion_log.txt -Tail 40"
) > diagnostico.txt 2>&1
type diagnostico.txt
echo.
echo Listo: envia el archivo diagnostico.txt
pause
