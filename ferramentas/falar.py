#!/usr/bin/env python3
"""
Lê a narração em voz alta, em português do Brasil. Dois caminhos, escolhidos em ⚙ → Voz do Narrador:
- pela internet (OpenAI ou ElevenLabs): o áudio toca no NAVEGADOR de cada jogador (voz_nuvem.py);
- local (no PC, offline): Chatterbox, ou Kokoro como reserva; o motor fica em vozes.json, campo "_motor".

O mestre escreve a fala num arquivo (padrão: campanha/fala.txt), uma marcação por trecho:

    [narrador|tenso] A chuva escorre pelo vitral quebrado da igreja.
    [Príncipe Vargas|frio] "Você chegou tarde, cria."
    [narrador] Ele não se vira para olhar você.

Formato da marcação: [quem|emoção]. A emoção é opcional.
No meio do texto: (pausa), (pausa longa), (suspiro), (risada)... não são lidos; veja voz_marcas.py.
Linhas sem marcação são lidas pelo narrador.
Quem fala é procurado em ferramentas/vozes.json; quem não estiver lá usa a voz "padrao_npc".

Uso:
  python ferramentas/falar.py                  # lê campanha/fala.txt
  python ferramentas/falar.py arquivo.txt
  python ferramentas/falar.py --seco           # só mostra como entendeu o texto, sem gerar áudio
  python ferramentas/falar.py --parar          # interrompe a fala que estiver tocando
  python ferramentas/falar.py --abrir          # abre o servidor de voz (sem falar nada)
  python ferramentas/falar.py --desligar       # fecha o servidor de voz
  python ferramentas/falar.py --desligar-tudo  # interrompe a fala e fecha o servidor

A voz começa DESLIGADA: liga na engrenagem (⚙) da interface ou com `preferencias.py voz on`.
Com ela desligada, este programa não fala nem abre o servidor (só --teste e --seco funcionam).

Quem gera e toca é o servidor de voz (ferramentas/voz_servidor.py), que fica aberto com o modelo
carregado; se ele não estiver aberto, é aberto aqui sozinho (só essa primeira fala demora).
O áudio é gerado e tocado em segundo plano, em fluxo: o primeiro trecho começa a tocar enquanto os
seguintes ainda estão sendo gerados (o Claude Code não fica esperando). Ao terminar, tudo fica salvo em
campanha/ultima_fala.wav. Uma fala nova interrompe a anterior. Erros do segundo plano: campanha/fala.log.
"""
import json
import os
import pathlib
import re
import subprocess
import sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent
VOZES = pathlib.Path(__file__).resolve().parent / "vozes.json"
FALA_PADRAO = RAIZ / "campanha" / "fala.txt"
SAIDA = RAIZ / "campanha" / "ultima_fala.wav"
PID = RAIZ / "campanha" / ".fala.pid"
FILA = RAIZ / "campanha" / ".fala_fila.json"
LOG = RAIZ / "campanha" / "fala.log"
TAXA = 24000  # Kokoro gera áudio a 24 kHz

# O Kokoro não tem controle real de emoção: a emoção vira ritmo (velocidade) e pausa.
EMOCOES = {
    "calmo": (0.92, 0.45), "frio": (0.90, 0.50), "sussurro": (0.85, 0.55),
    "tenso": (0.95, 0.40), "misterioso": (0.88, 0.60), "triste": (0.85, 0.60),
    "ironico": (0.95, 0.40), "irônico": (0.95, 0.40),
    "raiva": (1.08, 0.25), "medo": (1.10, 0.25), "pressa": (1.15, 0.20),
    "animado": (1.08, 0.30), "solene": (0.88, 0.60),
}

MARCA = re.compile(r"^\s*\[([^\]|]+)(?:\|([^\]]+))?\]\s*(.*)$")


def carregar_vozes():
    with VOZES.open(encoding="utf-8") as f:
        return json.load(f)


PADRAO_VOZES = {
    "narrador": {"voz": "pm_alex", "velocidade": 0.95, "ref": "vozes-ref/pm_alex.wav"},
    "padrao_npc": {"voz": "pm_santa", "velocidade": 1.0, "ref": "vozes-ref/pm_santa.wav"},
    "padrao_npc_feminina": {"voz": "pf_dora", "velocidade": 1.0, "ref": "vozes-ref/pf_dora.wav"},
}


def carregar_vozes_ou_vazio():
    """vozes.json com as vozes-base garantidas (numa mesa nova ele pode nem existir)."""
    try:
        vozes = carregar_vozes()
    except (OSError, ValueError):
        vozes = {}
    for k, v in PADRAO_VOZES.items():
        vozes.setdefault(k, v)
    return vozes


def limpar(texto):
    texto = re.sub(r"[*_#`>]+", "", texto)       # restos de markdown
    texto = re.sub(r"\s+", " ", texto)
    return texto.strip()


def entender(texto, vozes):
    """Divide o texto em trechos (quem, emoção, frase, voz, velocidade, pausa)."""
    trechos = []
    atual = None
    for linha in texto.splitlines():
        if not linha.strip():
            continue
        m = MARCA.match(linha)
        if m:
            quem = m.group(1).strip()
            emocao = (m.group(2) or "").strip().lower()
            atual = [quem, emocao, m.group(3)]
            trechos.append(atual)
        elif atual is None:
            atual = ["narrador", "", linha]
            trechos.append(atual)
        else:
            atual[2] += " " + linha     # continuação do mesmo trecho

    saida = []
    for quem, emocao, frase in trechos:
        frase = limpar(frase)
        if not frase:
            continue
        cfg = vozes.get(quem) or vozes.get(quem.lower()) or vozes["padrao_npc"]
        vel, pausa = EMOCOES.get(emocao, (1.0, 0.35))
        saida.append({
            "quem": quem, "emocao": emocao or "-", "frase": frase,
            "voz": cfg["voz"], "velocidade": round(cfg.get("velocidade", 1.0) * vel, 2),
            # caminho completo: o servidor de voz pode ter sido aberto por outra mesa (Vampiro, Lobisomem, Cthulhu)
            "ref": str(VOZES.parent / cfg["ref"]) if cfg.get("ref") else "",
            "pausa": pausa,
        })
    return saida


PORTA = 47321


def enviar_ao_servidor(pedido):
    """Manda um pedido ao servidor de voz. Devolve False se ele não estiver aberto."""
    import socket
    try:
        with socket.create_connection(("127.0.0.1", PORTA), timeout=1.5) as s:
            s.sendall((json.dumps(pedido, ensure_ascii=False) + "\n").encode("utf-8"))
            try:
                s.recv(16)
            except socket.timeout:
                pass  # servidor ainda carregando: o pedido fica na fila dele
        return True
    except OSError:
        return False


VENV_CB = pathlib.Path(__file__).resolve().parent / ".venv-chatterbox" / "Scripts" / "pythonw.exe"
if not VENV_CB.exists():      # sem Chatterbox nesta mesa: usa o de outra mesa na mesma pasta (Vampiro, Lobisomem, Cthulhu)
    VENV_CB = next((p.parent / "Scripts" / "pythonw.exe" for p in sorted(
        VENV_CB.parents[4].glob("*/ferramentas/.venv-chatterbox/.pronto"))
        if (p.parent / "Scripts" / "pythonw.exe").exists()), VENV_CB)


def abrir_servidor(trechos):
    FILA.write_text(json.dumps(trechos, ensure_ascii=False), encoding="utf-8")
    motor = carregar_vozes().get("_motor", "kokoro")
    if motor == "chatterbox" and VENV_CB.exists():
        exe = pyw = VENV_CB
    else:
        motor = "kokoro"
        exe = pathlib.Path(sys.executable)
        pyw = exe.with_name("pythonw.exe")
    kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        kwargs["creationflags"] = 0x00000008 | 0x00000200  # DETACHED_PROCESS | NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen([str(pyw if pyw.exists() else exe),
                      str(pathlib.Path(__file__).resolve().parent / "voz_servidor.py"),
                      "--motor", motor, "--fila", str(FILA)], **kwargs)


def parar_anterior():
    try:
        pid = int(PID.read_text().strip())
    except (OSError, ValueError):
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            os.kill(pid, 15)
    except OSError:
        pass
    PID.unlink(missing_ok=True)


def iniciar_segundo_plano(*argumentos):
    parar_anterior()
    kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        kwargs["creationflags"] = 0x00000008 | 0x00000200  # DETACHED_PROCESS | NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    proc = subprocess.Popen([sys.executable, __file__, *argumentos], **kwargs)
    PID.write_text(str(proc.pid))


def tocar_agora(wav):
    """Executado pelo processo em segundo plano: toca e termina."""
    if os.name == "nt":
        import winsound
        winsound.PlaySound(str(wav), winsound.SND_FILENAME)
    else:
        for player in (["afplay"], ["aplay", "-q"], ["paplay"]):
            try:
                subprocess.run(player + [str(wav)], check=True)
                return
            except (OSError, subprocess.CalledProcessError):
                continue


def falar_em_fluxo(trechos):
    """Executado pelo processo em segundo plano: gera trecho a trecho e toca enquanto gera."""
    import queue
    import threading
    import numpy as np
    import sounddevice as sd
    import soundfile as sf
    from kokoro import KPipeline

    fila = queue.Queue()

    def tocador():
        with sd.OutputStream(samplerate=TAXA, channels=1, dtype="float32") as saida:
            while True:
                bloco = fila.get()
                if bloco is None:
                    return
                saida.write(bloco.reshape(-1, 1))

    pipe = KPipeline(lang_code="p", repo_id="hexgrad/Kokoro-82M")  # "p" = português do Brasil
    fio = threading.Thread(target=tocador)
    fio.start()
    partes = []
    try:
        for t in trechos:
            for _, _, audio in pipe(t["frase"], voice=t["voz"], speed=t["velocidade"]):
                if audio is None:
                    continue
                a = np.asarray(audio, dtype=np.float32)
                fila.put(a)
                partes.append(a)
            pausa = np.zeros(int(TAXA * t["pausa"]), dtype=np.float32)
            fila.put(pausa)
            partes.append(pausa)
    finally:
        fila.put(None)
        fio.join()
    if partes:
        sf.write(str(SAIDA), np.concatenate(partes), TAXA)


def gerar_audio(trechos):
    import numpy as np
    import soundfile as sf
    from kokoro import KPipeline

    pipe = KPipeline(lang_code="p", repo_id="hexgrad/Kokoro-82M")  # "p" = português do Brasil
    partes = []
    for t in trechos:
        for _, _, audio in pipe(t["frase"], voice=t["voz"], speed=t["velocidade"]):
            if audio is None:
                continue
            partes.append(np.asarray(audio, dtype=np.float32))
        partes.append(np.zeros(int(TAXA * t["pausa"]), dtype=np.float32))
    if not partes:
        return None
    SAIDA.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(SAIDA), np.concatenate(partes), TAXA)
    return SAIDA


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]

    if args[:1] == ["--tocar"]:
        tocar_agora(args[1])
        return
    if args[:1] == ["--nuvem"]:
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
        import voz_nuvem
        fila = pathlib.Path(args[1])
        try:
            d = json.loads(fila.read_text(encoding="utf-8"))
            voz_nuvem.falar(d["trechos"], carregar_vozes_ou_vazio(), d["id"])
        except Exception:
            import traceback
            with LOG.open("a", encoding="utf-8") as f:
                f.write(traceback.format_exc() + "\n")
        finally:
            fila.unlink(missing_ok=True)
        return
    if args[:1] == ["--fluxo"]:
        try:
            falar_em_fluxo(json.loads(pathlib.Path(args[1]).read_text(encoding="utf-8")))
        except Exception:
            import traceback
            with LOG.open("a", encoding="utf-8") as f:
                f.write(traceback.format_exc() + "\n")
        finally:
            PID.unlink(missing_ok=True)
        return
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import preferencias
    import voz_nuvem
    nuvem = voz_nuvem.na_nuvem()
    if args[:1] == ["--desligar-tudo"]:
        if nuvem:
            voz_nuvem.parar()
        enviar_ao_servidor({"cmd": "parar"})
        parar_anterior()
        enviar_ao_servidor({"cmd": "desligar"})
        return
    if args[:1] == ["--abrir"]:
        if not preferencias.voz_ligada():
            print("Voz do Narrador desligada nas configurações: o servidor de voz não foi aberto.")
            return
        if nuvem:
            print("A voz vem da internet (" + voz_nuvem.provedor() + "): não há servidor de voz local para abrir.")
            return
        if enviar_ao_servidor({"cmd": "motor"}):
            print("Servidor de voz já está aberto.")
        else:
            abrir_servidor([])
            print("Abrindo o servidor de voz…")
        return
    if args[:1] == ["--desligar"]:
        print("Servidor de voz fechado." if enviar_ao_servidor({"cmd": "desligar"}) else "Servidor de voz não estava aberto.")
        return
    if args[:1] == ["--parar"]:
        if nuvem:
            voz_nuvem.parar()
        enviar_ao_servidor({"cmd": "parar"})
        parar_anterior()
        print("Fala interrompida.")
        return

    seco = "--seco" in args
    args = [a for a in args if a != "--seco"]
    if args[:1] == ["--teste"]:
        texto = ("[narrador|misterioso] A noite caiu sobre a cidade, e algo antigo despertou.\n"
                 "[padrao_npc|frio] \"Você chegou tarde, cria.\"")
    else:
        if not seco and not preferencias.voz_ligada():
            print("Voz do Narrador DESLIGADA nas configurações (⚙). Não escreva fala.txt nem rode falar.py "
                  "até o jogador ligar a voz.")
            return
        arquivo = pathlib.Path(args[0]) if args else FALA_PADRAO
        if not arquivo.exists():
            sys.exit(f"Arquivo de fala não encontrado: {arquivo}")
        texto = arquivo.read_text(encoding="utf-8")

    trechos = entender(texto, carregar_vozes_ou_vazio())
    if seco:
        for t in trechos:
            print(f"{t['quem']:<18} {t['emocao']:<10} voz={t['voz']:<9} vel={t['velocidade']:<5} | {t['frase'][:70]}")
        return

    if nuvem:
        if not trechos:
            return
        prov = voz_nuvem.provedor()
        if not voz_nuvem.chave(prov):
            sys.exit(f"Voz pela internet ({prov}) sem chave: o jogador precisa colar a chave em ⚙ → Voz do Narrador. "
                     "O jogo continua só com texto.")
        ident = voz_nuvem.nova_fala()
        fila = RAIZ / "campanha" / f".fala_nuvem_{ident}.json"
        fila.write_text(json.dumps({"id": ident, "trechos": trechos}, ensure_ascii=False), encoding="utf-8")
        kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "stdin": subprocess.DEVNULL}
        if os.name == "nt":
            kwargs["creationflags"] = 0x00000008 | 0x00000200  # DETACHED_PROCESS | NEW_PROCESS_GROUP
        else:
            kwargs["start_new_session"] = True
        subprocess.Popen([sys.executable, __file__, "--nuvem", str(fila)], **kwargs)
        print(f"Falando pela internet ({prov}, {len(trechos)} trechos): toca no navegador de cada jogador.")
        return

    import importlib.util
    faltando = [m for m in ("kokoro", "soundfile", "sounddevice") if importlib.util.find_spec(m) is None]
    if faltando:
        sys.exit(f"Voz indisponível (faltam: {', '.join(faltando)}). Instale com: "
                 "pip install kokoro soundfile sounddevice  (veja o LEIA-ME). O jogo continua só com texto.")
    if not trechos:
        return
    parar_anterior()  # fala antiga do modo sem servidor, se houver
    if enviar_ao_servidor({"cmd": "falar", "trechos": trechos}):
        print(f"Falando ({len(trechos)} trechos)…")
    else:
        abrir_servidor(trechos)
        print(f"Abrindo o servidor de voz (primeira fala demora ~10 s). Falando ({len(trechos)} trechos)…")


if __name__ == "__main__":
    main()
