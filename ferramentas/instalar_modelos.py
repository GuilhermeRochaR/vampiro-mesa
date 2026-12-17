#!/usr/bin/env python3
"""
Baixa, instala e testa os modelos de IA local da mesa (tudo roda no PC, sem internet depois de baixado).

Componentes:
  whisper     Microfone: transcreve a sua fala (Whisper)                       ~1 a 3 GB
  imagens     Ilustrações offline (FLUX.2 klein 4B; placa NVIDIA de 8 GB)      ~16 GB baixados, ~6 GB depois

As versões das bibliotecas são fixas (ferramentas/requisitos/torch-cuda.txt, whisper.txt, imagens.txt): as mesmas
do PC de quem mantém a mesa, para funcionar igual em qualquer PC. Antes de baixar, confere a placa de vídeo
(NVIDIA, 8 GB, driver 570+), o espaço em disco e o Visual C++ (o PyTorch precisa dele). No fim, testa o componente.

Uso:
  py -3.12 ferramentas/instalar_modelos.py whisper imagens   # instala (e testa) esses
  py -3.12 ferramentas/instalar_modelos.py --testar whisper  # só testa o que já está instalado
  py -3.12 ferramentas/instalar_modelos.py --status          # mostra o que já está instalado (JSON)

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
import tempfile
import time
import urllib.request

AQUI = pathlib.Path(__file__).resolve().parent
LOG = AQUI / "modelos.log"
ESTADO = AQUI / ".modelos-estado.json"
REQ = AQUI / "requisitos"
SEM_JANELA = 0x08000000 if os.name == "nt" else 0
VRAM_MIN_MB = 7600            # "8 GB" nas placas vem como ~8150 MiB
DRIVER_MIN = 570              # o PyTorch com CUDA 12.8 pede o driver R570 ou mais novo
VC_REDIST = "https://aka.ms/vs/17/release/vc_redist.x64.exe"

COMPONENTES = {
    "whisper": {"nome": "Microfone (Whisper)", "tamanho": "~1 a 3 GB",
                "descricao": "Fale em vez de digitar: o botão 🎤 manda a fala para este PC transcrever."},
    "imagens": {"nome": "Imagens offline (FLUX.2 klein)", "tamanho": "baixa ~16 GB; depois de preparado, ocupa ~6 GB",
                "descricao": "Ilustrações e o visual dos personagens geradas no PC, de graça. Placa NVIDIA de 8 GB ou mais.",
                "nvidia": True},
}


# ---------------------------------------------------------------- situação do PC

def placa():
    """A placa NVIDIA: {"nome", "vram_mb", "driver"} ou None se não houver."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        r = subprocess.run([exe, "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=15, creationflags=SEM_JANELA)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0 or not r.stdout.strip():
        return None
    melhor = None
    for linha in r.stdout.strip().splitlines():
        partes = [p.strip() for p in linha.split(",")]
        if len(partes) < 3:
            continue
        try:
            p = {"nome": partes[0], "vram_mb": int(float(partes[1])), "driver": partes[2]}
        except ValueError:
            continue
        if not melhor or p["vram_mb"] > melhor["vram_mb"]:
            melhor = p
    return melhor


def tem_nvidia():
    return placa() is not None


def driver_ok(p):
    try:
        return int(p["driver"].split(".")[0]) >= DRIVER_MIN
    except (ValueError, KeyError, AttributeError):
        return True


def motivo_indisponivel(comp, p="?"):
    """Por que este PC não roda o componente ("" = roda)."""
    if not COMPONENTES[comp].get("nvidia"):
        return ""
    p = placa() if p == "?" else p
    if not p:
        return "sem placa NVIDIA"
    if p["vram_mb"] < VRAM_MIN_MB:
        return f"placa com {p['vram_mb'] / 1024:.0f} GB (precisa de 8 GB)"
    if not driver_ok(p):
        return f"atualize o driver da NVIDIA (tem o {p['driver']}; precisa do {DRIVER_MIN} ou mais novo)"
    return ""


def espaco_livre_gb():
    try:
        return shutil.disk_usage(pathlib.Path.home()).free / 1024 ** 3
    except OSError:
        return 9999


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
    p = placa()
    rodando = em_andamento()
    try:
        log = LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-12:]
    except OSError:
        log = []
    comps = []
    for k, c in COMPONENTES.items():
        motivo = motivo_indisponivel(k, p)
        comps.append(dict(c, id=k, instalado=instalado(k), disponivel=not motivo, motivo=motivo))
    return {"nvidia": p is not None, "placa": p, "rodando": rodando.get("componente") if rodando else None,
            "log": log, "componentes": comps}


# ---------------------------------------------------------------- instalação

def dizer(msg):
    linha = time.strftime("%H:%M:%S ") + msg
    print(linha, flush=True)


def rodar(args, **kw):
    mostrar = ["(teste)" if "\n" in str(a) else str(a) for a in args[:6]]
    dizer("> " + " ".join(mostrar) + (" …" if len(args) > 6 else ""))
    r = subprocess.run([str(a) for a in args], **kw)
    if r.returncode != 0:
        raise RuntimeError(f"o comando falhou (código {r.returncode})")


def pip_req(arquivo):
    rodar([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--progress-bar", "off",
           "-r", REQ / arquivo])


def vc_redist_ok():
    if os.name != "nt":
        return True
    import winreg
    for raiz in (winreg.HKEY_LOCAL_MACHINE,):
        for chave in (r"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64",
                      r"SOFTWARE\WOW6432Node\Microsoft\VisualStudio\14.0\VC\Runtimes\x64"):
            try:
                with winreg.OpenKey(raiz, chave) as k:
                    if winreg.QueryValueEx(k, "Installed")[0] == 1:
                        return True
            except OSError:
                pass
    return False


def garantir_vc_redist():
    """O PyTorch e o Whisper usam o Visual C++ 2015-2022 (msvcp140.dll). Windows novo pode não ter."""
    if vc_redist_ok():
        return
    dizer("Instalando o Visual C++ da Microsoft (o PyTorch precisa dele; o Windows pode pedir permissão)…")
    with tempfile.TemporaryDirectory() as tmp:
        exe = pathlib.Path(tmp) / "vc_redist.x64.exe"
        req = urllib.request.Request(VC_REDIST, headers={"User-Agent": "mesa-rpg-instalador"})
        with urllib.request.urlopen(req, timeout=120) as r, open(exe, "wb") as f:
            shutil.copyfileobj(r, f)
        subprocess.run([str(exe), "/install", "/passive", "/norestart"])
    if not vc_redist_ok():
        dizer("Aviso: o Visual C++ não confirmou a instalação. Se der erro de DLL, instale em " + VC_REDIST)


def cuda_funciona():
    teste = subprocess.run([sys.executable, "-c",
                            "import torch,sys; sys.exit(0 if torch.cuda.is_available() else 1)"],
                           capture_output=True, creationflags=SEM_JANELA)
    return teste.returncode == 0


def torch_cuda():
    """Na placa NVIDIA, o PyTorch com CUDA na versão fixa (a versão comum do pip só usa o processador)."""
    dizer("Conferindo o PyTorch com CUDA (placa NVIDIA; ~3 GB na primeira vez)…")
    pip_req("torch-cuda.txt")
    return cuda_funciona()


def espaco_necessario(comp):
    """GB livres para instalar: o que já está no PC não conta (torch ~3 GB, modelos, cópia original do FLUX)."""
    if comp == "imagens":
        import imagens_local
        precisa = 4 if imagens_local.compacto_pronto() else 24     # 16 do original + ~6 do compacto + folga
        return precisa + (0 if tem_modulo("torch") else 4)
    return 3 + (0 if tem_modulo("torch") or not tem_nvidia() else 4)


def conferir_espaco(comp):
    precisa, livre = espaco_necessario(comp), espaco_livre_gb()
    if livre < precisa:
        raise RuntimeError(f"pouco espaço em disco: {livre:.0f} GB livres, e o {COMPONENTES[comp]['nome']} "
                           f"precisa de uns {precisa} GB durante a instalação. Libere espaço e tente de novo.")


def instalar_whisper():
    conferir_espaco("whisper")
    garantir_vc_redist()
    p = placa()
    gpu = False
    if p and driver_ok(p):
        gpu = torch_cuda()
        if not gpu:
            dizer("Aviso: o PyTorch não conseguiu usar a placa; o microfone vai rodar no processador.")
    elif p:
        dizer(f"Aviso: {motivo_indisponivel('imagens', p)}. O microfone vai rodar no processador por enquanto.")
    dizer("Instalando o Whisper (faster-whisper)…")
    pip_req("whisper.txt")
    import transcrever
    modelos = [transcrever.MODELO] if gpu else ["small"]   # sem placa, o 🎤 usa o "small" (veja transcrever.py)
    if gpu:
        modelos.append("small")                             # reserva, se um dia a placa falhar
    for modelo in modelos:
        dizer(f"Baixando o modelo do Whisper ({modelo})…")
        rodar([sys.executable, "-c", f"from faster_whisper.utils import download_model; download_model('{modelo}')"])


def instalar_imagens():
    motivo = motivo_indisponivel("imagens")
    if motivo:
        raise RuntimeError(f"as imagens offline não rodam neste PC: {motivo}.")
    conferir_espaco("imagens")
    garantir_vc_redist()
    if not torch_cuda():
        raise RuntimeError("o PyTorch instalou, mas não conseguiu usar a placa NVIDIA. "
                           "Atualize o driver da NVIDIA (nvidia.com/drivers) e tente de novo em ⚙.")
    dizer("Instalando o diffusers e o bitsandbytes…")
    pip_req("imagens.txt")
    import imagens_local
    if not imagens_local.compacto_pronto():
        dizer("Baixando o FLUX.2 klein 4B (~16 GB; pode demorar)…")
        rodar([sys.executable, "-c", "from huggingface_hub import snapshot_download\n"
                                     f"snapshot_download({imagens_local.REPO!r}, allow_patterns={imagens_local.ARQUIVOS!r})\n"])
        dizer("Preparando o modelo para caber na placa (comprime para 4 bits; uns minutos)…")
        rodar([sys.executable, str(AQUI / "imagens_local.py"), "--preparar", "--apagar-original"])


# ---------------------------------------------------------------- testes (rodam num processo à parte)

TESTE_WHISPER = r"""
import os, pathlib, sys, time
sys.path.insert(0, sys.argv[1])
import numpy as np, transcrever
t = time.time()
m = transcrever._carregar()
segs, _ = m.transcribe(np.zeros(16000 * 2, dtype=np.float32), language="pt")
list(segs)
print(f"Whisper carregado e transcrevendo no(a) {transcrever._onde} ({time.time() - t:.0f}s)")
"""

TESTE_IMAGENS = r"""
import sys, time
sys.path.insert(0, sys.argv[1])
import imagens_local
t = time.time()
dados = imagens_local.gerar("an old oil lamp on a wooden table, candlelight, painting", "1024x1024")
assert len(dados) > 10000, "a imagem saiu vazia"
print(f"Imagem de teste gerada na placa ({len(dados) // 1024} KB, {time.time() - t:.0f}s)")
"""


def testar(comp):
    dizer(f"Testando: {COMPONENTES[comp]['nome']}…")
    codigo = TESTE_WHISPER if comp == "whisper" else TESTE_IMAGENS
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    rodar([sys.executable, "-c", codigo, AQUI], env=env)


INSTALADORES = {"whisper": instalar_whisper, "imagens": instalar_imagens}
ANTIGOS = ("kokoro", "chatterbox")     # a voz do Narrador saiu da mesa: instaladores antigos ainda pedem estes


def instalar(componentes, so_testar=False):
    falhas = []
    for comp in componentes:
        info = COMPONENTES[comp]
        ESTADO.write_text(json.dumps({"pid": os.getpid(), "componente": comp}), encoding="utf-8")
        dizer(f"=== {info['nome']} ===")
        try:
            if not so_testar:
                INSTALADORES[comp]()
            testar(comp)
            dizer(f"PRONTO (testado): {info['nome']}")
        except Exception as e:
            dizer(f"ERRO em {info['nome']}: {e}")
            falhas.append(comp)
    ESTADO.unlink(missing_ok=True)
    if not falhas:
        dizer("Tudo instalado e testado. Feche e abra a mesa de novo para usar.")
    else:
        dizer("Dá para tentar de novo depois em: mesa aberta > engrenagem (⚙) > Modelos de IA local.")
    return not falhas


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
        sys.stderr.reconfigure(encoding="utf-8", line_buffering=True)
    args = sys.argv[1:]
    if not args or "--status" in args:
        print(json.dumps(status(), ensure_ascii=False, indent=1))
        return
    so_testar = "--testar" in args
    args = [a for a in args if a not in ANTIGOS and a != "--testar"]
    pedidos = [a for a in args if a in COMPONENTES]
    if "todos" in args:
        pedidos = [k for k in COMPONENTES if not motivo_indisponivel(k)]
    desconhecidos = [a for a in args if a not in COMPONENTES and a != "todos"]
    if desconhecidos:
        sys.exit(f"Componente desconhecido: {', '.join(desconhecidos)}. Use: {', '.join(COMPONENTES)} ou todos.")
    if em_andamento():
        sys.exit("Já tem uma instalação de modelos em andamento.")
    sys.exit(0 if instalar(pedidos, so_testar) else 1)


if __name__ == "__main__":
    main()
