#!/usr/bin/env python3
"""
Servidor de voz da mesa: fica aberto em segundo plano com o modelo de voz já carregado (na GPU),
para a narração começar a tocar logo.

Motores:
  chatterbox  mais natural, com emoção de verdade (roda no ambiente ferramentas/.venv-chatterbox)
  kokoro      mais rápido e leve (roda no Python 3.12 principal); é a reserva se o Chatterbox falhar

Quem usa é o falar.py: ele manda o texto para cá (127.0.0.1, porta 47321) e abre o servidor se
precisar. Marcadores de interpretação: veja voz_marcas.py. Erros: campanha/fala.log.
"""
import json
import pathlib
import queue
import socketserver
import subprocess
import sys
import threading
import time
import traceback

AQUI = pathlib.Path(__file__).resolve().parent
RAIZ = AQUI.parent
sys.path.insert(0, str(AQUI))
import voz_marcas  # noqa: E402

SAIDA = RAIZ / "campanha" / "ultima_fala.wav"
LOG = RAIZ / "campanha" / "fala.log"
PORTA = 47321
TAXA = 24000          # Kokoro e Chatterbox geram a 24 kHz
BLOCO = TAXA // 10    # toca em pedaços de 0,1 s para poder parar na hora


def log(msg):
    try:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


# ---------------- motores ----------------
class Kokoro:
    nome = "kokoro"

    def __init__(self):
        from kokoro import KPipeline
        self.pipe = KPipeline(lang_code="p", repo_id="hexgrad/Kokoro-82M")
        list(self.pipe("Olá.", voice="pm_alex"))

    def gerar(self, t, cancelar):
        """Gera os blocos de áudio de um trecho (com pausas e sons já resolvidos)."""
        import numpy as np
        for tipo, valor in voz_marcas.pedacos(t["frase"]):
            if cancelar.is_set():
                return
            if tipo == "pausa":
                yield np.zeros(int(TAXA * valor), dtype=np.float32)
                continue
            if tipo == "som":
                continue  # o Kokoro não interpreta sons; pula
            for _, _, audio in self.pipe(valor, voice=t["voz"], speed=t["velocidade"]):
                if audio is not None:
                    yield np.asarray(audio, dtype=np.float32)
        yield np.zeros(int(TAXA * t["pausa"]), dtype=np.float32)


class Chatterbox:
    nome = "chatterbox"

    def __init__(self):
        import torch
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS
        self.torch = torch
        self.modelo = ChatterboxMultilingualTTS.from_pretrained(device=torch.device("cuda"))
        self.trava = threading.Lock()
        self.ref_atual = None
        self.conds = {}   # voz preparada uma vez por gravação de referência
        self._falar("Olá.", str(AQUI / "vozes-ref" / "pm_alex.wav"), voz_marcas.PADRAO_CB)  # aquece

    def _falar(self, texto, ref, params):
        exag, cfg, temp, _ = params
        with self.trava, self.torch.inference_mode():
            if ref != self.ref_atual:
                if ref not in self.conds:
                    self.modelo.prepare_conditionals(ref, exaggeration=exag)
                    self.conds[ref] = self.modelo.conds
                self.modelo.conds = self.conds[ref]
                self.ref_atual = ref
            wav = self.modelo.generate(texto, language_id="pt", exaggeration=exag,
                                       cfg_weight=cfg, temperature=temp)
        return wav.squeeze().float().cpu().numpy()

    def gerar(self, t, cancelar):
        import numpy as np
        ref = t.get("ref") or str(AQUI / "vozes-ref" / "pm_alex.wav")
        if not pathlib.Path(ref).is_absolute():
            ref = str(AQUI / ref)
        params = voz_marcas.EMOCOES_CB.get(t["emocao"], voz_marcas.PADRAO_CB)
        for tipo, valor in voz_marcas.pedacos(t["frase"], primeiro=t.get("primeiro", False)):
            if cancelar.is_set():
                return
            if tipo == "pausa":
                yield np.zeros(int(TAXA * valor), dtype=np.float32)
            elif tipo == "som":
                yield self._falar(valor, ref, (1.0, 0.3, 0.9, 0))
            else:
                yield self._falar(valor, ref, params)
                yield np.zeros(int(TAXA * 0.12), dtype=np.float32)  # respiro entre frases
        yield np.zeros(int(TAXA * params[3]), dtype=np.float32)


# ---------------- reprodução ----------------
class Voz:
    def __init__(self, motor):
        self.motor = motor
        self.trava = threading.Lock()
        self.cancelar = threading.Event()
        self.atual = None

    def parar(self):
        self.cancelar.set()
        if self.atual:
            self.atual.join()
        self.atual = None

    def falar(self, trechos):
        with self.trava:
            self.parar()
            self.cancelar = threading.Event()
            self.atual = threading.Thread(target=self._falar, args=(trechos, self.cancelar), daemon=True)
            self.atual.start()

    def _falar(self, trechos, cancelar):
        import numpy as np
        import sounddevice as sd
        import soundfile as sf

        fila = queue.Queue()
        partes = []

        if trechos:
            trechos[0]["primeiro"] = True

        def gerar():
            try:
                for t in trechos:
                    for a in self.motor.gerar(t, cancelar):
                        if cancelar.is_set():
                            return
                        fila.put(a)
                        partes.append(a)
            except Exception:
                log(traceback.format_exc())
            finally:
                fila.put(None)

        inicio = time.time()
        primeiro = True
        threading.Thread(target=gerar, daemon=True).start()
        try:
            with sd.OutputStream(samplerate=TAXA, channels=1, dtype="float32") as saida:
                while not cancelar.is_set():
                    a = fila.get()
                    if a is None:
                        break
                    if primeiro:
                        log(f"primeira fala em {time.time() - inicio:.1f} s")
                        primeiro = False
                    for i in range(0, len(a), BLOCO):
                        if cancelar.is_set():
                            break
                        saida.write(a[i:i + BLOCO].reshape(-1, 1))
        except Exception:
            log(traceback.format_exc())
        if partes and not cancelar.is_set():
            try:
                sf.write(str(SAIDA), np.concatenate(partes), TAXA)
            except Exception:
                log(traceback.format_exc())


def abrir_kokoro_reserva(fila):
    """Se o Chatterbox falhar, abre o servidor com o Kokoro no Python principal."""
    args = ["pyw", "-3.12", str(AQUI / "voz_servidor.py"), "--motor", "kokoro"]
    if fila:
        args += ["--fila", fila]
    subprocess.Popen(args, cwd=str(RAIZ), creationflags=0x00000008 | 0x00000200,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    args = sys.argv[1:]
    motor_nome = args[args.index("--motor") + 1] if "--motor" in args else "kokoro"
    fila = args[args.index("--fila") + 1] if "--fila" in args else None
    pendente = None
    if fila:
        try:
            pendente = json.loads(pathlib.Path(fila).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pendente = None

    # Ocupa a porta antes de carregar o modelo: assim não abrem dois servidores ao mesmo tempo.
    try:
        servidor = socketserver.TCPServer(("127.0.0.1", PORTA), socketserver.BaseRequestHandler)
    except OSError:
        return  # já existe um servidor aberto

    try:
        motor = Chatterbox() if motor_nome == "chatterbox" else Kokoro()
    except Exception:
        log(f"falha ao carregar o motor {motor_nome}:\n" + traceback.format_exc())
        servidor.server_close()
        if motor_nome == "chatterbox":
            abrir_kokoro_reserva(fila)
        return
    voz = Voz(motor)

    class Atendente(socketserver.StreamRequestHandler):
        def handle(self):
            try:
                pedido = json.loads(self.rfile.readline().decode("utf-8"))
                cmd = pedido.get("cmd")
                if cmd == "falar":
                    voz.falar(pedido["trechos"])
                elif cmd == "parar":
                    with voz.trava:
                        voz.parar()
                elif cmd == "desligar":
                    with voz.trava:
                        voz.parar()
                    threading.Thread(target=servidor.shutdown, daemon=True).start()
                elif cmd == "motor":
                    self.wfile.write((motor.nome + "\n").encode())
                    return
                self.wfile.write(b"ok\n")
            except Exception:
                log(traceback.format_exc())
                self.wfile.write(b"erro\n")

    servidor.RequestHandlerClass = Atendente
    if pendente:
        voz.falar(pendente)
    log(f"servidor de voz pronto ({motor.nome})")
    servidor.serve_forever()
    servidor.server_close()


if __name__ == "__main__":
    main()
