#!/usr/bin/env python3
"""
Campanhas da mesa: guardar, carregar e zerar (quem usa é a interface: ferramentas/interface.py).

As campanhas guardadas ficam em campanhas-salvas/<nome>/
(a pasta campanha/ e as fichas de personagens/).
A campanha em jogo é sempre a que está em campanha/ e personagens/.
"""
import datetime
import json
import os
import pathlib
import re
import seguro  # gravação à prova de queda de energia
import sistema  # o que é próprio do jogo (campo de tempo da cena)
import shutil
import time

RAIZ = pathlib.Path(__file__).resolve().parent.parent
DADOS = pathlib.Path(os.environ.get("MESA_DADOS") or RAIZ)   # campanhas e fichas (MESA_DADOS: perfil do menu principal)
CAMPANHA = DADOS / "campanha"
PERSONAGENS = DADOS / "personagens"
MODELO = RAIZ / "modelos" / "campanha-em-branco"
SALVAS = DADOS / "campanhas-salvas"
ID = CAMPANHA / ".id"
FICHA_MODELO = "ficha-modelo.md"

PEDIDO_CONTINUAR = "Vamos continuar a crônica."
PEDIDO_NOVA = "Vamos começar a Sessão Zero."
# One-shot: uma história fechada, para jogar numa tarde (3 a 4 horas). O formato fica em campanha/.formato
# ("oneshot", "oneshot-encerrada" ou nada = campanha) e vai junto quando a campanha é guardada.
FORMATO = ".formato"
PEDIDO_NOVA_ONESHOT = ("Vamos começar uma ONE-SHOT: uma história curta e fechada, para jogar numa tarde. "
                       "Siga \"One-shot\" do CLAUDE.md (Sessão Zero rápida e uma aventura com começo, meio e fim).")
PEDIDO_VIRAR_CAMPANHA = ("A one-shot vai virar CAMPANHA. Siga \"One-shot\" do CLAUDE.md, parte \"Virar campanha\": "
                         "amarre o que ficou em aberto como ganchos e diga como a história pode continuar.")
PEDIDO_ENCERRAR_ONESHOT = ("Vamos ENCERRAR a one-shot por aqui. Siga \"One-shot\" do CLAUDE.md, parte \"Encerrar\": "
                           "narre o epílogo e feche a história.")


def formato(pasta_campanha=None):
    """"oneshot", "oneshot-encerrada" ou "campanha"."""
    try:
        f = ((pasta_campanha or CAMPANHA) / FORMATO).read_text(encoding="utf-8").strip()
    except OSError:
        return "campanha"
    return f if f in ("oneshot", "oneshot-encerrada") else "campanha"


def marcar_formato(fmt):
    if fmt in ("oneshot", "oneshot-encerrada"):
        seguro.gravar(CAMPANHA / FORMATO, fmt)
    else:
        (CAMPANHA / FORMATO).unlink(missing_ok=True)


# Narração curta: poucas frases por resposta (bom para jogar em grupo, cada um lendo no celular). Vale para campanha
# e one-shot, fica em campanha/.narracao ("curta", ou nada = normal) e vai junto quando a campanha é guardada.
NARRACAO = ".narracao"


def narracao_curta(pasta_campanha=None):
    try:
        return ((pasta_campanha or CAMPANHA) / NARRACAO).read_text(encoding="utf-8").strip() == "curta"
    except OSError:
        return False


def marcar_narracao(curta):
    if curta:
        seguro.gravar(CAMPANHA / NARRACAO, "curta")
    else:
        (CAMPANHA / NARRACAO).unlink(missing_ok=True)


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
    """Código da campanha em jogo (o nome da pasta dela em campanhas-salvas). Sem .id ela é nova: nunca usa o
    código de uma já guardada, senão guardar esta apagaria a outra (mesmo nome, ou sem nome, no mesmo dia)."""
    if ID.exists() and ID.read_text(encoding="utf-8").strip():
        return ID.read_text(encoding="utf-8").strip()
    cron = (CAMPANHA / "cronica.md").read_text(encoding="utf-8")
    novo = nome_pasta(campo(cron, "Nome da crônica") or "campanha") + "-" + datetime.date.today().isoformat()
    base, n = novo, 2
    while (SALVAS / novo).exists():
        novo, n = f"{base}-{n}", n + 1
    seguro.gravar(ID, novo)
    return novo


# ---------- guardar / carregar / zerar ----------
def fichas():
    return [f for f in PERSONAGENS.glob("*.md") if f.name != FICHA_MODELO]


# gravações pela metade (a trilha, a cena...): existem por um instante e não fazem parte da campanha
PASSAGEIROS = shutil.ignore_patterns("*.tmp", "*.gravando")


def insistir(acao):
    """No Windows, um arquivo que outra parte da mesa ou o antivírus está usando recusa a operação por um instante:
    tenta de novo por até 2 segundos."""
    for tentativa in range(40):
        try:
            return acao()
        except OSError:                              # shutil.Error também é OSError
            if tentativa == 39:
                raise
            time.sleep(0.05)


def remover(caminho):
    def tirar():
        try:
            shutil.rmtree(caminho) if caminho.is_dir() else caminho.unlink(missing_ok=True)
        except FileNotFoundError:
            if caminho.exists():                     # sumiu só um arquivo de dentro: tenta o resto de novo
                raise
    insistir(tirar)


def guardar_atual():
    """Copia a campanha em jogo para campanhas-salvas/<id>/ (substitui a cópia anterior dela)."""
    if campanha_vazia():
        return None
    destino, nova = SALVAS / id_atual(), SALVAS / ".guardando"

    def copiar():
        remover(nova)
        shutil.copytree(CAMPANHA, nova / "campanha", ignore=PASSAGEIROS)
        (nova / "personagens").mkdir(parents=True)
        for f in fichas():
            shutil.copy2(f, nova / "personagens" / f.name)
    insistir(copiar)
    # a cópia anterior só sai depois que a nova está inteira
    remover(destino)
    insistir(lambda: nova.rename(destino))
    return destino


def limpar_atual():
    for item in CAMPANHA.iterdir():
        remover(item)
    for f in fichas():
        remover(f)


def zerar():
    limpar_atual()
    for item in MODELO.iterdir():
        if item.name == "vozes.json":
            continue
        if item.is_dir():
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
    seguro.gravar(CAMPANHA / ".id", pasta.name)
