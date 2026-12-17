@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv
  if errorlevel 1 exit /b 1
)
".venv\Scripts\python.exe" -c "import fastapi, uvicorn, python_multipart, PIL, minecraft_launcher_lib, requests, mistune, nh3, httpx2, psutil" >nul 2>nul
if errorlevel 1 ".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 exit /b 1
if not defined ATLAS_MODE set "ATLAS_MODE=standalone"
if "%ATLAS_MODE%"=="standalone" (
  ".venv\Scripts\python.exe" -m scripts.seed
  if errorlevel 1 exit /b 1
)
if not defined UVICORN_PORT set "UVICORN_PORT=18182"
".venv\Scripts\python.exe" -m uvicorn atlas.server:app --host 127.0.0.1
set "server_status=%errorlevel%"
if not "%server_status%"=="0" pause
exit /b %server_status%
