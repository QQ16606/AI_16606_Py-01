@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
echo Installing pinned dependencies for Al_16606 ...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_deps.ps1" %*
if errorlevel 1 (
  echo.
  echo [ERROR] Dependency setup failed. See messages above.
  pause
  exit /b 1
)
echo.
echo [OK] Dependency setup finished.
pause
