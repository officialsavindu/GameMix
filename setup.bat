@echo off
cd /d "%~dp0"
echo === GameMix setup ===
python --version || (echo Python not found. Install Python 3.12+ and tick "Add python.exe to PATH". & pause & exit /b 1)
if not exist .venv python -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt || (echo. & echo Package install failed - see the error above. & pause & exit /b 1)
echo.
echo Setup done. Next: run_tests.bat, then run_gamemix.bat
pause
