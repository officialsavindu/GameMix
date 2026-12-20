@echo off
cd /d "%~dp0"
call .venv\Scripts\activate.bat
pip install -r requirements-build.txt || (pause & exit /b 1)
pyinstaller --noconfirm gamemix.spec || (echo Build failed. & pause & exit /b 1)
echo.
echo Built: dist\GameMix\GameMix.exe
echo Copy the whole dist\GameMix folder wherever you like.
pause
