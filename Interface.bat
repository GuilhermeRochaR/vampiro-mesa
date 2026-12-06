@echo off
rem Abre a mesa na interface grafica (chat + ficha ao vivo), continuando a conversa atual.
rem Para escolher/comecar campanha pelo menu, use o Jogar.bat (ele tambem oferece a interface).
cd /d "%~dp0"
py -3.12 ferramentas\interface.py
