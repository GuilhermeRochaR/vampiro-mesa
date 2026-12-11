#!/usr/bin/env python3
"""
Gera o instalador da mesa (instalador/saida/<Jogo>Mesa-Instalador.exe) a partir do último commit do git.
O instalador de cada jogo é descrito no .iss desta pasta (Inno Setup 6).

  py -3.12 instalador/compilar.py              # só gera o .exe
  py -3.12 instalador/compilar.py --publicar   # gera e envia para o GitHub (release "instalador")

Só entra no instalador o que está no git (o .gitignore já deixa de fora campanha, fichas, livro, vozes...).
Você NÃO precisa gerar o instalador de novo a cada mudança: quem já instalou recebe as atualizações sozinho
ao abrir a mesa. Gere de novo só se mudar algo do próprio instalador (esta pasta) ou para quem vai instalar agora.
"""
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tarfile

AQUI = pathlib.Path(__file__).resolve().parent
RAIZ = AQUI.parent
BUILD = AQUI / "build" / "app"
ISS = next(AQUI.glob("*.iss"))
EXE = AQUI / "saida" / (re.search(r"^OutputBaseFilename=(.+)$", ISS.read_text(encoding="utf-8-sig"), re.M).group(1).strip()
                        + ".exe")
TAG = "instalador"


def git(*args):
    return subprocess.run(["git", *args], cwd=RAIZ, capture_output=True, check=True).stdout


def achar_iscc():
    for c in (pathlib.Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Inno Setup 6/ISCC.exe",
              pathlib.Path(os.environ.get("ProgramFiles(x86)", "")) / "Inno Setup 6/ISCC.exe",
              pathlib.Path(os.environ.get("ProgramFiles", "")) / "Inno Setup 6/ISCC.exe"):
        if c.exists():
            return str(c)
    return shutil.which("iscc") or sys.exit("Não achei o Inno Setup 6. Instale: winget install JRSoftware.InnoSetup")


def achar_gh():
    exe = shutil.which("gh")
    c = pathlib.Path(os.environ.get("ProgramFiles", "")) / "GitHub CLI/gh.exe"
    return exe or (str(c) if c.exists() else sys.exit("Não achei o GitHub CLI (gh). Instale: winget install GitHub.cli"))


def montar():
    if git("status", "--porcelain").strip():
        print("Aviso: há mudanças sem commit; o instalador usa só o último commit.")
    sha = git("rev-parse", "HEAD").decode().strip()
    data = git("log", "-1", "--format=%cs").decode().strip()
    msg = git("log", "-1", "--format=%s").decode().strip()
    if BUILD.exists():
        shutil.rmtree(BUILD)
    BUILD.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(git("-c", "core.autocrlf=false", "archive", "--format=tar", "HEAD"))) as tar:
        nomes = [m.name for m in tar.getmembers() if m.isfile()]
        tar.extractall(BUILD, filter="data")
    (BUILD / ".instalacao").mkdir()
    (BUILD / ".instalacao" / "versao.json").write_text(json.dumps(
        {"sha": sha, "data": data, "mensagem": msg, "arquivos": sorted(nomes)}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    print(f"Montado o commit {sha[:7]} ({data}): {len(nomes)} arquivos.")
    return data


def compilar(data):
    r = subprocess.run([achar_iscc(), f"/DAppVersao={data.replace('-', '.')}", str(ISS)])
    if r.returncode != 0:
        sys.exit("O Inno Setup falhou (veja acima).")
    print(f"Instalador gerado: {EXE}")


def publicar():
    gh = achar_gh()
    cfg = json.loads((RAIZ / "ferramentas" / "atualizacao.json").read_text(encoding="utf-8"))
    repo = cfg["repo"]
    existe = subprocess.run([gh, "release", "view", TAG, "-R", repo], capture_output=True).returncode == 0
    if existe:
        subprocess.run([gh, "release", "upload", TAG, str(EXE), "--clobber", "-R", repo], check=True)
    else:
        subprocess.run([gh, "release", "create", TAG, str(EXE), "-R", repo, "--title", "Instalador da mesa",
                        "--notes", f"Baixe o {EXE.name} abaixo e rode. "
                                   "Depois de instalada, a mesa se atualiza sozinha toda vez que é aberta."],
                       check=True)
    print(f"Publicado: https://github.com/{repo}/releases/download/{TAG}/{EXE.name}")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    compilar(montar())
    if "--publicar" in sys.argv:
        publicar()


if __name__ == "__main__":
    main()
