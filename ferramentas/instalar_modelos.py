#!/usr/bin/env python3
"""
Baixa e instala os modelos de IA local da mesa (tudo roda no PC, sem internet depois de baixado).

Componentes:
  kokoro      Voz do Narrador, leve (roda em qualquer PC)                       ~1 GB
  whisper     Microfone: transcreve a sua fala (Whisper)                       ~1 a 3 GB
  chatterbox  Voz do Narrador natural, com emoção (só placa NVIDIA, ~4 GB VRAM) ~6 GB

Uso:
  py -3.12 ferramentas/instalar_modelos.py kokoro whisper   # instala esses
  py -3.12 ferramentas/instalar_modelos.py --status         # mostra o que já está instalado (JSON)

Quem usa: o instalador da mesa e a tela de configurações da interface (⚙).
Andamento em ferramentas/modelos.log; o componente em andamento fica em ferramentas/.modelos-estado.json.
"""
import ctypes
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time

AQUI = pathlib.Path(__file__).resolve().parent
LOG = AQUI / "modelos.log"
ESTADO = AQUI / ".modelos-estado.json"
VENV_CB = AQUI / ".venv-chatterbox"
PY_CB = VENV_CB / "Scripts" / "python.exe"
PRONTO_CB = VENV_CB / ".pronto"
REQ_CB = AQUI / "requisitos" / "chatterbox.txt"
TORCH_CUDA = "https://download.pytorch.org/whl/cu128"
SEM_JANELA = 0x08000000 if os.name == "nt" else 0

COMPONENTES = {
    "kokoro": {"nome": "Voz do Narrador (Kokoro)", "tamanho": "~1 GB",
               "descricao": "Voz leve, roda em qualquer PC."},
    "whisper": {"nome": "Microfone (Whisper)", "tamanho": "~1 a 3 GB",
                "descricao": "Fale em vez de digitar: aperte F9 para gravar."},
    "chatterbox": {"nome": "Voz natural (Chatterbox)", "tamanho": "~6 GB",
                   "descricao": "Voz com emoção de verdade. Precisa de placa de vídeo NVIDIA.", "nvidia": True},
}


# ---------------------------------------------------------------- situação

def tem_nvidia():
    exe = shutil.which("nvidia-smi")
    if not exe:
        return False
    try:
        return subprocess.run([exe, "-L"], capture_output=True, timeout=10,
                              creationflags=SEM_JANELA).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def tem_modulo(nome):
    return importlib.util.find_spec(nome) is not None


def venv_chatterbox():
    """O ambiente pronto do Chatterbox: o desta mesa ou, se ela não tiver, o de outra mesa na mesma pasta
    (Vampiro, Lobisomem e Cthulhu lado a lado usam o mesmo, sem baixar ~5 GB de novo). None se não houver."""
    if PRONTO_CB.exists():
        return VENV_CB
    try:
        for pronto in sorted(AQUI.parent.parent.glob("*/ferramentas/.venv-chatterbox/.pronto")):
            if (pronto.parent / "Scripts" / "python.exe").exists():
                return pronto.parent
    except OSError:
        pass
    return None


def instalado(comp):
    if comp == "kokoro":
        return tem_modulo("kokoro") and tem_modulo("sounddevice")
    if comp == "whisper":
        return tem_modulo("faster_whisper") and tem_modulo("keyboard")
    if comp == "chatterbox":
        return venv_chatterbox() is not None
    return False


def processo_vivo(pid):
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    codigo = ctypes.c_ulong()
    ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(codigo))
    ctypes.windll.kernel32.CloseHandle(h)
    return codigo.value == 259   # STILL_ACTIVE


def em_andamento():
    try:
        e = json.loads(ESTADO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return e if processo_vivo(int(e.get("pid", 0))) else None


def status():
    nvidia = tem_nvidia()
    rodando = em_andamento()
    try:
        log = LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-12:]
    except OSError:
        log = []
    return {
        "nvidia": nvidia,
        "rodando": rodando.get("componente") if rodando else None,
        "log": log,
        "componentes": [dict(c, id=k, instalado=instalado(k), disponivel=nvidia or not c.get("nvidia"))
                        for k, c in COMPONENTES.items()],
    }


# ---------------------------------------------------------------- instalação

def dizer(msg):
    linha = time.strftime("%H:%M:%S ") + msg
    print(linha, flush=True)


def rodar(args, **kw):
    dizer("> " + " ".join(str(a) for a in args[:6]) + (" …" if len(args) > 6 else ""))
    r = subprocess.run([str(a) for a in args], **kw)
    if r.returncode != 0:
        raise RuntimeError(f"o comando falhou (código {r.returncode})")


def pip(python, *pacotes):
    rodar([python, "-m", "pip", "install", "--disable-pip-version-check", "--progress-bar", "off", *pacotes])


def torch_cuda(python):
    """Na placa NVIDIA, o PyTorch com CUDA (a versão comum do pip só usa o processador)."""
    teste = subprocess.run([str(python), "-c", "import torch,sys; sys.exit(0 if torch.cuda.is_available() else 1)"],
                           capture_output=True, creationflags=SEM_JANELA)
    if teste.returncode == 0:
        return
    dizer("Instalando o PyTorch com CUDA (placa NVIDIA; ~3 GB, demora)…")
    pip(python, "torch", "torchaudio", "--index-url", TORCH_CUDA)


def instalar_kokoro():
    py = sys.executable
    if tem_nvidia():
        torch_cuda(py)
    dizer("Instalando o Kokoro…")
    pip(py, "kokoro", "soundfile", "sounddevice")
    dizer("Baixando as vozes (Kokoro-82M)…")
    rodar([py, "-c",
           "from kokoro import KPipeline\n"
           "p = KPipeline(lang_code='p', repo_id='hexgrad/Kokoro-82M')\n"
           "for v in ('pm_alex', 'pm_santa', 'pf_dora'):\n"
           "    list(p('Olá.', voice=v))\n"])


def instalar_whisper():
    py = sys.executable
    nvidia = tem_nvidia()
    if nvidia:
        torch_cuda(py)
    dizer("Instalando o Whisper (faster-whisper)…")
    pip(py, "faster-whisper", "keyboard", "sounddevice")
    modelo = "large-v3-turbo" if nvidia else "small"   # sem NVIDIA o microfone usa o "small" (veja microfone.py)
    dizer(f"Baixando o modelo do Whisper ({modelo})…")
    rodar([py, "-c", f"from faster_whisper.utils import download_model; download_model('{modelo}')"])


def instalar_chatterbox():
    if not tem_nvidia():
        raise RuntimeError("o Chatterbox precisa de uma placa de vídeo NVIDIA (não achei nenhuma).")
    PRONTO_CB.unlink(missing_ok=True)
    if not PY_CB.exists():
        dizer("Criando o ambiente do Chatterbox…")
        rodar([sys.executable, "-m", "venv", VENV_CB])
    pip(PY_CB, "--upgrade", "pip")
    torch_cuda(PY_CB)
    dizer("Instalando o Chatterbox e as dependências…")
    # Lista fixa, igual à do PC onde a mesa foi feita: o chatterbox-tts pede um torch antigo,
    # que não roda nas placas novas, por isso entra sem resolver dependências.
    pip(PY_CB, "--no-deps", "-r", REQ_CB)
    dizer("Baixando o modelo do Chatterbox (ResembleAI/chatterbox)…")
    rodar([PY_CB, "-c",
           "from huggingface_hub import snapshot_download\n"
           "snapshot_download(repo_id='ResembleAI/chatterbox', repo_type='model', revision='main',\n"
           "    allow_patterns=['ve.pt', 't3_mtl23ls_v2.safetensors', 's3gen.pt',\n"
           "                    'grapheme_mtl_merged_expanded_v1.json', 'conds.pt', 'Cangjie5_TC.json'])\n"])
    rodar([PY_CB, "-c", "import torch; from chatterbox.mtl_tts import ChatterboxMultilingualTTS; "
                        "assert torch.cuda.is_available(), 'CUDA indisponível'"])
    PRONTO_CB.write_text(time.strftime("%Y-%m-%d"), encoding="utf-8")


INSTALADORES = {"kokoro": instalar_kokoro, "whisper": instalar_whisper, "chatterbox": instalar_chatterbox}


def instalar(componentes):
    falhas = []
    for comp in componentes:
        info = COMPONENTES[comp]
        ESTADO.write_text(json.dumps({"pid": os.getpid(), "componente": comp}), encoding="utf-8")
        dizer(f"=== {info['nome']} ===")
        try:
            INSTALADORES[comp]()
            dizer(f"PRONTO: {info['nome']}")
        except Exception as e:
            dizer(f"ERRO em {info['nome']}: {e}")
            falhas.append(comp)
    ESTADO.unlink(missing_ok=True)
    if not falhas:
        dizer("Tudo instalado. Feche e abra a mesa de novo para usar.")
    return not falhas


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
        sys.stderr.reconfigure(encoding="utf-8", line_buffering=True)
    args = sys.argv[1:]
    if not args or "--status" in args:
        print(json.dumps(status(), ensure_ascii=False, indent=1))
        return
    pedidos = [a for a in args if a in COMPONENTES]
    if "todos" in args:
        pedidos = [k for k, c in COMPONENTES.items() if not c.get("nvidia") or tem_nvidia()]
    desconhecidos = [a for a in args if a not in COMPONENTES and a != "todos"]
    if desconhecidos:
        sys.exit(f"Componente desconhecido: {', '.join(desconhecidos)}. Use: {', '.join(COMPONENTES)} ou todos.")
    if em_andamento():
        sys.exit("Já tem uma instalação de modelos em andamento.")
    sys.exit(0 if instalar(pedidos) else 1)


if __name__ == "__main__":
    main()
