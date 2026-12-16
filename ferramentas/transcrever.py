#!/usr/bin/env python3
"""
Transcrição do 🎤 da interface no PC do anfitrião: cada aparelho grava a fala e manda o áudio para cá;
o Whisper (faster-whisper, na placa de vídeo se houver) transcreve e só o texto volta.

O modelo é carregado uma vez, na primeira vez que alguém aperta o 🎤 (ou com preparar()), e fica na memória.
Um áudio por vez: se dois jogadores falarem juntos, o segundo espera o primeiro terminar.

Teste rápido (na pasta da mesa):
  py -3.12 ferramentas/transcrever.py gravacao.webm
"""
import importlib.util
import io
import os
import pathlib
import sys
import threading
import time

AQUI = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

MODELO = "large-v3-turbo"
LOG = AQUI / "transcrever.log"

_modelo = None
_onde = ""
_erro = ""
_carregando = threading.Lock()   # só uma carga do modelo
_usando = threading.Lock()       # um áudio por vez na GPU
_vez = threading.Condition()     # a fala tem prioridade na placa: as imagens offline pausam enquanto houver áudio
_na_fila = 0


def esperar_vez():
    """Chamado pelas imagens offline (imagens_local) entre um passo e outro: se há fala para transcrever, a imagem
    pausa até o texto sair. Sem isso as duas disputam os 8 GB da placa, a memória transborda para a RAM e tudo
    fica umas 10 vezes mais lento (7 s de fala chegaram a levar 108 s)."""
    with _vez:
        if not _na_fila:
            return
        try:
            import torch
            torch.cuda.empty_cache()
        except Exception:
            pass
        _vez.wait_for(lambda: _na_fila == 0, timeout=180)


def log(msg):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def disponivel():
    """O Whisper está instalado neste PC? (Instalar: Configurar → Microfone (Whisper), ou instalar_modelos.py whisper)"""
    return importlib.util.find_spec("faster_whisper") is not None


def estado():
    return {"disponivel": disponivel(), "pronto": _modelo is not None, "onde": _onde, "erro": _erro}


def _carregar():
    global _modelo, _onde, _erro
    with _carregando:
        if _modelo is not None:
            return _modelo
        try:
            import torch  # a DLL do cuBLAS/cuDNN vem junto com o PyTorch CUDA
            os.add_dll_directory(str(pathlib.Path(torch.__file__).parent / "lib"))
        except Exception:
            pass
        from faster_whisper import WhisperModel
        import numpy as np
        t = time.time()
        try:
            m = WhisperModel(MODELO, device="cuda", compute_type="float16")
            m.transcribe(np.zeros(16000, dtype=np.float32), language="pt")  # aquece a GPU
            _onde = "placa de vídeo"
        except Exception as e:
            log(f"GPU indisponível, usando o processador: {e}")
            m = WhisperModel("small", device="cpu", compute_type="int8")
            _onde = "processador (small)"
        _modelo, _erro = m, ""
        log(f"Whisper {MODELO} carregado em {time.time() - t:.1f}s ({_onde})")
        return m


def preparar():
    """Começa a carregar o modelo em segundo plano (chamado quando alguém aperta o 🎤: carrega enquanto a pessoa fala)."""
    global _erro
    if _modelo is not None or not disponivel() or _carregando.locked():
        return

    def carga():
        global _erro
        try:
            _carregar()
        except Exception as e:
            _erro = str(e)
            log(f"erro ao carregar o Whisper: {e}")
    threading.Thread(target=carga, daemon=True).start()


def vocabulario():
    """Termos do jogo + nomes da campanha em andamento (cidade, NPCs, locais, personagem), para o Whisper acertar."""
    try:
        import sistema
        base = sistema.VOCABULARIO
    except Exception:
        base = ""
    try:
        return _nomes_da_campanha(base)
    except Exception:
        return base


def _nomes_da_campanha(base):
    import re
    camp = AQUI.parent / "campanha"
    nomes = []
    try:
        m = re.search(r"^- Cidade e época:[ \t]*(.+)$", (camp / "cronica.md").read_text(encoding="utf-8"), re.M)
        if m:
            nomes.append(m.group(1).split(".")[0])
    except OSError:
        pass
    for arq in (camp / "npcs.md", camp / "locais.md"):
        try:
            nomes += re.findall(r"^##\s+(.+)$", arq.read_text(encoding="utf-8"), re.M)
        except OSError:
            pass
    for f in (AQUI.parent / "personagens").glob("*.md"):
        if f.name != "ficha-modelo.md":
            m = re.search(r"^#\s*(?:Ficha\s*[—-]\s*)?(.+)$", f.read_text(encoding="utf-8"), re.M)
            if m:
                nomes.append(m.group(1))
    nomes = [re.sub(r"[\"()/]", " ", n).strip() for n in nomes if n.strip() != "Nome"]
    extra = ", ".join(dict.fromkeys(" ".join(n.split()) for n in nomes if n))[:400]
    return base + (" " + extra + "." if extra else "")


# Frases que o Whisper costuma "inventar" no silêncio.
ALUCINACOES = ("legendas pela comunidade", "amara.org", "obrigado por assistir", "inscreva-se",
               "legendado por", "transcrição por")


def decodificar(dados):
    """Áudio em qualquer formato que o navegador grave → float32 mono a 16 kHz.
    Direto pelo PyAV (o decode_audio do faster-whisper quebra com o PyAV 15 ou mais novo)."""
    import av
    import numpy as np
    pedacos = []
    with av.open(io.BytesIO(dados), mode="r") as c:
        res = av.AudioResampler(format="s16", layout="mono", rate=16000)
        for quadro in c.decode(audio=0):
            for q in res.resample(quadro):
                pedacos.append(q.to_ndarray().reshape(-1))
        for q in res.resample(None):
            pedacos.append(q.to_ndarray().reshape(-1))
    if not pedacos:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(pedacos).astype(np.float32) / 32768.0


def transcrever(dados):
    """Áudio (webm/ogg/mp4/wav, como o navegador gravou) → texto. Levanta RuntimeError com uma mensagem para o jogador."""
    if not disponivel():
        raise RuntimeError("O Whisper não está instalado no PC do anfitrião.")
    import numpy as np
    try:
        audio = decodificar(dados)
    except Exception as e:
        log(f"áudio ilegível ({len(dados)} bytes): {e}")
        raise RuntimeError("Não consegui ler o áudio gravado.")
    if len(audio) < 16000 * 0.4 or float(np.sqrt(np.mean(audio ** 2))) < 0.0008:
        return ""                                  # curto demais ou só silêncio
    global _na_fila
    with _vez:
        _na_fila += 1
    try:
        modelo = _carregar()
        t = time.time()
        with _usando:
            segs, _ = modelo.transcribe(audio, language="pt", beam_size=5, vad_filter=True,
                                        initial_prompt=vocabulario(), condition_on_previous_text=False)
            txt = " ".join(s.text.strip() for s in segs).strip()
    finally:
        with _vez:
            _na_fila -= 1
            _vez.notify_all()
    log(f"{len(audio) / 16000:.1f}s de fala transcritos em {time.time() - t:.1f}s")
    if any(h in txt.lower() for h in ALUCINACOES):
        txt = ""
    return txt


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    print(transcrever(pathlib.Path(sys.argv[1]).read_bytes()))
