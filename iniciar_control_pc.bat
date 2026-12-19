@echo off
title Control para PC - Panel Host
cd /d "%~dp0"
echo Iniciando servidor Control para PC...
echo Se abrira el Panel Host en tu navegador automaticamente.
echo.
"pc-server\.venv\Scripts\python.exe" "pc-server\main.py"
pause
