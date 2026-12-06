#!/usr/bin/env python3
"""
Atualização automática da mesa, direto do repositório do GitHub (ferramentas/atualizacao.json).

Roda toda vez que a mesa é aberta pelo atalho (Iniciar.bat). Só funciona numa cópia INSTALADA
(a que tem a pasta .instalacao/); na pasta de quem desenvolve não faz nada, para não apagar trabalho.

Como funciona:
  1. Pergunta à API do GitHub qual é o último commit do ramo (sem precisar de git nem de conta).
  2. Se for diferente do instalado, baixa o .zip desse commit e copia os arquivos por cima.
  3. Os dados do jogador nunca são tocados: campanha/, campanhas-salvas/, personagens/ (fichas),
     o livro, vozes.json, config-interface.json, regras-da-casa.md e as músicas da trilha.
  4. Arquivos que saíram do repositório são apagados (só os que vieram de uma atualização).
  5. Se a lista de pacotes base mudou, instala os pacotes novos.

Uso:
  py -3.12 ferramentas/atualizar.py              # procura e aplica a atualização
  py -3.12 ferramentas/atualizar.py --verificar  # só diz se há atualização
  py -3.12 ferramentas/atualizar.py --semear     # só cria os arquivos do jogador que faltam
"""
import hashlib
import io
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile

AQUI = pathlib.Path(__file__).resolve().parent
RAIZ = AQUI.parent
CONFIG = AQUI / "atualizacao.json"
INSTALACAO = RAIZ / ".instalacao"
VERSAO = INSTALACAO / "versao.json"
MODELO = RAIZ / "modelos" / "campanha-em-branco"
REQ_BASE = AQUI / "requisitos" / "base.txt"

# Nunca sobrescritos nem apagados pela atualização (são do jogador).
PROTEGIDOS = (
    "campanha/", "campanhas-salvas/", ".instalacao/", ".claude/settings.local.json",
    "regras/livro.pdf", "regras/livro.txt", "regras/regras-da-casa.md",
    "ferramentas/vozes.json", "ferramentas/config-interface.json", "ferramentas/.venv-chatterbox/",
)
# Arquivos do jogador que nascem de um modelo quando faltam: destino -> origem.
SEMENTES = {
    "ferramentas/vozes.json": "modelos/campanha-em-branco/vozes.json",
    "regras/regras-da-casa.md": "modelos/regras-da-casa.md",
}


def protegido(rel):
    if rel.startswith("personagens/") and rel != "personagens/ficha-modelo.md":
        return True
    partes = rel.split("/")
    if rel.startswith("ferramentas/trilha/") and len(partes) == 4 and partes[3] != ".gitkeep":
        return True   # música do jogador
    return any(rel == p or rel.startswith(p) for p in PROTEGIDOS)


def ler_json(arq, padrao):
    try:
        return json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return padrao


def hash_arquivo(arq):
    try:
        return hashlib.sha256(arq.read_bytes()).hexdigest()
    except OSError:
        return ""


# ---------------------------------------------------------------- arquivos do jogador

def semear():
    """Cria o que o jogador precisa e ainda não tem (campanha em branco, vozes, regras da casa)."""
    (RAIZ / "personagens").mkdir(exist_ok=True)
    camp = RAIZ / "campanha"
    if not (camp / "cronica.md").exists() and MODELO.exists():
        camp.mkdir(exist_ok=True)
        for item in MODELO.iterdir():
            if item.name == "vozes.json":
                continue
            destino = camp / item.name
            if item.is_dir():
                shutil.copytree(item, destino, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".gitkeep"))
            elif not destino.exists():
                shutil.copy2(item, destino)
    (camp / "sessoes").mkdir(parents=True, exist_ok=True)
    for destino, origem in SEMENTES.items():
        d, o = RAIZ / destino, RAIZ / origem
        if not d.exists() and o.exists():
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(o, d)


# ---------------------------------------------------------------- GitHub

def pedir(url, tempo=15):
    req = urllib.request.Request(url, headers={"User-Agent": "vampiro-mesa-atualizador",
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=tempo) as r:
        return r.read()


def ultimo_commit(cfg):
    dados = json.loads(pedir(f"https://api.github.com/repos/{cfg['repo']}/commits/{cfg.get('ramo', 'main')}"))
    c = dados["commit"]
    return {"sha": dados["sha"], "mensagem": c["message"].splitlines()[0],
            "data": c["committer"]["date"][:10]}


def baixar_zip(cfg, sha):
    return zipfile.ZipFile(io.BytesIO(pedir(f"https://codeload.github.com/{cfg['repo']}/zip/{sha}", tempo=120)))


# ---------------------------------------------------------------- aplicar

def aplicar(zipf, versao_antiga):
    nomes = [n for n in zipf.namelist() if not n.endswith("/")]
    prefixo = nomes[0].split("/", 1)[0] + "/"            # o GitHub põe tudo em <repo>-<sha>/
    novos, mudou = [], 0
    with tempfile.TemporaryDirectory() as tmp:
        for n in nomes:
            rel = n[len(prefixo):]
            if not rel or protegido(rel):
                continue
            novos.append(rel)
            dados = zipf.read(n)
            destino = RAIZ / rel
            if destino.exists() and destino.read_bytes() == dados:
                continue
            destino.parent.mkdir(parents=True, exist_ok=True)
            temp = pathlib.Path(tmp) / "arq"
            temp.write_bytes(dados)
            shutil.move(str(temp), str(destino))           # troca o arquivo inteiro de uma vez
            mudou += 1
    apagados = 0
    for rel in set(versao_antiga.get("arquivos", [])) - set(novos):
        arq = RAIZ / rel
        if not protegido(rel) and arq.is_file():
            arq.unlink()
            apagados += 1
    return novos, mudou, apagados


def instalar_pacotes_base():
    print("  Instalando pacotes novos…")
    subprocess.call([sys.executable, "-m", "pip", "install", "--disable-pip-version-check",
                     "--progress-bar", "off", "-r", str(REQ_BASE)])


def atualizar(so_verificar=False):
    cfg = ler_json(CONFIG, {})
    if not INSTALACAO.exists():
        return False   # pasta de desenvolvimento: a atualização automática só roda na cópia instalada
    if not cfg.get("repo") or "/" not in cfg["repo"]:
        print("  Atualização desligada: falta o repositório em ferramentas/atualizacao.json.")
        return False
    local = ler_json(VERSAO, {})
    print("  Procurando atualizações…", flush=True)
    try:
        ultimo = ultimo_commit(cfg)
    except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
        print(f"  Não consegui procurar atualizações ({e.__class__.__name__}). Abrindo a versão instalada.")
        return False
    if ultimo["sha"] == local.get("sha"):
        print(f"  Você já tem a versão mais nova ({ultimo['sha'][:7]}, {ultimo['data']}).")
        return False
    print(f"  Versão nova disponível ({ultimo['data']}): {ultimo['mensagem']}")
    if so_verificar:
        return True
    print("  Baixando…", flush=True)
    try:
        zipf = baixar_zip(cfg, ultimo["sha"])
    except (urllib.error.URLError, OSError, zipfile.BadZipFile) as e:
        print(f"  Falha ao baixar a atualização ({e}). Abrindo a versão instalada.")
        return False
    req_antes = hash_arquivo(REQ_BASE)
    novos, mudou, apagados = aplicar(zipf, local)
    semear()
    if hash_arquivo(REQ_BASE) != req_antes:
        instalar_pacotes_base()
    INSTALACAO.mkdir(exist_ok=True)
    VERSAO.write_text(json.dumps({"sha": ultimo["sha"], "data": ultimo["data"], "mensagem": ultimo["mensagem"],
                                  "arquivos": sorted(novos)}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  Atualizado! ({mudou} arquivo(s) novo(s) ou alterado(s), {apagados} removido(s))")
    return True


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    if "--semear" in args:
        semear()
        return
    atualizar(so_verificar="--verificar" in args)
    semear()


if __name__ == "__main__":
    main()
