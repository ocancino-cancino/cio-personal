@echo off
chcp 65001 >nul
title CIO Personal
cd /d "%~dp0"
echo ============================================
echo   CIO Personal - inicio
echo ============================================

if not exist "app.py" (
  echo [ERROR] No encuentro app.py en esta carpeta.
  echo Probablemente abriste el archivo desde DENTRO del .zip.
  echo Solucion: clic derecho en CIO_Personal.zip ^> "Extraer todo", entra a la carpeta extraida y vuelve a ejecutar este archivo.
  pause & exit /b 1
)

rem --- Buscar Python real (evita el acceso directo de Microsoft Store) ---
set "PY="
py -3 --version >nul 2>&1 && set "PY=py -3"
if not defined PY (python --version >nul 2>&1 && set "PY=python")
if not defined PY (
  echo [ERROR] Python no esta instalado o no esta en el PATH.
  echo Instala Python 3.12 desde python.org y marca "Add Python to PATH" al instalar.
  start https://www.python.org/downloads/release/python-3128/
  pause & exit /b 1
)
for /f "tokens=2" %%v in ('%PY% --version 2^>^&1') do set "PYVER=%%v"
echo Python detectado: %PYVER%
%PY% -c "import sys; sys.exit(0 if (3,10)<=sys.version_info[:2]<=(3,13) else 1)"
if errorlevel 1 (
  echo [AVISO] Tu version de Python ^(%PYVER%^) puede no tener paquetes compatibles.
  echo Si la instalacion falla, instala Python 3.12 y vuelve a intentar.
)

rem --- Entorno virtual e instalacion (solo la primera vez) ---
if not exist ".venv\Scripts\python.exe" (
  echo Creando entorno virtual...
  %PY% -m venv .venv
  if errorlevel 1 ( echo [ERROR] No se pudo crear el entorno virtual. & pause & exit /b 1 )
)
if not exist ".venv\instalado.ok" (
  echo Instalando dependencias ^(5-10 minutos la primera vez^). El detalle queda en instalacion_log.txt
  ".venv\Scripts\python.exe" -m pip install --upgrade pip > instalacion_log.txt 2>&1
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt >> instalacion_log.txt 2>&1
  if errorlevel 1 (
    echo.
    echo [ERROR] Fallo la instalacion. Ultimas lineas del registro:
    powershell -NoProfile -Command "Get-Content instalacion_log.txt -Tail 25"
    echo.
    echo Envia el archivo instalacion_log.txt o una captura de esta ventana.
    pause & exit /b 1
  )
  echo ok > ".venv\instalado.ok"
)

rem --- Iniciar: abre el navegador cuando el servidor ya esta listo ---
echo Iniciando la app en http://localhost:8501  ^(no cierres esta ventana^)
start "" cmd /c "timeout /t 8 >nul & start http://localhost:8501"
".venv\Scripts\python.exe" -m streamlit run app.py --server.headless true --browser.gatherUsageStats false --server.port 8501
echo.
echo [La app se detuvo] Si hubo un error, aparece arriba. Envia una captura de esta ventana.
pause
