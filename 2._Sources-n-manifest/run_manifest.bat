@echo off
cd /d "%~dp0"

python generate_manifest.py

echo.
echo Manifest generation complete.
pause
