@echo off
rem Liga o microfone da mesa (aperte F9 para falar) e deixa ele ligado nas proximas vezes.
rem Para desligar: engrenagem (configuracoes) da interface, ou: py -3.12 ferramentas\preferencias.py microfone off
cd /d "%~dp0"
py -3.12 ferramentas\preferencias.py microfone on
