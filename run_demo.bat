@echo off
cd /d "%~dp0"
call .venv\Scripts\activate.bat
echo Demo mode: simulated Spotify + a simulated friend talking every 10 seconds.
python main.py --demo
