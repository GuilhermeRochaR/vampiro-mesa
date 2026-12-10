@echo off
rem Testa a mesa inteira numa copia descartavel (nao gasta o plano do Claude e nao mexe na sua campanha).
cd /d "%~dp0"
set "PATH=%USERPROFILE%\.local\bin;%LOCALAPPDATA%\Programs\Python\Launcher;%PATH%"
py -3.12 testes\rodar_testes.py
pause
