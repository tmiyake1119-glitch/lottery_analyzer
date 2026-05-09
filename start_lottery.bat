@echo off
cd /d "%~dp0"

echo ============================================================
echo  Lottery Analyzer - Starting...
echo ============================================================

:: activate venv if exists
if exist "venv\Scripts\activate.bat" (
    echo [INFO] Activating virtual environment...
    call venv\Scripts\activate.bat
) else (
    echo [INFO] No venv found - using system Python
)

:: check Python
python --version > nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found. Please install Python.
    pause
    exit /b 1
)

:: check Streamlit
python -m streamlit --version > nul 2>&1
if errorlevel 1 (
    echo [ERROR] Streamlit not found. Run: pip install streamlit
    pause
    exit /b 1
)

:: kill existing process on port 8501
echo [INFO] Checking port 8501...
for /f "tokens=5" %%p in ('netstat -ano 2^>nul ^| findstr ":8501 "') do (
    taskkill /PID %%p /F > nul 2>&1
)

:: start Streamlit in a new window
echo [INFO] Starting Streamlit...
start "Lottery Analyzer" python -m streamlit run ui/app.py --server.port 8501 --server.headless true

:: wait until ready (max 15 sec)
set count=0
:wait_loop
timeout /t 1 /nobreak > nul
set /a count+=1
python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/healthz', timeout=1)" > nul 2>&1
if not errorlevel 1 goto open_browser
if %count% geq 15 (
    echo [ERROR] Startup timed out. Check the "Lottery Analyzer" window for errors.
    pause
    exit /b 1
)
goto wait_loop

:open_browser
echo [OK] Ready - opening browser...
start "" "http://localhost:8501"
echo ============================================================
echo  Browser opened: http://localhost:8501
echo  Close the "Lottery Analyzer" window to stop Streamlit.
echo ============================================================
