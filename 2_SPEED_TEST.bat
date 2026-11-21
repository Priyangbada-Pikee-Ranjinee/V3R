@echo off
title V3R speed test
cd /d "%~dp0"
if "%~1"=="" (
    echo Drag a video file onto this .bat file to test.
    pause & exit /b 1
)
set PY=%~dp0.venv-v3r\Scripts\python.exe
if not exist "%PY%" (
    echo [X] Run 1_SETUP.bat first.
    pause & exit /b 1
)
echo Testing Deja View on the GPU, then on the CPU. The first run downloads the model (~0.5 GB).
echo Results are also saved to speed_test_results.txt
echo. > speed_test_results.txt
echo ---- GPU (directml) ---- >> speed_test_results.txt
"%PY%" -m recon_server --selftest "%~1" --device directml --image-size 336 --steps 6 --frames 4 >> speed_test_results.txt 2>&1
echo ---- CPU ---- >> speed_test_results.txt
"%PY%" -m recon_server --selftest "%~1" --device cpu --image-size 336 --steps 6 --frames 4 >> speed_test_results.txt 2>&1
type speed_test_results.txt | findstr /i "selftest error"
echo.
echo [OK] Done. Send speed_test_results.txt (or the lines above) to Claude.
start "" notepad speed_test_results.txt
pause
