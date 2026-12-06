@echo off
rem Abre a mesa em GRUPO: os amigos entram pelo navegador (link + senha) e jogam por rodadas.
rem O link publico vem do Cloudflare (cloudflared). Para instalar: winget install Cloudflare.cloudflared
cd /d "%~dp0"
set "PATH=%USERPROFILE%\.local\bin;%LOCALAPPDATA%\Programs\Python\Launcher;%PATH%"
py -3.12 ferramentas\interface.py --grupo %*
pause
