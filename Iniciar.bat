@echo off
rem Atalho principal da mesa: procura atualizacao no GitHub e abre a interface (chat + ficha ao vivo).
rem Feche esta janela para encerrar a mesa.
title Vampiro: A Mascara
cd /d "%~dp0"
set "PATH=%USERPROFILE%\.local\bin;%LOCALAPPDATA%\Programs\Python\Launcher;%LOCALAPPDATA%\Programs\Git\cmd;%PATH%"
echo.
echo   VAMPIRO: A MASCARA
echo.
py -3.12 ferramentas\atualizar.py
py -3.12 ferramentas\interface.py
if errorlevel 1 pause
