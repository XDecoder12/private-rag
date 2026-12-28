@echo off
setlocal
cd /d "%~dp0"
if exist "Private RAG.exe" (
  start "" "Private RAG.exe"
  exit /b 0
)
if not exist dashboard.crt goto incomplete
if not exist desktop.py goto incomplete
if not exist .venv\Scripts\python.exe (
  echo Preparing the dashboard for first use...
  py -3 -m venv .venv 2>nul || python -m venv .venv || goto pythonerror
)
.venv\Scripts\python.exe -c "import fastapi,httpx,uvicorn" 2>nul
if errorlevel 1 (
  echo Installing packages. Internet access is required on first use.
  .venv\Scripts\python.exe -m pip install -r requirements.txt || goto failed
)
.venv\Scripts\python.exe desktop.py
if errorlevel 1 goto failed
exit /b 0
:incomplete
echo Extract the entire client ZIP before starting the dashboard.
goto failed
:pythonerror
echo Install Python 3.11 or newer with Tcl/Tk, or use the standalone Windows app.
:failed
echo Setup failed. Please share the error above with the host.
pause
exit /b 1
