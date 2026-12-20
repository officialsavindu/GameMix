@echo off
cd /d "%~dp0"
call .venv\Scripts\activate.bat
echo === All audio sessions ===
python tools\spotify_volume_poc.py list
echo.
echo === Spotify-only volume verify (Spotify must be playing) ===
python tools\spotify_volume_poc.py verify
pause
