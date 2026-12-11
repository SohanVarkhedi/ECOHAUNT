@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

set "VENV_PY=.venv\Scripts\python.exe"
set "PORT=8000"

echo ============================================================
echo   ECOHAUNT - Offline Demo Launcher
echo ============================================================

if not exist "%VENV_PY%" (
    echo [1/7] Creating virtual environment .venv...
    set "BASE_PY=python"
    if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
        set "BASE_PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    )
    "!BASE_PY!" -m venv .venv
    if errorlevel 1 (
        echo ERROR: Failed to create .venv. Make sure Python 3.12+ is on PATH.
        exit /b 1
    )
    if exist "wheels\" (
        echo [1/7] Installing dependencies offline from wheels\...
        "%VENV_PY%" -m pip install --no-index --find-links wheels -r requirements.txt
    ) else (
        echo [1/7] wheels\ not found; installing from requirements.txt...
        "%VENV_PY%" -m pip install -r requirements.txt
    )
    if errorlevel 1 (
        echo ERROR: Dependency installation failed.
        exit /b 1
    )
) else (
    echo [1/7] .venv ready.
)

if not exist "data_engine\out\greencampus.db" (
    echo [2/7] Building school database ^(data_engine\out\greencampus.db^)...
    "%VENV_PY%" -m data_engine.build
    if errorlevel 1 exit /b 1
) else (
    echo [2/7] Database ready.
)

if not exist "data_engine\out\models\model_card.json" (
    echo [3/7] Training detector models...
    "%VENV_PY%" -m data_engine.models.train
    if errorlevel 1 exit /b 1
) else (
    echo [3/7] Trained models ready.
)

if not exist "data_engine\out\scorecard.json" (
    echo [4/7] Running detector evaluation...
    "%VENV_PY%" -m data_engine.analytics.evaluate
    if errorlevel 1 exit /b 1
) else (
    echo [4/7] Evaluation scorecard ready.
)

if not exist "data_engine\out\montecarlo.json" (
    echo [5/7] Running Monte Carlo simulation...
    "%VENV_PY%" -m data_engine.analytics.montecarlo
    if errorlevel 1 exit /b 1
) else (
    echo [5/7] Monte Carlo outputs ready.
)

if not exist "data_engine\out\forecast.json" (
    echo [6/7] Generating 24h forecast ^(data_engine\out\forecast.json^)...
    "%VENV_PY%" -m data_engine.analytics.forecast
    if errorlevel 1 exit /b 1
) else (
    echo [6/7] Forecast ready.
)

if not exist "data_engine\out\rl.json" (
    echo [7/7] Copying pre-trained RL ghost warden artifacts...
    "%VENV_PY%" -m data_engine.analytics.rl_agent --from-artifacts
    if errorlevel 1 exit /b 1
) else (
    echo [7/7] RL ghost warden ready.
)

echo.
echo Starting ECOHAUNT dashboard on http://localhost:%PORT%/
if not defined ECOHAUNT_NO_BROWSER (
    start "" /b cmd /c "timeout /t 2 /nobreak >nul && start http://localhost:%PORT%/"
)
"%VENV_PY%" -m uvicorn backend.app.main:app --host 0.0.0.0 --port %PORT%
