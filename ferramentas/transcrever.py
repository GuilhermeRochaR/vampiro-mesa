#!/usr/bin/env python3
"""
Transcrição do 🎤 da interface no PC do anfitrião: cada aparelho grava a fala e manda o áudio para cá;
o Whisper (faster-whisper, na placa de vídeo se houver) transcreve e só o texto volta.

Quem carrega o modelo é a oficina (oficina.py), um processo só para todas as mesas abertas: as funções daqui mandam o
áudio para lá; as que terminam em _aqui são as que ela usa. O modelo entra na memória na primeira vez que alguém aperta
o 🎤 e sai depois de um tempo sem uso. Um áudio por vez: se dois jogadores falarem juntos, o segundo espera.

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


def estado_aqui():
    return {"pronto": _modelo is not None, "onde": _onde, "erro": _erro}


def estado():
    """Se dá para usar o 🎤 e se o modelo já está carregado na oficina."""
    if not disponivel():
        return {"disponivel": False, "pronto": False, "onde": "", "erro": ""}
    import oficina
    return dict({"pronto": False, "onde": "", "erro": ""}, **((oficina.estado() or {}).get("voz") or {}), disponivel=True)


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
    """Pede à oficina para carregar o modelo (chamado quando alguém aperta o 🎤: carrega enquanto a pessoa fala)."""
    if not disponivel():
        return

    def pedir():
        import oficina
        try:
            oficina.preparar_voz()
        except oficina.ErroOficina as e:
            log(f"não preparei o Whisper: {e}")
    threading.Thread(target=pedir, daemon=True).start()


def preparar_aqui():
    """Começa a carregar o modelo em segundo plano."""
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
    dados = pathlib.Path(os.environ.get("MESA_DADOS") or AQUI.parent)
    camp = dados / "campanha"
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
    for f in (dados / "personagens").glob("*.md"):
        if f.name != "ficha-modelo.md":
            m = re.search(r"^#\s*(?:Ficha\s*[—-]\s*)?(.+)$", f.read_text(encoding="utf-8"), re.M)
            if m:
                nomes.append(m.group(1))
    nomes = [re.sub(r"[\"()/]", " ", n).strip() for n in nomes if n.strip() != "Nome"]
    extra = ", ".join(dict.fromkeys(" ".join(n.split()) for n in nomes if n))[:400]
    return base + (" " + extra + "." if extra else "")


ULTIMA = AQUI / "ultima-fala.audio"    # fora do Git (.gitignore); só a última, sobrescrita a cada fala

# Quando não entende o áudio, o Whisper tenta de novo com mais "criatividade" (temperatura): a 0,6 ou mais ele
# passa a inventar frases que ninguém disse. Melhor ficar com a tentativa mais fiel ao som.
TEMPERATURAS = (0.0, 0.2, 0.4)


def _nivelar(audio):
    """Microfone baixo (outro PC, headset longe da boca): sobe o volume até um nível bom, no máximo 20 vezes.
    Devolve (áudio, descrição do nível original para o log)."""
    import numpy as np
    pico = float(np.max(np.abs(audio))) or 1e-9
    rms = float(np.sqrt(np.mean(audio ** 2))) or 1e-9
    nivel = f"volume {20 * np.log10(rms):.0f} dBFS (pico {20 * np.log10(pico):.0f})"
    ganho = min(0.9 / pico, 20.0)
    if ganho > 1.5:
        audio = (audio * ganho).astype(np.float32)
        nivel += f", ampliado {ganho:.1f}x"
    return audio, nivel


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


# Abaixo disso (média do log da probabilidade de cada trecho) o Whisper praticamente adivinhou: áudio com muito ruído,
# microfone errado ou longe. Com fala limpa fica perto de 0; nos testes com ruído forte, perto de -1.
CONFIANCA_MINIMA = -0.7


def transcrever(dados):
    """Áudio (webm/ogg/mp4/wav, como o navegador gravou) → texto. Levanta RuntimeError com uma mensagem para o jogador."""
    return transcrever_detalhado(dados)[0]


def transcrever_detalhado(dados):
    """Como transcrever(), mas devolve (texto, confiável): confiável = False quando o áudio chegou ruim demais."""
    if not disponivel():
        raise RuntimeError("O Whisper não está instalado no PC do anfitrião.")
    import oficina
    try:
        return oficina.voz(dados, vocabulario())
    except oficina.ErroOficina as e:
        raise RuntimeError(str(e)) from None


def transcrever_aqui(dados, vocab=""):
    """Transcreve neste processo (só a oficina chama; ou o teste pela linha de comando)."""
    import numpy as np
    try:
        audio = decodificar(dados)
    except Exception as e:
        log(f"áudio ilegível ({len(dados)} bytes): {e}")
        raise RuntimeError("Não consegui ler o áudio gravado.")
    try:
        ULTIMA.write_bytes(dados)                  # a última gravação, para analisar quando a transcrição sai estranha
    except OSError:
        pass
    if len(audio) < 16000 * 0.4 or float(np.sqrt(np.mean(audio ** 2))) < 0.0008:
        return "", True                            # curto demais ou só silêncio
    audio, nivel = _nivelar(audio)
    global _na_fila
    with _vez:
        _na_fila += 1
    try:
        modelo = _carregar()
        t = time.time()
        with _usando:
            segs, _ = modelo.transcribe(audio, language="pt", beam_size=5, vad_filter=True,
                                        initial_prompt=vocab, condition_on_previous_text=False,
                                        temperature=TEMPERATURAS)
            segs = list(segs)
            txt = " ".join(s.text.strip() for s in segs).strip()
    finally:
        with _vez:
            _na_fila -= 1
            _vez.notify_all()
    conf = min((s.avg_logprob for s in segs), default=0.0)
    temp = max((s.temperature for s in segs), default=0.0)
    log(f"{len(audio) / 16000:.1f}s de fala transcritos em {time.time() - t:.1f}s · {nivel} · "
        f"confiança {conf:.2f} · temperatura {temp:.1f} · {txt!r}")
    if any(h in txt.lower() for h in ALUCINACOES):
        txt = ""
    return txt, not txt or conf >= CONFIANCA_MINIMA


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    print(transcrever_aqui(pathlib.Path(sys.argv[1]).read_bytes(), vocabulario())[0])
