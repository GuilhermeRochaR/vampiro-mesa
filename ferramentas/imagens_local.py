#!/usr/bin/env python3
"""
Imagens offline, na placa de vídeo deste PC: FLUX.2 klein 4B (Black Forest Labs, licença Apache 2.0).

Faz o mesmo que imagens_openai.py (ilustrações da cena e o visual dos personagens), sem internet e sem custo:
as folhas de concept art dos personagens entram como imagens de referência (o FLUX.2 aceita várias).

Memória: o modelo original tem ~16 GB (bf16) e não cabe numa placa de 8 GB. Na primeira vez, a mesa o comprime
para 4 bits (NF4, bitsandbytes) e guarda essa versão compacta (~6 GB) em %LOCALAPPDATA%/MesaDeRPG/, uma só para
todas as mesas; depois carrega só ela. As partes do modelo revezam na placa (enable_model_cpu_offload).

Teste (na pasta da mesa):
  py -3.12 ferramentas/imagens_local.py "a lighthouse in a storm, oil painting"      → imagem-teste.jpg
  py -3.12 ferramentas/imagens_local.py --preparar      (só comprime e guarda, sem gerar)
"""
import importlib.util
import io
import os
import pathlib
import shutil
import sys
import threading
import time

REPO = "black-forest-labs/FLUX.2-klein-4B"
ARQUIVOS = ["model_index.json", "scheduler/*", "tokenizer/*", "text_encoder/*", "transformer/*", "vae/*"]
COMPACTO = pathlib.Path(os.environ.get("LOCALAPPDATA") or pathlib.Path.home()) / "MesaDeRPG" / "flux2-klein-4b-nf4"
LOG = pathlib.Path(__file__).resolve().parent / "imagens.log"
PASSOS = 4                     # o klein é destilado: 4 passos bastam
# o transformers troca camadas por "kernels" baixados da internet, que no Windows pedem o triton (não instala):
# a mesa usa as camadas normais
os.environ.setdefault("USE_HUB_KERNELS", "0")

_pipe = None
_trava = threading.Lock()      # uma imagem por vez (a placa é uma só)
_carga = threading.Lock()


class ErroImagem(Exception):
    """Mensagem em português para mostrar ao jogador."""


def log(msg):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + "[local] " + msg + "\n")
    except OSError:
        pass


def bibliotecas():
    return all(importlib.util.find_spec(m) for m in ("torch", "diffusers", "transformers", "accelerate", "bitsandbytes"))


def compacto_pronto():
    return (COMPACTO / ".pronto").exists()


def original_baixado():
    try:
        from huggingface_hub import try_to_load_from_cache
        return isinstance(try_to_load_from_cache(REPO, "transformer/config.json"), str)
    except Exception:
        return False


def disponivel():
    """Dá para gerar imagens offline neste PC? (bibliotecas + o modelo já preparado pelo instalador)"""
    if os.environ.get("MESA_SEM_IMAGENS_LOCAL"):          # testes automáticos: como se não houvesse
        return False
    return bibliotecas() and compacto_pronto()


def _quantizacao():
    from diffusers import PipelineQuantizationConfig
    import torch
    return PipelineQuantizationConfig(
        quant_backend="bitsandbytes_4bit",
        quant_kwargs={"load_in_4bit": True, "bnb_4bit_quant_type": "nf4", "bnb_4bit_compute_dtype": torch.bfloat16},
        components_to_quantize=["transformer", "text_encoder"])


def preparar(apagar_original=False):
    """Comprime o modelo original para 4 bits e guarda em COMPACTO (uma vez só). Devolve o pipeline."""
    import torch
    from diffusers import Flux2KleinPipeline
    if compacto_pronto():
        return None
    if not original_baixado():
        raise ErroImagem("O modelo de imagens offline ainda não foi baixado (⚙ → Modelos de IA local → Imagens offline).")
    t = time.time()
    pipe = Flux2KleinPipeline.from_pretrained(REPO, torch_dtype=torch.bfloat16, quantization_config=_quantizacao())
    tmp = COMPACTO.with_name(COMPACTO.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    pipe.save_pretrained(tmp)
    shutil.rmtree(COMPACTO, ignore_errors=True)
    tmp.rename(COMPACTO)
    (COMPACTO / ".pronto").write_text(time.strftime("%Y-%m-%d"), encoding="utf-8")
    log(f"modelo comprimido e guardado em {COMPACTO} ({time.time() - t:.0f}s)")
    if apagar_original:
        apagar_original_baixado()
    return pipe


def apagar_original_baixado():
    """Libera os ~16 GB do original (o compacto já basta)."""
    try:
        from huggingface_hub import scan_cache_dir
        for repo in scan_cache_dir().repos:
            if repo.repo_id == REPO:
                shutil.rmtree(repo.repo_path, ignore_errors=True)
                log("original apagado do cache (o compacto fica)")
    except Exception as e:
        log(f"não apaguei o original: {e}")


def _carregar():
    global _pipe
    with _carga:
        if _pipe is not None:
            return _pipe
        if not bibliotecas():
            raise ErroImagem("As imagens offline não estão instaladas (⚙ → Modelos de IA local → Imagens offline).")
        import torch
        from diffusers import Flux2KleinPipeline
        if not torch.cuda.is_available():
            raise ErroImagem("As imagens offline precisam de uma placa de vídeo NVIDIA.")
        t = time.time()
        pipe = None
        if not compacto_pronto():
            pipe = preparar()
        if pipe is None:
            pipe = Flux2KleinPipeline.from_pretrained(str(COMPACTO), torch_dtype=torch.bfloat16)
        pipe.enable_model_cpu_offload()          # as partes revezam na placa: cabe em 8 GB
        pipe.set_progress_bar_config(disable=True)
        _pipe = pipe
        log(f"FLUX.2 klein carregado em {time.time() - t:.0f}s")
        return pipe


def liberar():
    """Tira o modelo da memória (a placa fica livre para o Whisper e os jogos)."""
    global _pipe
    with _carga:
        _pipe = None
    try:
        import gc
        import torch
        gc.collect()
        torch.cuda.empty_cache()
    except Exception:
        pass


def _tamanho(tamanho):
    """'1536x1024' (o formato da OpenAI) → um tamanho de ~1 megapixel, múltiplo de 16, na mesma proporção."""
    try:
        w, h = (int(x) for x in str(tamanho).lower().split("x"))
    except ValueError:
        w, h = 1536, 1024
    escala = (1024 * 1024 / (w * h)) ** 0.5
    return max(512, round(w * escala / 16) * 16), max(512, round(h * escala / 16) * 16)


def _dar_vez_a_fala(pipe, passo, t, kw):
    """Entre um passo e outro: se alguém mandou fala pelo 🎤, pausa a imagem até o Whisper terminar."""
    try:
        import transcrever
        transcrever.esperar_vez()
    except Exception:
        pass
    return {}


def gerar(prompt, tamanho="1536x1024", qualidade="medium", referencias=(), cfg=None):
    """Mesma assinatura do imagens_openai.gerar: devolve os bytes de um JPEG. Quem desenha é a oficina (oficina.py),
    um processo só para todas as mesas abertas; aqui só se espera a vez."""
    import oficina
    try:
        return oficina.imagem(prompt, tamanho, qualidade, referencias)
    except oficina.ErroOficina as e:
        raise ErroImagem(str(e)) from None


def gerar_aqui(prompt, tamanho="1536x1024", qualidade="medium", referencias=()):
    """Desenha neste processo (só a oficina chama; ou o teste pela linha de comando)."""
    from PIL import Image
    import torch
    pipe = _carregar()
    largura, altura = _tamanho(tamanho)
    refs = []
    for r in list(referencias)[:4]:
        try:
            refs.append(Image.open(io.BytesIO(r)).convert("RGB"))
        except Exception:
            pass
    t = time.time()
    with _trava:
        try:
            img = pipe(prompt=prompt[:2000], image=refs or None, width=largura, height=altura,
                       num_inference_steps=PASSOS + (2 if qualidade == "high" else 0), guidance_scale=1.0,
                       callback_on_step_end=_dar_vez_a_fala,
                       generator=torch.Generator("cpu").manual_seed(int.from_bytes(os.urandom(4), "little"))).images[0]
        except torch.cuda.OutOfMemoryError:
            torch.cuda.empty_cache()
            raise ErroImagem("A placa de vídeo ficou sem memória para a imagem. Feche outros programas pesados e tente de novo.") from None
    log(f"{largura}x{altura}, {len(refs)} referência(s), em {time.time() - t:.1f}s")
    saida = io.BytesIO()
    img.save(saida, "JPEG", quality=90)
    return saida.getvalue()


if __name__ == "__main__":
    if "--preparar" in sys.argv:
        preparar(apagar_original="--apagar-original" in sys.argv)
        print("pronto:", COMPACTO)
        sys.exit(0)
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    t = time.time()
    dados = gerar_aqui(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "1536x1024")
    pathlib.Path("imagem-teste.jpg").write_bytes(dados)
    print(f"imagem-teste.jpg ({time.time() - t:.0f}s no total)")
