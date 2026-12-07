@echo off
rem Abre a mesa na interface grafica (chat + ficha ao vivo), continuando a conversa atual.
rem Nao procura atualizacao: para isso (e para o dia a dia) use o Iniciar.bat, o atalho "Vampiro - A Mascara".
cd /d "%~dp0"
py -3.12 ferramentas\interface.py
