#!/usr/bin/env python3
"""
Abre a mesa de jogo: menu de campanhas, servidor de voz, microfone e o Claude Code (o Narrador).

Quem chama é o Jogar.bat. As campanhas guardadas ficam em campanhas-salvas/<nome>/
(a pasta campanha/, as fichas de personagens/ e as vozes dos NPCs).
A campanha em jogo é sempre a que está em campanha/ e personagens/.
"""
import datetime
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time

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
    noite = campo(est, "Noite no jogo").split("(")[0].strip().rstrip(",")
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
    ID.write_text(novo, encoding="utf-8")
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
    (CAMPANHA / ".id").write_text(pasta.name, encoding="utf-8")


# ---------- menu ----------
def perguntar(texto, opcoes):
    while True:
        r = input(texto).strip().lower()
        if r in opcoes:
            return r
        print("  Opção inválida.")


def menu():
    os.system("cls" if os.name == "nt" else "clear")
    print("=" * 62)
    print("   VAMPIRO: A MÁSCARA — Mesa com o Narrador")
    print("=" * 62)
    vazia = campanha_vazia()
    salvas = sorted([p for p in SALVAS.glob("*") if p.is_dir()]) if SALVAS.exists() else []
    atual = None if vazia else id_atual()
    outras = [p for p in salvas if p.name != atual]

    if vazia:
        print("\n  Nenhuma campanha em andamento.\n")
    else:
        print(f"\n  Campanha atual: {resumo(CAMPANHA)}\n")
    opcoes = {}
    if not vazia:
        print("  [1] Continuar a campanha atual")
        opcoes["1"] = "continuar"
    print("  [2] Começar uma campanha nova, do zero" + ("" if vazia else " (a atual fica guardada)"))
    opcoes["2"] = "nova"
    if outras:
        print("  [3] Carregar uma campanha guardada")
        opcoes["3"] = "carregar"
    print("  [0] Sair")
    opcoes["0"] = "sair"
    escolha = opcoes[perguntar("\n  Escolha: ", opcoes)]

    if escolha == "sair":
        sys.exit(0)
    if escolha == "continuar":
        return PEDIDO_CONTINUAR
    if escolha == "nova":
        if not vazia:
            if perguntar("  Guardar a campanha atual e começar outra do zero? (s/n) ", {"s", "n"}) == "n":
                return menu()
            destino = guardar_atual()
            print(f"  Campanha atual guardada em {destino.relative_to(RAIZ)}")
        zerar()
        return PEDIDO_NOVA
    # carregar
    print()
    for i, p in enumerate(outras, 1):
        print(f"  [{i}] {resumo(p / 'campanha')}")
    print("  [0] Voltar")
    n = perguntar("\n  Qual? ", {str(i) for i in range(len(outras) + 1)})
    if n == "0":
        return menu()
    if not vazia:
        guardar_atual()
    carregar(outras[int(n) - 1])
    return PEDIDO_CONTINUAR


# ---------- abrir tudo ----------
def abrir_em_segundo_plano(script, *args):
    exe = pathlib.Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    kwargs = {"cwd": str(RAIZ), "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        kwargs["creationflags"] = 0x00000008 | 0x00000200  # DETACHED_PROCESS | NEW_PROCESS_GROUP
    subprocess.Popen([str(pyw if pyw.exists() else exe), str(RAIZ / "ferramentas" / script), *args], **kwargs)


def tem_whisper():
    """O microfone só abre se o Whisper estiver instalado (configurações > Modelos de IA local)."""
    import importlib.util
    return all(importlib.util.find_spec(m) for m in ("faster_whisper", "keyboard", "sounddevice"))


def microfone_aberto():
    if os.name != "nt":
        return False
    r = subprocess.run(["tasklist", "/v", "/fo", "csv", "/fi", "IMAGENAME eq pythonw.exe"],
                       capture_output=True, text=True, errors="ignore")
    return "Microfone da mesa" in r.stdout


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    os.chdir(RAIZ)
    pedido = menu()

    print("\n  Abrindo a voz do Narrador e o microfone (F9 fala, F10 cancela)…")
    subprocess.run([sys.executable, str(RAIZ / "ferramentas" / "falar.py"), "--abrir"], cwd=str(RAIZ),
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # motor conforme vozes.json
    if tem_whisper() and not microfone_aberto():
        abrir_em_segundo_plano("microfone.py")

    if perguntar("  Jogar na interface gráfica (chat + ficha ao vivo)? (s/n) ", {"s", "n"}) == "s":
        print("  Abrindo a interface… (feche esta janela para encerrar a mesa)\n")
        subprocess.call([sys.executable, str(RAIZ / "ferramentas" / "interface.py"), "--nova", pedido], cwd=str(RAIZ))
        return

    claude = shutil.which("claude")
    if not claude and (pathlib.Path.home() / ".local/bin/claude.exe").exists():
        claude = str(pathlib.Path.home() / ".local/bin/claude.exe")
    if not claude:
        print("\n  Não achei o Claude Code (comando 'claude'). Instale pelo LEIA-ME e tente de novo.")
        input("  Enter para sair.")
        sys.exit(1)
    print("  Chamando o Narrador…\n")
    time.sleep(1)
    subprocess.call([claude, "--permission-mode", "acceptEdits", pedido], cwd=str(RAIZ))


if __name__ == "__main__":
    main()
