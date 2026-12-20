@echo off
cd /d "%~dp0"
py server_log_reader.py
if errorlevel 1 pause
