@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
echo Preparing environment and building Al_16606.exe ...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_deps.ps1" -Build %*
if errorlevel 1 (
  echo.
  echo [ERROR] Build failed. See messages above.
  pause
  exit /b 1
)
echo.
echo [OK] Build finished: %~dp0out\Al_16606.exe
pause
