#!/usr/bin/env python3
"""
Imagens do catálogo ilustrado (clãs, raças, classes, profissões) e o estúdio em que o dono do PC as faz.

O que cada jogo tem no catálogo fica no evolucao.js da mesa; a tela é o catalogo.js. Aqui ficam só as imagens:
- catalogo/<item>/<nome>.jpg      as versões geradas (e <nome>-m.jpg, a miniatura leve);
- catalogo/indice.json            o pedido de cada versão e qual é a definitiva.
Todos veem só a definitiva, já pronta. Gerar, escolher e apagar é só do dono (interface.py confere). As imagens ficam
neste PC: a pasta catalogo/ não vai para o GitHub. A pasta é a do programa, e não a da campanha: os convidados, que
têm os dados noutra pasta, veem as mesmas imagens.
"""
import io
import json
import pathlib
import re
import secrets
import threading
import time

import imagens_local
import imagens_openai
import oficina
import seguro

AQUI = pathlib.Path(__file__).resolve().parent
PASTA = AQUI.parent / "catalogo"
INDICE = PASTA / "indice.json"
ID = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
TAMANHO = "1024x1536"                   # retrato em pé
MAX_FILA = 60

_trava = threading.RLock()
_fila = []                              # [{"id", "prompt", "motor", "qualidade"}]
_fazendo = [None]
_erros = {}                             # item -> mensagem da última falha
_chegou = threading.Condition(_trava)
_operario = [None]


def _ler():
    try:
        d = json.loads(INDICE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _gravar(d):
    PASTA.mkdir(parents=True, exist_ok=True)
    seguro.gravar(INDICE, json.dumps(d, ensure_ascii=False, indent=1))


def _enderecos(ident, arq):
    mini = PASTA / ident / f"{arq}-m.jpg"
    return {"arq": arq, "img": f"catalogo/{ident}/{arq}.jpg",
            "mini": f"catalogo/{ident}/{arq}{'-m' if mini.exists() else ''}.jpg"}


def publico():
    """{item: {"img", "mini"}} só das definitivas: é o que todos veem."""
    return {i: _enderecos(i, d["definitiva"]) for i, d in _ler().items()
            if d.get("definitiva") and (PASTA / i / f"{d['definitiva']}.jpg").exists()}


def arquivo(caminho):
    """O arquivo de /catalogo/<item>/<nome>.jpg, ou None. O nome é sorteado: sem ele, ninguém acha um rascunho."""
    m = re.fullmatch(r"/catalogo/([a-z0-9][a-z0-9-]{0,39})/([0-9a-f]{16}(?:-m)?)\.jpg", caminho)
    arq = PASTA / m.group(1) / f"{m.group(2)}.jpg" if m else None
    return arq if arq and arq.is_file() else None


def estudio(cfg):
    """Tudo o que a tela do estúdio mostra."""
    with _trava:
        itens = {}
        for i, d in _ler().items():
            itens[i] = {"definitiva": d.get("definitiva", ""), "prompt": d.get("prompt", ""),
                        "versoes": [dict(v, **_enderecos(i, v["arq"])) for v in d.get("versoes", [])
                                    if (PASTA / i / f"{v['arq']}.jpg").exists()]}
        atual = _fazendo[0]
        return {"itens": itens, "fila": [p["id"] for p in _fila], "erros": dict(_erros),
                "fazendo": atual and {"id": atual["id"], "motor": atual["motor"],
                                      "na_frente": oficina.na_frente("catalogo " + atual["id"])
                                      if atual["motor"] == "local" else None},
                "motores": {"openai": bool(imagens_openai.chave(cfg)), "local": imagens_local.disponivel()}}


def gerar(pedidos, motor, qualidade, cfg):
    """Põe na fila uma versão nova de cada item. pedidos: [{"id", "prompt"}]. Devolve o erro ou ""."""
    if motor not in ("openai", "local"):
        return "Escolha quem desenha: a OpenAI ou a IA do PC."
    if motor == "openai" and not imagens_openai.chave(cfg):
        return "Falta a chave da OpenAI: cole-a em ⚙ → Ilustrações."
    if motor == "local" and not imagens_local.disponivel():
        return "A IA de imagens do PC não está instalada: veja em ⚙ → Ilustrações."
    qualidade = qualidade if qualidade in imagens_openai.QUALIDADES else "medium"
    novos = []
    for p in pedidos if isinstance(pedidos, list) else []:
        ident, prompt = str((p or {}).get("id") or ""), str((p or {}).get("prompt") or "").strip()[:6000]
        if ID.fullmatch(ident) and prompt:
            novos.append({"id": ident, "prompt": prompt, "motor": motor, "qualidade": qualidade})
    if not novos:
        return "Escreva o que a imagem deve mostrar."
    with _chegou:
        if len(_fila) + len(novos) > MAX_FILA:
            return "Já há muitas imagens na fila: espere algumas ficarem prontas."
        d = _ler()
        for p in novos:
            _erros.pop(p["id"], None)
            d.setdefault(p["id"], {})["prompt"] = p["prompt"]     # o texto editado fica guardado, mesmo se falhar
        _gravar(d)
        for p in novos:
            _fila.append(dict(p, cfg=cfg))
        if not (_operario[0] and _operario[0].is_alive()):
            _operario[0] = threading.Thread(target=_trabalhar, daemon=True)
            _operario[0].start()
        _chegou.notify_all()
    return ""


def cancelar():
    """Tira da fila o que ainda não começou."""
    with _trava:
        n = len(_fila)
        _fila.clear()
    return n


def definir(ident, arq):
    """Marca a versão que todos veem (arq vazio: nenhuma)."""
    with _trava:
        d = _ler()
        item = d.get(ident)
        if not item or (arq and arq not in [v["arq"] for v in item.get("versoes", [])]):
            return "Esta imagem não existe mais."
        item["definitiva"] = arq
        _gravar(d)
    return ""


def apagar(ident, arq):
    with _trava:
        d = _ler()
        item = d.get(ident)
        if not item or arq not in [v["arq"] for v in item.get("versoes", [])]:
            return "Esta imagem não existe mais."
        if item.get("definitiva") == arq:
            return "Esta é a definitiva: escolha outra antes de apagar."
        item["versoes"] = [v for v in item["versoes"] if v["arq"] != arq]
        _gravar(d)
        for fim in ("", "-m"):
            (PASTA / ident / f"{arq}{fim}.jpg").unlink(missing_ok=True)
    return ""


def _miniatura(dados):
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(dados)).convert("RGB")
        img.thumbnail((520, 780))
        b = io.BytesIO()
        img.save(b, "JPEG", quality=82, optimize=True)
        return b.getvalue()
    except Exception:
        return None                     # sem o Pillow, a tela usa a imagem inteira


def _guardar(p, dados):
    arq = secrets.token_hex(8)
    pasta = PASTA / p["id"]
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / f"{arq}.jpg").write_bytes(dados)
    mini = _miniatura(dados)
    if mini:
        (pasta / f"{arq}-m.jpg").write_bytes(mini)
    with _trava:
        d = _ler()
        d.setdefault(p["id"], {}).setdefault("versoes", []).append(
            {"arq": arq, "hora": time.strftime("%Y-%m-%d %H:%M"), "motor": p["motor"], "prompt": p["prompt"]})
        _gravar(d)


def _trabalhar():
    """Uma imagem por vez. As da IA do PC vão como pedido de fundo: as mesas em jogo passam na frente."""
    while True:
        with _chegou:
            while not _fila:
                _fazendo[0] = None
                if not _chegou.wait(60) and not _fila:
                    _operario[0] = None
                    return
            p = _fazendo[0] = _fila.pop(0)
        try:
            if p["motor"] == "local":
                oficina.rotular("catalogo " + p["id"], fundo=True)
                dados = imagens_local.gerar(p["prompt"], TAMANHO, "medium", cfg=p["cfg"])
            else:
                dados = imagens_openai.gerar(p["prompt"], TAMANHO, p["qualidade"], cfg=p["cfg"])
            _guardar(p, dados)
        except Exception as e:
            with _trava:
                _erros[p["id"]] = str(e) or "A imagem não saiu."
