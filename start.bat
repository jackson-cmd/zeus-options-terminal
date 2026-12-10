@echo off
REM ZEUS Terminal - one-click start (Windows)
cd /d "%~dp0"
set "ZEUS_FRESH="
if not exist .venv (
  echo Creating virtual environment...
  py -3 -m venv .venv || python -m venv .venv
  .venv\Scripts\python -m pip install --upgrade pip
  set "ZEUS_FRESH=1"
)
REM Install again whenever requirements.txt differs from the copy kept after the last good install,
REM so a git pull that adds or raises a requirement takes effect on the next start.
fc /b requirements.txt .venv\zeus-requirements.txt >nul 2>&1
if errorlevel 1 call :install
if errorlevel 1 exit /b 1
set ZEUS_PYTHON=%cd%\.venv\Scripts\python.exe
set "OPEN_PORT=%PORT%"
if "%OPEN_PORT%"=="" for /f "usebackq delims=" %%p in (`.venv\Scripts\python -c "import sys; sys.path.insert(0, 'zeus'); import zeus_config as c; print(c.get('port') or 8765)"`) do set "OPEN_PORT=%%p"
if "%OPEN_PORT%"=="" set "OPEN_PORT=8765"
start "" /min powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 5; Start-Process 'http://localhost:%OPEN_PORT%/'"
.venv\Scripts\python zeus\options_analyzer\optionstrat_server.py
exit /b %errorlevel%

:install
if defined ZEUS_FRESH (
  echo Installing requirements, the first run takes a minute...
) else (
  echo requirements.txt changed, installing the new requirements...
)
.venv\Scripts\python -m pip install -r requirements.txt
if not errorlevel 1 (
  copy /y requirements.txt .venv\zeus-requirements.txt >nul
  exit /b 0
)
if defined ZEUS_FRESH (
  echo Could not install the requirements. Fix the error above and run start.bat again.
  exit /b 1
)
echo Could not install the new requirements. Starting with the installed ones; the next start tries again.
exit /b 0
