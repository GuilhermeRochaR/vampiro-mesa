#!/usr/bin/env python3
"""
Configuração da mesa depois da instalação (o instalador chama este script; dá para rodar de novo).

  1. Pacotes Python base (ferramentas/requisitos/base.txt)
  2. Arquivos do jogador (campanha em branco, vozes, regras da casa)
  3. Git for Windows (o Claude Code precisa dele no Windows)
  4. Claude Code (o Narrador)
  5. livro.txt a partir do livro.pdf, se faltar
  6. Modelos de IA local escolhidos (opcional)

Uso:
  py -3.12 ferramentas/configurar.py                       # tudo, sem modelos
  py -3.12 ferramentas/configurar.py --modelos kokoro,whisper
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import urllib.request

AQUI = pathlib.Path(__file__).resolve().parent
RAIZ = AQUI.parent
sys.path.insert(0, str(AQUI))
import atualizar  # noqa: E402

LOCAL = pathlib.Path(os.environ.get("LOCALAPPDATA", ""))
HOME = pathlib.Path.home()


def titulo(t):
    print("\n" + "-" * 60 + f"\n  {t}\n" + "-" * 60, flush=True)


def baixar(url, destino):
    req = urllib.request.Request(url, headers={"User-Agent": "vampiro-mesa-instalador"})
    with urllib.request.urlopen(req, timeout=60) as r, open(destino, "wb") as f:
        shutil.copyfileobj(r, f)


# ---------------------------------------------------------------- Git
def achar_git():
    exe = shutil.which("git")
    if exe:
        return exe
    for c in (LOCAL / "Programs/Git/cmd/git.exe", pathlib.Path(os.environ.get("ProgramFiles", "")) / "Git/cmd/git.exe"):
        if c.exists():
            return str(c)
    return None


def instalar_git():
    titulo("Git for Windows")
    if achar_git():
        print("  Já instalado.")
        return True
    print("  Baixando o Git for Windows…", flush=True)
    try:
        rel = json.loads(urllib.request.urlopen(urllib.request.Request(
            "https://api.github.com/repos/git-for-windows/git/releases/latest",
            headers={"User-Agent": "vampiro-mesa-instalador"}), timeout=30).read())
        url = next(a["browser_download_url"] for a in rel["assets"]
                   if a["name"].startswith("Git-") and a["name"].endswith("-64-bit.exe"))
        with tempfile.TemporaryDirectory() as tmp:
            exe = pathlib.Path(tmp) / "git-instalador.exe"
            baixar(url, exe)
            print("  Instalando (alguns minutos)…", flush=True)
            subprocess.run([str(exe), "/VERYSILENT", "/NORESTART", "/CURRENTUSER", "/SP-", "/SUPPRESSMSGBOXES"])
    except Exception as e:
        print(f"  Não consegui instalar o Git sozinho ({e}).\n"
              "  Instale você mesmo em https://git-scm.com/download/win e rode o instalador da mesa de novo.")
        return False
    ok = bool(achar_git())
    print("  Pronto." if ok else "  O Git não apareceu depois da instalação; veja https://git-scm.com/download/win")
    return ok


# ---------------------------------------------------------------- Claude Code
def achar_claude():
    exe = shutil.which("claude")
    if exe:
        return exe
    c = HOME / ".local/bin/claude.exe"
    return str(c) if c.exists() else None


def instalar_claude():
    titulo("Claude Code (o Narrador)")
    if achar_claude():
        print("  Já instalado.")
        return True
    print("  Instalando pelo instalador oficial (claude.ai/install.ps1)…", flush=True)
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                    "irm https://claude.ai/install.ps1 | iex"])
    ok = bool(achar_claude())
    print("  Pronto." if ok else "  Não deu certo. Veja https://docs.claude.com/claude-code e instale à mão.")
    return ok


# ---------------------------------------------------------------- resto
def pacotes_base():
    titulo("Pacotes Python")
    subprocess.call([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--progress-bar", "off",
                     "--upgrade", "pip"])
    r = subprocess.call([sys.executable, "-m", "pip", "install", "--disable-pip-version-check",
                         "--progress-bar", "off", "-r", str(atualizar.REQ_BASE)])
    print("  Pronto." if r == 0 else "  Alguns pacotes falharam (veja acima).")


def livro():
    titulo("Livro de regras")
    pdf, txt = RAIZ / "regras/livro.pdf", RAIZ / "regras/livro.txt"
    if txt.exists():
        print("  livro.txt encontrado.")
    elif pdf.exists():
        print("  Só achei o PDF: gerando o livro.txt a partir dele (reserva, com erros de OCR)…", flush=True)
        subprocess.call([sys.executable, str(AQUI / "preparar_livro.py")])
    else:
        print("  Sem livro por enquanto. Copie livro.pdf (e, se tiver, livro.txt) para a pasta regras/.\n"
              "  O Narrador funciona sem ele, mas consulta as regras de memória.")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    args = sys.argv[1:]
    modelos = []
    if "--modelos" in args:
        i = args.index("--modelos")
        modelos = [m for m in (args[i + 1] if i + 1 < len(args) else "").split(",") if m]

    pacotes_base()
    titulo("Arquivos da campanha")
    atualizar.semear()
    print("  Pronto.")
    instalar_git()
    instalar_claude()
    livro()
    if modelos:
        titulo("Modelos de IA local: " + ", ".join(modelos) + " (pode demorar bastante)")
        subprocess.call([sys.executable, str(AQUI / "instalar_modelos.py"), *modelos])
    else:
        titulo("Modelos de IA local")
        print("  Pulado. Baixe quando quiser em: mesa aberta > engrenagem (⚙) > Modelos de IA local.")
    titulo("Instalação concluída")


if __name__ == "__main__":
    main()
