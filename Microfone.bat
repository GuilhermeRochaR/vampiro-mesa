@echo off
rem Abre o microfone da mesa (aperte F9 para falar) e deixa o servidor de voz carregado.
rem Feche a janelinha do microfone para encerrar. O servidor de voz: py -3.12 ferramentas\falar.py --desligar
cd /d "%~dp0"
py -3.12 ferramentas\falar.py --abrir >nul
start "" pyw -3.12 ferramentas\microfone.py %*
