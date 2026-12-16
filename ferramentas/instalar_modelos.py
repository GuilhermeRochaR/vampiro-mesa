#!/usr/bin/env python3
"""
Baixa e instala os modelos de IA local da mesa (tudo roda no PC, sem internet depois de baixado).

Componentes:
  whisper     Microfone: transcreve a sua fala (Whisper)                       ~1 a 3 GB
  imagens     Ilustrações offline (FLUX.2 klein 4B; placa NVIDIA de 8 GB)      ~16 GB baixados, ~6 GB depois

Uso:
  py -3.12 ferramentas/instalar_modelos.py whisper imagens   # instala esses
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
TORCH_CUDA = "https://download.pytorch.org/whl/cu128"
SEM_JANELA = 0x08000000 if os.name == "nt" else 0

COMPONENTES = {
    "whisper": {"nome": "Microfone (Whisper)", "tamanho": "~1 a 3 GB",
                "descricao": "Fale em vez de digitar: o botão 🎤 manda a fala para este PC transcrever."},
    "imagens": {"nome": "Imagens offline (FLUX.2 klein)", "tamanho": "baixa ~16 GB; depois de preparado, ocupa ~6 GB",
                "descricao": "Ilustrações e o visual dos personagens geradas no PC, de graça. Placa NVIDIA de 8 GB ou mais.",
                "nvidia": True},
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


def instalado(comp):
    if comp == "imagens":
        import imagens_local
        return imagens_local.bibliotecas() and imagens_local.compacto_pronto()
    if comp == "whisper":
        return tem_modulo("faster_whisper")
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


def instalar_whisper():
    py = sys.executable
    nvidia = tem_nvidia()
    if nvidia:
        torch_cuda(py)
    dizer("Instalando o Whisper (faster-whisper)…")
    pip(py, "faster-whisper")
    modelo = "large-v3-turbo" if nvidia else "small"   # sem NVIDIA o 🎤 usa o "small" (veja transcrever.py)
    dizer(f"Baixando o modelo do Whisper ({modelo})…")
    rodar([py, "-c", f"from faster_whisper.utils import download_model; download_model('{modelo}')"])


def instalar_imagens():
    if not tem_nvidia():
        raise RuntimeError("as imagens offline precisam de uma placa de vídeo NVIDIA (não achei nenhuma).")
    py = sys.executable
    torch_cuda(py)
    dizer("Instalando o diffusers e o bitsandbytes…")
    pip(py, "diffusers", "accelerate", "bitsandbytes", "transformers", "pillow")
    import imagens_local
    if not imagens_local.compacto_pronto():
        dizer(f"Baixando o FLUX.2 klein 4B (~16 GB; pode demorar)…")
        rodar([py, "-c", "from huggingface_hub import snapshot_download\n"
                         f"snapshot_download({imagens_local.REPO!r}, allow_patterns={imagens_local.ARQUIVOS!r})\n"])
        dizer("Preparando o modelo para caber na placa (comprime para 4 bits; uns minutos)…")
        rodar([py, str(AQUI / "imagens_local.py"), "--preparar", "--apagar-original"])


INSTALADORES = {"whisper": instalar_whisper, "imagens": instalar_imagens}
ANTIGOS = ("kokoro", "chatterbox")     # a voz do Narrador saiu da mesa: instaladores antigos ainda pedem estes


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
    args = [a for a in args if a not in ANTIGOS]
    pedidos = [a for a in args if a in COMPONENTES]
    if "todos" in args:
        pedidos = [k for k, c in COMPONENTES.items() if (not c.get("nvidia") or tem_nvidia()) and k != "imagens"]
    desconhecidos = [a for a in args if a not in COMPONENTES and a != "todos"]
    if desconhecidos:
        sys.exit(f"Componente desconhecido: {', '.join(desconhecidos)}. Use: {', '.join(COMPONENTES)} ou todos.")
    if em_andamento():
        sys.exit("Já tem uma instalação de modelos em andamento.")
    sys.exit(0 if instalar(pedidos) else 1)


if __name__ == "__main__":
    main()
