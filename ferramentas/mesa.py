#!/usr/bin/env python3
"""
Campanhas da mesa: guardar, carregar e zerar (quem usa é a interface: ferramentas/interface.py).

As campanhas guardadas ficam em campanhas-salvas/<nome>/
(a pasta campanha/, as fichas de personagens/ e as vozes dos NPCs).
A campanha em jogo é sempre a que está em campanha/ e personagens/.
"""
import datetime
import json
import pathlib
import re
import seguro  # gravação à prova de queda de energia
import sistema  # o que é próprio do jogo (campo de tempo da cena)
import shutil

RAIZ = pathlib.Path(__file__).resolve().parent.parent
CAMPANHA = RAIZ / "campanha"
PERSONAGENS = RAIZ / "personagens"
VOZES = RAIZ / "ferramentas" / "vozes.json"
MODELO = RAIZ / "modelos" / "campanha-em-branco"
SALVAS = RAIZ / "campanhas-salvas"
ID = CAMPANHA / ".id"
FICHA_MODELO = "ficha-modelo.md"

PEDIDO_CONTINUAR = "Vamos continuar a crônica."
PEDIDO_NOVA = "Vamos começar a Sessão Zero."


# ---------- informações da campanha atual ----------
def campo(texto, nome):
    m = re.search(rf"^- {re.escape(nome)}:[ \t]*(.*)$", texto, re.M)
    return m.group(1).strip().strip("*") if m else ""


def campanha_vazia():
    try:
        return (CAMPANHA / "cronica.md").read_text(encoding="utf-8") == (MODELO / "cronica.md").read_text(encoding="utf-8")
    except OSError:
        return True


def resumo(pasta_campanha):
    try:
        cron = (pasta_campanha / "cronica.md").read_text(encoding="utf-8")
        est = (pasta_campanha / "estado-atual.md").read_text(encoding="utf-8")
    except OSError:
        return "(sem dados)"
    nome = campo(cron, "Nome da crônica") or "(sem nome)"
    cidade = campo(cron, "Cidade e época").split(".")[0]
    sessao = campo(est, "Sessão atual").split("(")[0].strip()
    noite = campo(est, sistema.CAMPO_TEMPO).split("(")[0].strip().rstrip(",")
    partes = [nome]
    if cidade:
        partes.append(cidade)
    if sessao:
        partes.append(f"sessão {sessao}")
    if noite:
        partes.append(noite)
    return " — ".join(partes)


def nome_pasta(texto):
    base = re.sub(r"[^\w\- ]", "", texto, flags=re.UNICODE).strip().replace(" ", "-").lower()
    return base[:40] or "campanha"


def id_atual():
    if ID.exists():
        return ID.read_text(encoding="utf-8").strip()
    cron = (CAMPANHA / "cronica.md").read_text(encoding="utf-8")
    novo = nome_pasta(campo(cron, "Nome da crônica") or "campanha") + "-" + datetime.date.today().isoformat()
    seguro.gravar(ID, novo)
    return novo


# ---------- guardar / carregar / zerar ----------
def fichas():
    return [f for f in PERSONAGENS.glob("*.md") if f.name != FICHA_MODELO]


def guardar_atual():
    """Copia a campanha em jogo para campanhas-salvas/<id>/ (substitui a cópia anterior dela)."""
    if campanha_vazia():
        return None
    destino = SALVAS / id_atual()
    if destino.exists():
        shutil.rmtree(destino)
    shutil.copytree(CAMPANHA, destino / "campanha",
                    ignore=shutil.ignore_patterns("ultima_fala.wav", ".fala*", "fala.txt"))
    (destino / "personagens").mkdir(parents=True)
    for f in fichas():
        shutil.copy2(f, destino / "personagens" / f.name)
    if VOZES.exists():
        shutil.copy2(VOZES, destino / "vozes.json")
    return destino


def limpar_atual():
    for item in CAMPANHA.iterdir():
        if item.is_dir():
            shutil.rmtree(item)
        else:
            item.unlink()
    for f in fichas():
        f.unlink()


def zerar():
    limpar_atual()
    for item in MODELO.iterdir():
        if item.name == "vozes.json":
            shutil.copy2(item, VOZES)
        elif item.is_dir():
            shutil.copytree(item, CAMPANHA / item.name, ignore=shutil.ignore_patterns(".gitkeep"))
        else:
            shutil.copy2(item, CAMPANHA / item.name)


def carregar(pasta):
    limpar_atual()
    for item in (pasta / "campanha").iterdir():
        if item.is_dir():
            shutil.copytree(item, CAMPANHA / item.name)
        else:
            shutil.copy2(item, CAMPANHA / item.name)
    for f in (pasta / "personagens").glob("*.md"):
        shutil.copy2(f, PERSONAGENS / f.name)
    if (pasta / "vozes.json").exists():
        shutil.copy2(pasta / "vozes.json", VOZES)
    seguro.gravar(CAMPANHA / ".id", pasta.name)
