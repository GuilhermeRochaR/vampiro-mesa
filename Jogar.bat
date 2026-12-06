@echo off
rem Abre a mesa: escolha continuar ou começar uma campanha; abre voz, microfone e o Narrador.
cd /d "%~dp0"
set "PATH=%USERPROFILE%\.local\bin;%LOCALAPPDATA%\Programs\Python\Launcher;%LOCALAPPDATA%\Programs\Git\cmd;%PATH%"
py -3.12 ferramentas\atualizar.py
where wt >nul 2>nul
if %errorlevel%==0 (
  start "" wt -d "%~dp0." --title "Vampiro: A Mascara" py -3.12 ferramentas\mesa.py
  exit /b
)
py -3.12 ferramentas\mesa.py
