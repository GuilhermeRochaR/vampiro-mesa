#!/usr/bin/env python3
"""
Oficina da placa de vídeo: um processo só para todas as mesas abertas neste PC.

Antes, cada mesa carregava a própria cópia do FLUX (imagens) e do Whisper (🎤): três mesas abertas prendiam uns 40 GB
de memória e disputavam os 8 GB da placa. Agora as mesas mandam os pedidos para cá e a oficina faz um por vez:

- a fala (🎤) passa na frente: a imagem em andamento pausa entre um passo e outro (transcrever.esperar_vez);
- as imagens alternam entre as mesas (quem foi atendido há mais tempo é o próximo), e os pedidos de fundo
  (o estúdio do catálogo) só andam quando nenhuma mesa espera;
- depois de um tempo sem pedidos, o processo termina e devolve toda a memória.

Quem usa: imagens_local.gerar() e transcrever.transcrever_detalhado(), que passam o pedido para cá sozinhos. A primeira
mesa que precisar abre a oficina; não há nada para ligar à mão. Só atende este PC (127.0.0.1) e pede uma chave que
fica na pasta dela, %LOCALAPPDATA%/MesaDeRPG/oficina/.
"""
import base64
import collections
import http.client
import json
import os
import pathlib
import secrets
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

AQUI = pathlib.Path(__file__).resolve().parent
PASTA = pathlib.Path(os.environ.get("MESA_OFICINA") or
                     pathlib.Path(os.environ.get("LOCALAPPDATA") or pathlib.Path.home()) / "MesaDeRPG" / "oficina")
ESTADO = PASTA / "estado.json"
OCIOSA_SEG = float(os.environ.get("MESA_OFICINA_OCIOSA") or 600)   # sem pedidos por este tempo: fecha e libera a memória
ESPERA_MAX = 3 * 3600          # ninguém espera uma imagem mais que isso
MAX_CORPO = 120 * 1024 * 1024
SERVICO = False                # True só no processo da oficina


class ErroOficina(Exception):
    """Mensagem em português para mostrar ao jogador."""


# ---------------------------------------------------------------- lado das mesas

_abrindo = threading.Lock()
_meu = threading.local()
_pedidos = {}                  # rótulo da imagem (id na mesa) -> id do pedido na oficina
_fila_lida = [0.0, []]
_trava_fila = threading.Lock()


def mesa_atual():
    """Quem pede (para alternar entre as mesas): a pasta das campanhas, que é única por jogo e por perfil."""
    import hashlib
    return hashlib.sha1(str(os.environ.get("MESA_DADOS") or AQUI.parent).lower().encode("utf-8")).hexdigest()[:12]


def rotular(rotulo, fundo=False):
    """Diz de qual imagem da mesa é o próximo pedido desta thread, para a tela mostrar o lugar dela na fila."""
    _meu.rotulo, _meu.fundo = str(rotulo or ""), bool(fundo)


def _pedir(metodo, caminho, corpo=None, espera=5):
    e = json.loads(ESTADO.read_text(encoding="utf-8"))
    c = http.client.HTTPConnection("127.0.0.1", int(e["porta"]), timeout=espera)
    try:
        c.request(metodo, caminho, None if corpo is None else json.dumps(corpo).encode("utf-8"),
                  {"X-Oficina": e["chave"], "Content-Type": "application/json"})
        r = c.getresponse()
        return r.status, json.loads(r.read() or b"{}")
    finally:
        c.close()


FALHAS = (OSError, ValueError, KeyError, http.client.HTTPException)


def estado():
    """O que a oficina está fazendo, ou None se está fechada (nada na memória)."""
    try:
        st, d = _pedir("GET", "/estado", espera=3)
        return d if st == 200 else None
    except FALHAS:
        return None


def abrir():
    """Garante a oficina aberta. Duas mesas ao mesmo tempo: só um processo fica (trava do arquivo)."""
    if estado():
        return
    with _abrindo:
        if estado():
            return
        env = {k: v for k, v in os.environ.items() if not k.startswith("MESA_") or k.startswith(("MESA_OFICINA", "MESA_TESTE"))}
        flags = 0x08000000 if os.name == "nt" else 0       # sem janela
        limite = time.time() + 45
        while time.time() < limite:
            subprocess.Popen([sys.executable, str(AQUI / "oficina.py"), "--servir"], cwd=str(AQUI), env=env,
                             creationflags=flags, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            for _ in range(40):
                time.sleep(0.25)
                if estado():
                    return
        raise ErroOficina("Não consegui abrir a fila da placa de vídeo. Tente de novo daqui a pouco.")


def _enviar(caminho, corpo, espera):
    """Abre a oficina se for preciso e manda o pedido; se ela estava justamente fechando, tenta de novo."""
    for tentativa in range(3):
        abrir()
        try:
            st, d = _pedir("POST", caminho, corpo, espera)
        except FALHAS:
            if tentativa == 2:
                raise ErroOficina("A fila da placa de vídeo parou no meio do pedido. Tente de novo.") from None
            time.sleep(1)
            continue
        if st == 503:                                      # fechando por falta de uso
            time.sleep(1)
            continue
        if d.get("erro"):
            raise ErroOficina(d["erro"])
        return d
    raise ErroOficina("A fila da placa de vídeo não respondeu. Tente de novo.")


def imagem(prompt, tamanho, qualidade, referencias):
    rotulo = getattr(_meu, "rotulo", "")
    ident = secrets.token_hex(8)
    if rotulo:
        _pedidos[rotulo] = ident
    try:
        d = _enviar("/imagem", {"id": ident, "mesa": mesa_atual(), "pid": os.getpid(), "prompt": prompt,
                                "tamanho": tamanho, "qualidade": qualidade, "fundo": getattr(_meu, "fundo", False),
                                "referencias": [base64.b64encode(r).decode("ascii") for r in list(referencias)[:4]]},
                    ESPERA_MAX)
        return base64.b64decode(d["jpeg"])
    finally:
        if rotulo and _pedidos.get(rotulo) == ident:
            _pedidos.pop(rotulo, None)
        _meu.rotulo, _meu.fundo = "", False


def na_frente(rotulo):
    """Quantas imagens saem antes desta (0 = é a vez dela). None: não está na fila."""
    ident = _pedidos.get(str(rotulo))
    if not ident:
        return None
    with _trava_fila:
        if time.time() - _fila_lida[0] > 1.5:              # vários aparelhos perguntam: uma leitura serve a todos
            _fila_lida[:] = [time.time(), (estado() or {}).get("fila", [])]
        fila = _fila_lida[1]
    return fila.index(ident) if ident in fila else None


def voz(dados, vocabulario):
    d = _enviar("/voz", {"audio": base64.b64encode(dados).decode("ascii"), "vocabulario": vocabulario}, 600)
    return d["texto"], bool(d["confiavel"])


def preparar_voz():
    _enviar("/preparar", {}, 10)


# ---------------------------------------------------------------- o processo da oficina

_cond = threading.Condition()
_filas = {False: {}, True: {}}             # pedido de fundo? -> {mesa: fila de pedidos}
_atendida = {}                             # mesa -> quando foi atendida por último
_fazendo = [None]
_vozes = collections.deque()
_ultimo_uso = [time.time()]
_fechando = [False]


def _ordem():
    """Os ids das imagens na ordem em que vão sair (a que está sendo feita vem primeiro). Chamar com _cond."""
    ordem = [_fazendo[0]["id"]] if _fazendo[0] else []
    vez = dict(_atendida)
    agora = time.time()
    for fundo in (False, True):
        filas = {m: list(f) for m, f in _filas[fundo].items() if f}
        n = 0
        while filas:
            m = min(filas, key=lambda x: (vez.get(x, 0), filas[x][0]["chegou"]))
            ordem.append(filas[m].pop(0)["id"])
            n += 1
            vez[m] = agora + n
            if not filas[m]:
                del filas[m]
    return ordem


def _proximo():
    """Tira da fila a próxima imagem (ou None). Chamar com _cond."""
    for fundo in (False, True):
        cheias = [m for m, f in _filas[fundo].items() if f]
        if cheias:
            m = min(cheias, key=lambda x: (_atendida.get(x, 0), _filas[fundo][x][0]["chegou"]))
            p = _filas[fundo][m].popleft()
            if not _filas[fundo][m]:
                del _filas[fundo][m]
            return p
    return None


def _vivo(pid):
    """A mesa que pediu ainda está aberta?"""
    if os.name != "nt" or not pid:
        return True
    import ctypes
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x1000, False, int(pid))
    if not h:
        return False
    codigo = ctypes.c_ulong()
    k.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(codigo))
    k.CloseHandle(ctypes.c_void_p(h))
    return codigo.value == 259                             # STILL_ACTIVE


def _log(msg):
    try:
        with open(PASTA / "oficina.log", "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def _fazer_imagens(gerar):
    """Uma imagem por vez, para sempre."""
    while True:
        with _cond:
            p = _proximo()
            while p is None:
                _cond.wait()
                p = _proximo()
            _fazendo[0] = p
        t = time.time()
        try:
            if not _vivo(p["pid"]):
                p["erro"] = "A mesa fechou."
            else:
                p["jpeg"] = gerar(p["prompt"], p["tamanho"], p["qualidade"], p["referencias"])
                _log(f"imagem da mesa {p['mesa']}: esperou {t - p['chegou']:.1f}s, feita em {time.time() - t:.1f}s"
                     + (" (fundo)" if p["fundo"] else ""))
        except Exception as e:
            _log(f"imagem da mesa {p['mesa']}: {e!r}")
            p["erro"] = str(e)[:300] or "A imagem não saiu."
        with _cond:
            _atendida[p["mesa"]] = _ultimo_uso[0] = time.time()
            _fazendo[0] = None
            p["pronto"].set()


def _na_vez_da_voz(fazer):
    """Uma fala por vez, por ordem de chegada."""
    vez = object()
    with _cond:
        _vozes.append(vez)
        _cond.wait_for(lambda: _vozes[0] is vez)
    try:
        return fazer()
    finally:
        with _cond:
            _vozes.popleft()
            _ultimo_uso[0] = time.time()
            _cond.notify_all()


class _Atendente(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    chave = ""
    motor = None

    def log_message(self, *a):
        pass

    def responder(self, codigo, d):
        corpo = json.dumps(d).encode("utf-8")
        try:
            self.send_response(codigo)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)
        except OSError:
            pass                                           # a mesa fechou enquanto esperava

    def entrou(self):
        if secrets.compare_digest(self.headers.get("X-Oficina", ""), self.chave):
            return True
        self.close_connection = True
        self.responder(403, {"erro": "pedido recusado"})
        return False

    def do_GET(self):
        if not self.entrou():
            return
        with _cond:
            d = {"fila": _ordem(), "falas": len(_vozes)}
        d["voz"] = self.motor.estado_voz()
        self.responder(200, d)

    def do_POST(self):
        if not self.entrou():
            return
        tamanho = int(self.headers.get("Content-Length", 0) or 0)
        if tamanho > MAX_CORPO:
            self.close_connection = True
            self.responder(413, {"erro": "Pedido grande demais."})
            return
        corpo = json.loads(self.rfile.read(tamanho) or b"{}")
        with _cond:
            if _fechando[0]:
                self.responder(503, {})
                return
            _ultimo_uso[0] = time.time()
        try:
            if self.path == "/imagem":
                self.imagem(corpo)
            elif self.path == "/voz":
                audio = base64.b64decode(corpo["audio"])
                texto, ok = _na_vez_da_voz(lambda: self.motor.voz(audio, corpo.get("vocabulario") or ""))
                self.responder(200, {"texto": texto, "confiavel": ok})
            elif self.path == "/preparar":
                self.motor.preparar_voz()
                self.responder(200, {"ok": True})
            else:
                self.responder(404, {"erro": "não sei fazer isso"})
        except Exception as e:
            _log(f"{self.path}: {e!r}")
            self.responder(200, {"erro": str(e)[:300] if isinstance(e, RuntimeError) else
                                 "A placa de vídeo não deu conta deste pedido. Tente de novo."})

    def imagem(self, c):
        p = {"id": str(c["id"]), "mesa": str(c["mesa"]), "pid": int(c.get("pid") or 0), "prompt": str(c["prompt"]),
             "tamanho": c.get("tamanho") or "1536x1024", "qualidade": c.get("qualidade") or "medium",
             "referencias": [base64.b64decode(r) for r in c.get("referencias") or []],
             "fundo": bool(c.get("fundo")), "chegou": time.time(), "pronto": threading.Event()}
        with _cond:
            _filas[p["fundo"]].setdefault(p["mesa"], collections.deque()).append(p)
            _cond.notify_all()
        p["pronto"].wait(ESPERA_MAX)
        if p.get("jpeg"):
            self.responder(200, {"jpeg": base64.b64encode(p["jpeg"]).decode("ascii")})
        else:
            self.responder(200, {"erro": p.get("erro") or "A imagem demorou demais na fila."})


class _Motor:
    """Os modelos de verdade. Só são importados aqui, quando alguém pede."""

    def __init__(self):
        sys.path.insert(0, str(AQUI))
        import imagens_local
        import transcrever
        imagens_local.LOG = PASTA / "imagens.log"
        transcrever.LOG, transcrever.ULTIMA = PASTA / "transcrever.log", PASTA / "ultima-fala.audio"
        self.img, self.tr = imagens_local, transcrever

    def imagem(self, *a):
        return self.img.gerar_aqui(*a)

    def voz(self, dados, vocabulario):
        return self.tr.transcrever_aqui(dados, vocabulario)

    def preparar_voz(self):
        self.tr.preparar_aqui()

    def estado_voz(self):
        return self.tr.estado_aqui()


class _MotorTeste:
    """Nos testes automáticos (MESA_TESTE_OFICINA=segundos): sem placa nem modelos, só a fila."""

    def __init__(self):
        self.seg = float(os.environ["MESA_TESTE_OFICINA"])

    def imagem(self, prompt, *a):
        time.sleep(self.seg)
        if "FALHAR" in prompt:
            raise RuntimeError("falha de teste")
        return b"\xff\xd8" + prompt.encode("utf-8")

    def voz(self, dados, vocabulario):
        time.sleep(self.seg / 4)
        if dados == b"nao e audio":
            raise RuntimeError("Não consegui ler o áudio gravado.")
        if dados.count(0) > len(dados) * 0.9:
            return "", True                                # silêncio
        return f"{len(dados)} bytes; {vocabulario}", True

    def preparar_voz(self):
        pass

    def estado_voz(self):
        return {"pronto": True, "onde": "teste", "erro": ""}


def servir():
    global SERVICO
    SERVICO = True
    sys.modules.setdefault("oficina", sys.modules[__name__])   # imagens_local e transcrever veem que estão na oficina
    PASTA.mkdir(parents=True, exist_ok=True)
    trava = open(PASTA / "trava", "a+b")
    try:
        if os.name == "nt":
            import msvcrt
            trava.seek(0)
            msvcrt.locking(trava.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(trava, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return                                             # já há uma oficina aberta
    motor = _MotorTeste() if os.environ.get("MESA_TESTE_OFICINA") else _Motor()
    _Atendente.motor, _Atendente.chave = motor, secrets.token_urlsafe(24)
    threading.Thread(target=_fazer_imagens, args=(motor.imagem,), daemon=True).start()
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), _Atendente)
    servidor.daemon_threads = True
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    tmp = ESTADO.with_suffix(".tmp")
    tmp.write_text(json.dumps({"porta": servidor.server_address[1], "chave": _Atendente.chave, "pid": os.getpid()}),
                   encoding="utf-8")
    os.replace(tmp, ESTADO)
    _log("aberta")
    while True:
        time.sleep(min(5, OCIOSA_SEG / 4))
        with _cond:
            parada = not _fazendo[0] and not _vozes and not any(_filas[f] for f in _filas)
            if parada and time.time() - _ultimo_uso[0] > OCIOSA_SEG:
                _fechando[0] = True
                break
    ESTADO.unlink(missing_ok=True)
    _log("fechada por falta de uso (memória liberada)")
    time.sleep(0.5)                                        # quem chegou agora recebe o 503 e abre outra
    os._exit(0)                                            # encerra na hora, com os modelos juntos


if __name__ == "__main__":
    if "--servir" in sys.argv:
        servir()
    else:
        print(json.dumps(estado() or "fechada", ensure_ascii=False, indent=1))
