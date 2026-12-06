@echo off
rem Abre o Claude Code nesta pasta para entrar na sua conta (so precisa uma vez).
title Entrar no Claude
cd /d "%~dp0"
set "PATH=%USERPROFILE%\.local\bin;%LOCALAPPDATA%\Programs\Python\Launcher;%LOCALAPPDATA%\Programs\Git\cmd;%PATH%"
echo.
echo   ENTRAR NA CONTA DO CLAUDE (so precisa fazer uma vez)
echo.
echo   1. Escolha o tema e entre com a sua conta do Claude (abre o navegador).
echo   2. Quando ele perguntar se confia nesta pasta, responda que sim.
echo   3. Quando aparecer a caixa de texto do Claude, digite  /exit  e aperte Enter.
echo   Depois e so abrir a mesa pelo atalho "Vampiro - A Mascara".
echo.
pause
claude
pause
