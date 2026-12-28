#!/usr/bin/env python3
"""
Trilha sonora de fundo da mesa: toca músicas em loop, em volume baixo, e troca com transição suave
quando o clima da cena muda.

As músicas ficam em ferramentas/trilha/<clima>/ (mp3, ogg, wav ou flac). Cada pasta é um clima
(a lista de cada jogo está em CLIMAS, no sistema.py; no Vampiro: calmo, misterio, tensao, medo, combate,
triste, natureza, cidade, sagrado, elisio). Pode criar outras pastas à vontade: o nome da pasta é o nome do clima.
Se a pasta de um clima estiver vazia, usa a "reserva" definida em ferramentas/trilha/config.json.

Uso:
  py -3.12 ferramentas/trilha.py medo          # troca para o clima "medo" (abre o tocador se preciso)
  py -3.12 ferramentas/trilha.py --parar       # silencia com fade (o tocador continua aberto)
  py -3.12 ferramentas/trilha.py --volume 0.2  # volume de 0 a 1 (fica salvo no config.json)
  py -3.12 ferramentas/trilha.py --listar      # mostra os climas e quantas faixas cada um tem
  py -3.12 ferramentas/trilha.py --estado      # o que está tocando agora
  py -3.12 ferramentas/trilha.py --desligar    # desliga a trilha da campanha (em todos os aparelhos) e fecha o tocador
  py -3.12 ferramentas/trilha.py --fechar      # só fecha o tocador do PC (a campanha continua com a trilha)

Com a interface aberta, o PC só toca quando a mesa está na tela dele e foi nele o último toque: quem joga de
outro lugar ouve no próprio aparelho, e o PC de casa fica em silêncio.

Pedir o mesmo clima que já está tocando não reinicia a música.
Com mais de uma faixa na pasta, ao fim de cada faixa entra outra da mesma pasta (com transição).
Erros do tocador em segundo plano: campanha/trilha.log.

O clima pedido fica anotado em ferramentas/trilha/estado.json: a interface toca a mesma trilha nos celulares
dos jogadores (cada um liga, desliga e ajusta o volume no próprio aparelho). Se a configuração da mesa
desligar "Tocar a trilha no PC", este script só anota o clima e não abre o tocador do PC.
"""
import json
import os
import pathlib
import random
import socket
import subprocess
import sys
import tempfile
import threading
import time

AQUI = pathlib.Path(__file__).resolve().parent
RAIZ = pathlib.Path(os.environ.get("MESA_DADOS") or AQUI.parent)   # dados da mesa (MESA_DADOS: perfil do menu)
PASTA = AQUI / "trilha"
CONFIG = PASTA / "config.json"
ESTADO = PASTA / "estado.json"           # clima atual, lido pela interface (trilha nos aparelhos)
if os.environ.get("MESA_DADOS"):
    ESTADO = RAIZ / ".trilha-estado.json"   # cada perfil do menu tem o seu clima (não toca nos aparelhos dos outros)
CONVIDADO = bool(os.environ.get("MESA_CONVIDADO"))   # mesa de um convidado (menu principal): nunca toca no PC do dono
CONFIG_MESA = AQUI / "config-interface.json"
ULTIMO = RAIZ / "campanha" / ".trilha-clima"   # último clima desta campanha (a mesa retoma ao reabrir)
sys.path.insert(0, str(AQUI))
import sistema  # noqa: E402  climas do jogo (Vampiro, Lobisomem, Cthulhu)
CLIMA_INICIAL = sistema.CLIMA_INICIAL          # campanha sem clima anotado ainda
LOG = RAIZ / "campanha" / "trilha.log"
PORTA = int(os.environ.get("TRILHA_PORTA") or 0) or 47322 + (sistema.PORTA - 8765)         # cada jogo tem o seu tocador (dá para abrir duas mesas)
MUDA = pathlib.Path(tempfile.gettempdir()) / f"mesa-trilha-{PORTA}-muda"   # a mesa avisa: ninguém está jogando neste PC
TAXA = 44100
EXT = {".mp3", ".ogg", ".wav", ".flac"}
CLIMAS = sistema.CLIMAS

CONFIG_PADRAO = {
    "volume": 0.18,
    "fade_segundos": 3.0,
    "reserva": dict(sistema.RESERVA_TRILHA),
}


def ler_config():
    cfg = dict(CONFIG_PADRAO)
    try:
        cfg.update(json.loads(CONFIG.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    # climas novos do jogo ganham a reserva padrão mesmo que o config.json seja de antes deles
    cfg["reserva"] = {**sistema.RESERVA_TRILHA, **(cfg.get("reserva") or {})}
    return cfg


def salvar_config(cfg):
    PASTA.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def anotar_estado(clima):
    """Anota o clima atual ("" = silêncio) para a interface tocar o mesmo nos aparelhos."""
    try:
        PASTA.mkdir(parents=True, exist_ok=True)
        tmp = ESTADO.with_suffix(".tmp")
        tmp.write_text(json.dumps({"clima": clima, "hora": time.time()}, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, ESTADO)
    except OSError:
        pass


def lembrar(clima):
    """Anota na campanha o último clima ("desligada" = o jogador pediu sem música)."""
    try:
        ULTIMO.parent.mkdir(parents=True, exist_ok=True)
        tmp = ULTIMO.with_suffix(".tmp")
        tmp.write_text(clima, encoding="utf-8")
        os.replace(tmp, ULTIMO)
    except OSError:
        pass


def clima_para_retomar():
    """O clima com que a campanha volta a tocar ("" = trilha desligada pelo jogador)."""
    try:
        c = ULTIMO.read_text(encoding="utf-8").strip()
    except OSError:
        c = ""
    if c == "desligada":
        return ""
    return c if c in CLIMAS else CLIMA_INICIAL


def toca_no_pc():
    if CONVIDADO:
        return False
    try:
        return json.loads(CONFIG_MESA.read_text(encoding="utf-8")).get("trilha_no_pc", True) is not False
    except (OSError, ValueError):
        return True


def calar_pc(sim):
    """A interface mantém este aviso enquanto se joga de outro lugar: o tocador que abrir já começa em silêncio."""
    try:
        if sim:
            MUDA.write_text("1", encoding="utf-8")
        else:
            MUDA.unlink(missing_ok=True)
    except OSError:
        pass


def calado():
    try:
        return time.time() - MUDA.stat().st_mtime < 20     # aviso velho não vale (a mesa já fechou)
    except OSError:
        return False


def normalizar(clima):
    import unicodedata
    clima = unicodedata.normalize("NFKD", clima.strip().lower())
    return "".join(c for c in clima if not unicodedata.combining(c))


def faixas(clima):
    pasta = PASTA / clima
    if not pasta.is_dir():
        return []
    return sorted(p for p in pasta.iterdir() if p.suffix.lower() in EXT)


def resolver(clima, cfg):
    """Devolve (clima_usado, faixas), seguindo as reservas se a pasta estiver vazia."""
    vistos = set()
    while clima and clima not in vistos:
        vistos.add(clima)
        lista = faixas(clima)
        if lista:
            return clima, lista
        clima = cfg.get("reserva", {}).get(clima)
    return None, []


# ---------------------------------------------------------------- tocador (segundo plano)

def carregar(caminho):
    import numpy as np
    import soundfile as sf
    dados, taxa = sf.read(str(caminho), dtype="float32", always_2d=True)
    dados = np.repeat(dados, 2, axis=1) if dados.shape[1] == 1 else dados[:, :2]
    if taxa != TAXA:
        n = int(len(dados) * TAXA / taxa)
        x = np.linspace(0, len(dados) - 1, n)
        base = np.arange(len(dados))
        dados = np.stack([np.interp(x, base, dados[:, c]) for c in range(2)], axis=1)
    return np.ascontiguousarray(dados, dtype=np.float32)


class Tocador:
    def __init__(self, cfg):
        self.cfg = cfg
        self.volume = float(cfg["volume"])
        self.fade = max(0.2, float(cfg["fade_segundos"]))
        self.trava = threading.Lock()
        self.camadas = []          # cada uma: dados, pos, ganho, alvo, nome
        self.clima = None          # clima pedido
        self.clima_usado = None    # clima de onde vêm as faixas (após reserva)
        self.faixa = None
        self.trocando = False
        self.pausado = calado()    # a mesa não está na tela do PC, ou se joga de fora: para onde está e volta dali

    # chamado pelo áudio, em tempo real
    def callback(self, saida, frames, _tempo, _status):
        import numpy as np
        saida.fill(0)
        if self.pausado:
            return
        passo = 1.0 / (self.fade * TAXA)
        with self.trava:
            vivas = []
            for c in self.camadas:
                d = c["dados"]
                idx = (c["pos"] + np.arange(frames)) % len(d)
                sentido = 1.0 if c["alvo"] > c["ganho"] else -1.0
                g = c["ganho"] + sentido * passo * np.arange(1, frames + 1)
                g = np.clip(g, min(c["ganho"], c["alvo"]), max(c["ganho"], c["alvo"]))
                saida += d[idx] * (g * self.volume)[:, None]
                c["ganho"] = float(g[-1])
                c["pos"] = int((c["pos"] + frames) % len(d))
                if c["alvo"] > 0 or c["ganho"] > 0:
                    vivas.append(c)
            self.camadas = vivas

    def entrar(self, caminho):
        dados = carregar(caminho)
        with self.trava:
            for c in self.camadas:
                c["alvo"] = 0.0
            self.camadas.append({"dados": dados, "pos": 0, "ganho": 0.0, "alvo": 1.0,
                                 "nome": caminho.name})
            self.faixa = caminho

    def mudar(self, clima):
        clima = normalizar(clima)
        usado, lista = resolver(clima, self.cfg)
        if clima == self.clima and self.faixa is not None:
            return f"Já tocando: {self.clima} ({self.faixa.name})."
        self.clima = clima
        if not lista:
            self.silenciar(manter_clima=True)
            return f"Sem faixas para '{clima}' (nem nas reservas): silêncio."
        self.clima_usado = usado
        escolha = random.choice([p for p in lista if p != self.faixa] or lista)
        self.entrar(escolha)
        extra = f" (reserva de '{clima}')" if usado != clima else ""
        return f"Tocando {usado}{extra}: {escolha.name}"

    def silenciar(self, manter_clima=False):
        with self.trava:
            for c in self.camadas:
                c["alvo"] = 0.0
            self.faixa = None
        if not manter_clima:
            self.clima = None
        return "Trilha silenciada."

    def vigiar(self):
        """Perto do fim de uma faixa, emenda outra da mesma pasta (se houver mais de uma)."""
        while True:
            time.sleep(0.5)
            try:
                with self.trava:
                    ativa = next((c for c in self.camadas if c["alvo"] > 0), None)
                    resta = (len(ativa["dados"]) - ativa["pos"]) / TAXA if ativa else None
                if ativa is None or self.trocando or resta > self.fade + 0.6:
                    continue
                lista = faixas(self.clima_usado or "")
                outras = [p for p in lista if p != self.faixa]
                if outras:
                    self.trocando = True
                    self.entrar(random.choice(outras))
                    self.trocando = False
            except Exception:
                self.trocando = False
                registrar_erro()


def registrar_erro():
    import traceback
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + traceback.format_exc() + "\n")


def servidor(clima_inicial):
    import sounddevice as sd
    tocador = Tocador(ler_config())
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", PORTA))
    srv.listen(5)
    with sd.OutputStream(samplerate=TAXA, channels=2, dtype="float32", callback=tocador.callback):
        threading.Thread(target=tocador.vigiar, daemon=True).start()
        if clima_inicial:
            try:
                tocador.mudar(clima_inicial)
            except Exception:
                registrar_erro()
        while True:
            con, _ = srv.accept()
            with con:
                try:
                    pedido = json.loads(con.makefile(encoding="utf-8").readline())
                    cmd = pedido.get("cmd")
                    if cmd == "clima":
                        resposta = tocador.mudar(pedido["clima"])
                    elif cmd == "parar":
                        resposta = tocador.silenciar()
                    elif cmd == "pausar":
                        tocador.pausado = bool(pedido.get("sim"))
                        resposta = "Pausada." if tocador.pausado else "Tocando."
                    elif cmd == "volume":
                        tocador.volume = float(pedido["volume"])
                        resposta = f"Volume: {tocador.volume:.2f}"
                    elif cmd == "estado":
                        nome = tocador.faixa.name if tocador.faixa else "nada"
                        resposta = f"Clima: {tocador.clima or '-'} | faixa: {nome} | volume: {tocador.volume:.2f}"
                    elif cmd == "desligar":
                        con.sendall("Tocador fechado.\n".encode("utf-8"))
                        return
                    else:
                        resposta = "Comando desconhecido."
                except Exception as e:
                    registrar_erro()
                    resposta = f"Erro: {e}"
                con.sendall((resposta + "\n").encode("utf-8"))


# ---------------------------------------------------------------- linha de comando

def enviar(pedido, espera=8.0):
    try:
        with socket.create_connection(("127.0.0.1", PORTA), timeout=espera) as s:
            s.sendall((json.dumps(pedido, ensure_ascii=False) + "\n").encode("utf-8"))
            return s.makefile(encoding="utf-8").readline().strip() or "(sem resposta)"
    except OSError:
        return None


def abrir_servidor(clima):
    exe = pathlib.Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        kwargs["creationflags"] = 0x00000008 | 0x00000200  # DETACHED_PROCESS | NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen([str(pyw if pyw.exists() else exe), str(AQUI / "trilha.py"),
                      "--servidor", clima or ""], **kwargs)


def listar():
    cfg = ler_config()
    if not PASTA.is_dir():
        print("Pasta ferramentas/trilha/ não existe.")
        return
    for pasta in sorted(p for p in PASTA.iterdir() if p.is_dir()):
        n = len(faixas(pasta.name))
        usado, _ = resolver(pasta.name, cfg)
        nota = "" if n else (f"  -> vazia, usa '{usado}'" if usado else "  -> vazia (silêncio)")
        print(f"{pasta.name:<10} {n} faixa(s){nota}")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return
    if args[0] == "--servidor":
        try:
            servidor(args[1] if len(args) > 1 else "")
        except Exception:
            registrar_erro()
        return
    if args[0] == "--listar":
        listar()
        return
    if args[0] == "--parar":
        anotar_estado("")
        print(enviar({"cmd": "parar"}) or "Tocador não estava aberto.")
        return
    if args[0] == "--fechar":                       # a mesa fechou: fecha o tocador do PC, sem mudar a escolha da campanha
        anotar_estado("")
        print(enviar({"cmd": "desligar"}) or "Tocador não estava aberto.")
        return
    if args[0] == "--desligar":
        anotar_estado("")
        lembrar("desligada")
        print(enviar({"cmd": "desligar"}) or "Tocador não estava aberto.")
        return
    if args[0] == "--estado":
        print(enviar({"cmd": "estado"}) or "Tocador fechado.")
        return
    if args[0] == "--volume":
        vol = max(0.0, min(1.0, float(args[1])))
        cfg = ler_config()
        cfg["volume"] = vol
        salvar_config(cfg)
        print(enviar({"cmd": "volume", "volume": vol}) or f"Volume salvo: {vol:.2f}")
        return

    clima = normalizar(args[0])
    anotar_estado(clima)
    if clima in CLIMAS:
        lembrar(clima)
    if not toca_no_pc():
        enviar({"cmd": "parar"}, espera=2.0)        # se o tocador do PC estava aberto, silencia
        usado, lista = resolver(clima, ler_config())
        print(f"Trilha: {usado or clima} (só nos aparelhos dos jogadores; o PC está sem trilha)."
              if lista else f"Sem faixas para '{clima}': silêncio.")
        return
    resposta = enviar({"cmd": "clima", "clima": clima})
    if resposta is not None:
        print(resposta)
        return
    usado, lista = resolver(clima, ler_config())
    if not lista:
        print(f"Sem faixas para '{clima}' (coloque músicas em ferramentas/trilha/{clima}/). Silêncio.")
        return
    abrir_servidor(clima)
    extra = f" (reserva de '{clima}')" if usado != clima else ""
    print(f"Abrindo o tocador: {usado}{extra}.")


if __name__ == "__main__":
    main()
