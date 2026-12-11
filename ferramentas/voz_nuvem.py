#!/usr/bin/env python3
"""
Voz do Narrador pela internet (OpenAI ou ElevenLabs), tocada no NAVEGADOR de cada jogador.

O falar.py chama este módulo quando o motor da voz (⚙ → Voz do Narrador) não é o "local". O texto do
campanha/fala.txt é o mesmo de sempre ([quem|emoção] por trecho, marcadores como (pausa)); aqui cada trecho
vira um ou mais MP3 em campanha/fala-audio/, e campanha/fala-nuvem.json diz à interface qual é a fala atual
e quais partes já estão prontas. A interface manda isso a todos os aparelhos, e cada um toca as partes em
ordem, enquanto as seguintes ainda são geradas.

Vozes: o Narrador usa a voz escolhida nas configurações. Cada NPC pode ter a sua no ferramentas/vozes.json
(campo "openai" ou "elevenlabs"); quem não tiver ganha uma voz fixa, escolhida pelo nome, entre as
masculinas ou femininas (é feminina quem usa uma voz "pf_..." ou "padrao_npc_feminina").

As chaves ficam em ferramentas/config-interface.json (chave_openai, chave_elevenlabs), que nunca vai para o
GitHub, ou nas variáveis OPENAI_API_KEY / ELEVENLABS_API_KEY.
"""
import hashlib
import json
import os
import pathlib
import re
import secrets
import time
import urllib.error
import urllib.request

import seguro
import voz_marcas

AQUI = pathlib.Path(__file__).resolve().parent
RAIZ = AQUI.parent
CONFIG = AQUI / "config-interface.json"
CAMPANHA = RAIZ / "campanha"
ESTADO = CAMPANHA / "fala-nuvem.json"
PASTA = CAMPANHA / "fala-audio"
LOG = CAMPANHA / "fala.log"
CACHE_ELEVEN = AQUI / ".vozes-elevenlabs.json"

# os testes apontam para um servidor falso
OPENAI_URL = os.environ.get("MESA_OPENAI_URL", "https://api.openai.com/v1").rstrip("/")
ELEVEN_URL = os.environ.get("MESA_ELEVENLABS_URL", "https://api.elevenlabs.io/v1").rstrip("/")

PROVEDORES = ("local", "openai", "elevenlabs")
MODELO_OPENAI = "gpt-4o-mini-tts"
MODELOS_ELEVEN = ("eleven_multilingual_v2", "eleven_v3", "eleven_flash_v2_5")

# (voz, gênero, descrição para a tela)
VOZES_OPENAI = [
    ("onyx", "m", "Onyx: masculina, grave"), ("ash", "m", "Ash: masculina, firme"),
    ("echo", "m", "Echo: masculina, suave"), ("verse", "m", "Verse: masculina, expressiva"),
    ("ballad", "m", "Ballad: masculina, melódica"), ("fable", "m", "Fable: masculina, contadora de histórias"),
    ("coral", "f", "Coral: feminina, calorosa"), ("nova", "f", "Nova: feminina, jovem"),
    ("shimmer", "f", "Shimmer: feminina, clara"), ("sage", "f", "Sage: feminina, serena"),
    ("alloy", "f", "Alloy: neutra"),
]

TONS = {
    "calmo": "calmo e sereno", "frio": "frio e distante", "sussurro": "sussurrando, quase sem voz",
    "tenso": "tenso e contido", "misterioso": "misterioso, baixo e lento", "triste": "triste, com a voz pesada",
    "ironico": "irônico, com um meio sorriso", "irônico": "irônico, com um meio sorriso",
    "raiva": "com raiva, ríspido", "medo": "com medo, a voz tremendo", "pressa": "apressado, urgente",
    "animado": "animado", "solene": "solene e grave",
}
# ElevenLabs: estabilidade baixa = mais expressivo
ESTABILIDADE = {"raiva": 0.25, "medo": 0.25, "animado": 0.3, "pressa": 0.3, "tenso": 0.35, "triste": 0.35,
                "calmo": 0.6, "frio": 0.6, "solene": 0.6, "sussurro": 0.5}
# eleven_v3 entende marcas de emoção em inglês, entre colchetes
TAGS_V3 = {"sussurro": "[whispers]", "raiva": "[angry]", "medo": "[nervous]", "triste": "[sad]",
           "animado": "[excited]", "misterioso": "[mysteriously]", "ironico": "[sarcastic]", "irônico": "[sarcastic]"}
SONS_V3 = {"suspiro": "[sighs]", "respira": "[exhales]", "risada": "[laughs]", "riso": "[chuckles]",
           "tosse": "[coughs]", "grito": "[shouts]", "hum": "[hmm]"}


class ErroVoz(Exception):
    """Erro com uma mensagem em português, para mostrar aos jogadores."""


# ---------------------------------------------------------------- configuração

def config():
    try:
        cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
        return cfg if isinstance(cfg, dict) else {}
    except (OSError, ValueError):
        return {}


def provedor(cfg=None):
    p = (cfg or config()).get("voz_provedor") or "openai"
    return p if p in PROVEDORES else "local"


def chave(prov, cfg=None):
    cfg = cfg or config()
    if prov == "openai":
        return (cfg.get("chave_openai") or os.environ.get("OPENAI_API_KEY", "")).strip()
    if prov == "elevenlabs":
        return (cfg.get("chave_elevenlabs") or os.environ.get("ELEVENLABS_API_KEY", "")).strip()
    return ""


def na_nuvem(cfg=None):
    return provedor(cfg) != "local"


# ---------------------------------------------------------------- HTTP

def _pedir(url, corpo=None, cabecalhos=None, tempo=60):
    dados = json.dumps(corpo).encode("utf-8") if corpo is not None else None
    req = urllib.request.Request(url, data=dados, headers=dict(cabecalhos or {}), method="POST" if dados else "GET")
    if dados:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=tempo) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        try:
            detalhe = e.read().decode("utf-8", "replace")[:300]
        except OSError:
            detalhe = ""
        raise ErroVoz(_traduzir(e.code, detalhe)) from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ErroVoz("A voz do Narrador não conseguiu falar com o serviço de voz: confira a internet deste PC.") from None


def _traduzir(codigo, detalhe):
    d = detalhe.lower()
    if codigo == 401:
        return "A chave do serviço de voz foi recusada. Confira em ⚙ → Voz do Narrador."
    if codigo in (402, 429) and ("quota" in d or "credit" in d or "billing" in d or codigo == 402):
        return "O serviço de voz recusou por falta de crédito (ou o limite do plano acabou)."
    if codigo == 429:
        return "O serviço de voz pediu para ir mais devagar (muitos pedidos). A próxima fala tenta de novo."
    if codigo == 404 and "voice" in d:
        return "A voz escolhida não existe nessa conta. Escolha outra em ⚙ → Voz do Narrador."
    return f"O serviço de voz respondeu com erro {codigo}. {detalhe[:120]}".strip()


# ---------------------------------------------------------------- vozes

def _indice(nome, n):
    return int(hashlib.md5(nome.strip().lower().encode("utf-8")).hexdigest(), 16) % n


def feminina(quem, entrada):
    return quem.strip().lower() == "padrao_npc_feminina" or str(entrada.get("voz", "")).startswith("pf_")


def vozes_eleven(cfg=None, renovar=False):
    """Vozes da conta da ElevenLabs: [{id, nome, genero}]. Guardadas por um dia."""
    try:
        cache = json.loads(CACHE_ELEVEN.read_text(encoding="utf-8"))
        if not renovar and time.time() - cache.get("quando", 0) < 86400 and cache.get("vozes"):
            return cache["vozes"]
    except (OSError, ValueError):
        pass
    k = chave("elevenlabs", cfg)
    if not k:
        raise ErroVoz("Falta a chave da ElevenLabs (⚙ → Voz do Narrador).")
    resp = json.loads(_pedir(ELEVEN_URL + "/voices", cabecalhos={"xi-api-key": k}, tempo=20))
    vozes = []
    for v in resp.get("voices", []):
        g = str((v.get("labels") or {}).get("gender", "")).lower()
        vozes.append({"id": v.get("voice_id", ""), "nome": v.get("name", ""),
                      "genero": "f" if g.startswith("f") else "m" if g.startswith("m") else ""})
    vozes = [v for v in vozes if v["id"]]
    seguro.gravar(CACHE_ELEVEN, json.dumps({"quando": time.time(), "vozes": vozes}, ensure_ascii=False))
    return vozes


def lista_vozes(prov, cfg=None):
    """Para o seletor da tela: [{id, nome}]."""
    if prov == "openai":
        return [{"id": v, "nome": d} for v, _, d in VOZES_OPENAI]
    if prov == "elevenlabs":
        return [{"id": v["id"], "nome": v["nome"] + {"m": " (masculina)", "f": " (feminina)"}.get(v["genero"], "")}
                for v in vozes_eleven(cfg, renovar=True)]
    return []


def voz_de(quem, entrada, prov, cfg):
    """A voz de quem fala, no serviço escolhido."""
    propria = entrada.get(prov) if quem.strip().lower() not in ("padrao_npc", "padrao_npc_feminina") else None
    if propria:
        return propria
    fem = feminina(quem, entrada)
    if prov == "openai":
        narr = cfg.get("voz_openai_narrador") or "onyx"
        if quem.strip().lower() == "narrador":
            return narr
        opcoes = [v for v, g, _ in VOZES_OPENAI if g == ("f" if fem else "m") and v != narr]
        return opcoes[_indice(quem, len(opcoes))]
    vozes = vozes_eleven(cfg)
    if not vozes:
        raise ErroVoz("A conta da ElevenLabs não tem nenhuma voz.")
    narr = cfg.get("voz_eleven_narrador") or next((v["id"] for v in vozes if v["genero"] == "m"), vozes[0]["id"])
    if quem.strip().lower() == "narrador":
        return narr
    opcoes = [v["id"] for v in vozes if v["genero"] == ("f" if fem else "m") and v["id"] != narr] \
        or [v["id"] for v in vozes if v["id"] != narr] or [narr]
    return opcoes[_indice(quem, len(opcoes))]


# ---------------------------------------------------------------- texto

def preparar(frase, prov, modelo=""):
    """Tira os marcadores de interpretação: pausas viram reticências; sons viram marcas do eleven_v3 ou somem."""
    v3 = prov == "elevenlabs" and modelo == "eleven_v3"

    def troca(m):
        nome = m.group(1).strip().lower()
        if nome in voz_marcas.PAUSAS:
            return " … … " if voz_marcas.PAUSAS[nome] >= 1.4 else " … "
        if v3 and nome in SONS_V3:
            return " " + SONS_V3[nome] + " "
        return " "
    texto = re.sub(r"\(([^()]{1,40})\)", troca, frase)
    return re.sub(r"\s+", " ", texto).strip(" ")


def partes(frase):
    """Divide em pedaços de até ~250 caracteres (a voz começa a tocar antes de tudo ficar pronto)."""
    return voz_marcas.frases(frase, limite=250) or ([frase] if frase.strip() else [])


# ---------------------------------------------------------------- geração

def gerar(texto, quem, emocao, entrada, prov, cfg):
    """MP3 de um pedaço de fala."""
    k = chave(prov, cfg)
    if not k:
        raise ErroVoz(f"Falta a chave da {'OpenAI' if prov == 'openai' else 'ElevenLabs'} (⚙ → Voz do Narrador).")
    voz = voz_de(quem, entrada, prov, cfg)
    tom = TONS.get(emocao, "")
    if prov == "openai":
        papel = ("o narrador de uma história de RPG, como um ator de audiolivro" if quem.strip().lower() == "narrador"
                 else f"o personagem {quem} numa história de RPG; interprete como um ator de radionovela")
        instrucoes = (f"Fale em português do Brasil, com sotaque brasileiro natural. Você é {papel}."
                      + (f" Tom: {tom}." if tom else " Tom: envolvente, com pausas naturais."))
        return _pedir(OPENAI_URL + "/audio/speech", {
            "model": cfg.get("modelo_openai_voz") or MODELO_OPENAI, "voice": voz, "input": texto,
            "instructions": instrucoes, "response_format": "mp3"},
            {"Authorization": "Bearer " + k})
    modelo = cfg.get("modelo_eleven") if cfg.get("modelo_eleven") in MODELOS_ELEVEN else MODELOS_ELEVEN[0]
    if modelo == "eleven_v3" and emocao in TAGS_V3:
        texto = TAGS_V3[emocao] + " " + texto
    corpo = {"text": texto, "model_id": modelo,
             "voice_settings": {"stability": ESTABILIDADE.get(emocao, 0.45), "similarity_boost": 0.75,
                                "style": 0.35, "use_speaker_boost": True}}
    if modelo != "eleven_v3":
        corpo["language_code"] = "pt"
    return _pedir(f"{ELEVEN_URL}/text-to-speech/{urllib.request.quote(voz)}?output_format=mp3_44100_128",
                  corpo, {"xi-api-key": k})


def ler_estado():
    try:
        d = json.loads(ESTADO.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _gravar_estado(d):
    CAMPANHA.mkdir(exist_ok=True)
    seguro.gravar(ESTADO, json.dumps(d, ensure_ascii=False))


def _limpar_antigos():
    PASTA.mkdir(parents=True, exist_ok=True)
    limite = time.time() - 600
    for f in PASTA.glob("*.mp3"):
        try:
            if f.stat().st_mtime < limite:
                f.unlink()
        except OSError:
            pass


def nova_fala():
    """Começa uma fala nova (a anterior para de tocar em todos os aparelhos). Devolve o id."""
    ident = secrets.token_hex(6)
    _gravar_estado({"id": ident, "partes": [], "completa": False, "erro": "", "criada": time.time()})
    return ident


def parar():
    _gravar_estado({"id": secrets.token_hex(6), "partes": [], "completa": True, "erro": "", "criada": time.time(),
                    "parada": True})


def falar(trechos, vozes, ident=None):
    """Gera os trechos em ordem, anotando cada parte pronta. Para sozinho se outra fala começar."""
    cfg = config()
    prov = provedor(cfg)
    ident = ident or nova_fala()
    _limpar_antigos()
    estado = ler_estado()
    try:
        for t in trechos:
            quem = t["quem"]
            entrada = vozes.get(quem) or vozes.get(quem.lower()) or vozes.get("padrao_npc") or {}
            emocao = t.get("emocao", "").strip("-")
            for pedaco in partes(preparar(t["frase"], prov, cfg.get("modelo_eleven", ""))):
                if not re.search(r"\w", pedaco):
                    continue
                audio = gerar(pedaco, quem, emocao, entrada, prov, cfg)
                if ler_estado().get("id") != ident:
                    return                       # uma fala nova começou: esta para aqui
                nome = ident + secrets.token_hex(6)
                (PASTA / f"{nome}.mp3").write_bytes(audio)
                estado["partes"].append(f"/fala/{nome}.mp3")
                _gravar_estado(estado)
    except ErroVoz as e:
        estado["erro"] = str(e)
        with LOG.open("a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + str(e) + "\n")
    if ler_estado().get("id") == ident:
        estado["completa"] = True
        _gravar_estado(estado)


def estado_publico():
    """O que a interface manda aos aparelhos: a fala atual e a idade dela (fala velha não toca ao abrir a página)."""
    d = ler_estado()
    if not d.get("id") or not na_nuvem():
        return None
    return {"id": d["id"], "partes": d.get("partes", []), "completa": bool(d.get("completa")),
            "erro": d.get("erro", ""), "idade": round(time.time() - float(d.get("criada", 0)), 1)}


def arquivo(nome):
    """/fala/<nome>.mp3 -> o arquivo, se existir (o nome é aleatório: difícil de adivinhar)."""
    if not re.fullmatch(r"[0-9a-f]{24}", nome):
        return None
    f = PASTA / f"{nome}.mp3"
    return f if f.exists() else None
