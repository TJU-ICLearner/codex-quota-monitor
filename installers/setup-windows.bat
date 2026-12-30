@echo off
setlocal
chcp 65001 >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup-windows.ps1" %*
set "SETUP_RESULT=%ERRORLEVEL%"
if "%~1"=="" pause
exit /b %SETUP_RESULT%
