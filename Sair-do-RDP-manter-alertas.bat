@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Manter-sessao-VPS.ps1"
if errorlevel 1 pause
