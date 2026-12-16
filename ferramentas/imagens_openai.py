#!/usr/bin/env python3
"""
Imagens pela API da OpenAI (GPT Image): ilustrações da cena e o visual dos personagens (retrato e folha de
concept art). A chave fica em ⚙ → Ilustrações (config-interface.json, chave_openai) ou em OPENAI_API_KEY.

- sem referências: POST /images/generations (JSON)
- com referências (a folha de concept art dos personagens que aparecem): POST /images/edits (multipart, image[])

Devolve sempre JPEG. Os modelos são tentados em ordem (o mais novo primeiro); o que a conta aceitar fica
lembrado até a mesa fechar.
"""
import base64
import json
import os
import secrets
import urllib.error
import pathlib
import urllib.request

MODELOS = ("gpt-image-2.6-flare", "gpt-image-2.6-sunburst", "gpt-image-2.5-flare", "gpt-image-2", "gpt-image-1.5")
QUALIDADES = ("low", "medium", "high")
_modelo_ok = [""]
CONFIG = pathlib.Path(__file__).resolve().parent / "config-interface.json"
OPENAI_URL = os.environ.get("MESA_OPENAI_URL", "https://api.openai.com/v1").rstrip("/")   # os testes usam um servidor falso


class ErroImagem(Exception):
    """Mensagem em português para mostrar ao jogador."""


def chave(cfg=None):
    if cfg is None:
        try:
            cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cfg = {}
    return (str(cfg.get("chave_openai") or "") or os.environ.get("OPENAI_API_KEY", "")).strip()


def _url(caminho):
    return OPENAI_URL + caminho


def _multipart(campos, imagens):
    """campos: {nome: texto}; imagens: [(nome do campo, bytes)]. Devolve (corpo, content-type)."""
    fronteira = "----mesa" + secrets.token_hex(12)
    partes = []
    for nome, valor in campos.items():
        partes.append(f'--{fronteira}\r\nContent-Disposition: form-data; name="{nome}"\r\n\r\n{valor}\r\n'.encode())
    for i, (nome, dados) in enumerate(imagens):
        partes.append((f'--{fronteira}\r\nContent-Disposition: form-data; name="{nome}"; filename="ref{i}.jpg"\r\n'
                       "Content-Type: image/jpeg\r\n\r\n").encode() + dados + b"\r\n")
    partes.append(f"--{fronteira}--\r\n".encode())
    return b"".join(partes), f"multipart/form-data; boundary={fronteira}"


def _traduzir(codigo, detalhe):
    d = detalhe.lower()
    if codigo == 401:
        return "A chave da OpenAI foi recusada. Confira em ⚙ → Ilustrações."
    if codigo in (402, 429) and ("quota" in d or "billing" in d or "credit" in d or codigo == 402):
        return "A OpenAI recusou por falta de crédito na conta (ou o limite do plano acabou)."
    if codigo == 429:
        return "A OpenAI pediu para ir mais devagar (muitos pedidos). Tente de novo em instantes."
    if "safety" in d or "moderation" in d or "content_policy" in d or "rejected" in d:
        return "A OpenAI recusou esta imagem pelas regras de conteúdo dela. Tente descrever de outro jeito."
    if codigo == 403 and ("verif" in d or "organization" in d):
        return ("A conta da OpenAI precisa ser verificada para gerar imagens com este modelo "
                "(platform.openai.com → Settings → Organization).")
    return f"A OpenAI respondeu com erro {codigo}. {detalhe[:160]}".strip()


def _modelo_recusado(codigo, detalhe):
    """A recusa fala do modelo (não existe, sem acesso, conta não verificada para ele): vale tentar o próximo."""
    d = detalhe.lower()
    return codigo in (400, 403, 404) and "model" in d and not any(
        p in d for p in ("safety", "moderation", "content_policy", "rejected", "prompt"))


def _pedir(caminho, corpo, tipo, chave_):
    req = urllib.request.Request(_url(caminho), data=corpo, method="POST",
                                 headers={"Authorization": f"Bearer {chave_}", "Content-Type": tipo})
    try:
        with urllib.request.urlopen(req, timeout=240) as r:
            return json.loads(r.read() or b"{}"), 200, ""
    except urllib.error.HTTPError as e:
        try:
            detalhe = e.read().decode("utf-8", "replace")
        except OSError:
            detalhe = ""
        try:
            detalhe = json.loads(detalhe).get("error", {}).get("message", detalhe)
        except (ValueError, AttributeError):
            pass
        return None, e.code, str(detalhe)
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ErroImagem("Não consegui falar com a OpenAI: confira a internet deste PC.") from None


def gerar(prompt, tamanho="1536x1024", qualidade="medium", referencias=(), cfg=None):
    """Gera uma imagem e devolve os bytes do JPEG. referencias: bytes de imagens (até 16) para manter rostos e
    roupas. Levanta ErroImagem com a explicação em português."""
    chave_ = chave(cfg)
    if not chave_:
        raise ErroImagem("Falta a chave da OpenAI: cole-a em ⚙ → Ilustrações.")
    qualidade = qualidade if qualidade in QUALIDADES else "medium"
    modelos = ([_modelo_ok[0]] if _modelo_ok[0] else []) + [m for m in MODELOS if m != _modelo_ok[0]]
    escolhido = (cfg or {}).get("modelo_imagens") or os.environ.get("MESA_MODELO_IMAGENS")
    if escolhido:
        modelos = [escolhido]
    ultimo = ""
    for modelo in modelos:
        campos = {"model": modelo, "prompt": prompt[:30000], "size": tamanho, "quality": qualidade,
                  "output_format": "jpeg", "output_compression": "88", "moderation": "low", "n": "1"}
        if referencias:
            corpo, tipo = _multipart(campos, [("image[]", r) for r in list(referencias)[:16]])
            resp, codigo, detalhe = _pedir("/images/edits", corpo, tipo, chave_)
        else:
            campos["output_compression"] = 88
            campos["n"] = 1
            resp, codigo, detalhe = _pedir("/images/generations", json.dumps(campos).encode("utf-8"),
                                           "application/json", chave_)
        if resp is not None:
            try:
                dados = base64.b64decode(resp["data"][0]["b64_json"])
            except (KeyError, IndexError, TypeError, ValueError):
                raise ErroImagem("A OpenAI respondeu sem imagem. Tente de novo.") from None
            _modelo_ok[0] = modelo
            return dados
        if _modelo_recusado(codigo, detalhe) and not escolhido:
            ultimo = detalhe
            continue                                # esta conta não tem esse modelo: tenta o próximo
        raise ErroImagem(_traduzir(codigo, detalhe))
    raise ErroImagem("Nenhum modelo de imagem da OpenAI foi aceito por esta conta. " + ultimo[:160])
