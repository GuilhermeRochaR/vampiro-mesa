"""
Marcadores de interpretação da narração (lidos pela voz, nunca falados).

No fala.txt, além de [quem|emoção] no começo de cada trecho, o Narrador pode pôr no meio do texto:
  (pausa) (pausa curta) (pausa longa) (silêncio)      -> silêncio de verdade
  (suspiro) (respira) (risada) (riso) (tosse) (grito) (hum) (soluço) -> som curto, interpretado pela voz
Qualquer outro (texto entre parênteses) é ignorado (não é lido).
"""
import re

PAUSAS = {"pausa curta": 0.35, "pausa": 0.7, "pausa longa": 1.4, "silêncio": 2.5, "silencio": 2.5}

# Sons: o modelo em português não tem marcadores próprios; viram uma onomatopeia dita com muita emoção.
SONS = {
    "suspiro": "Haaah...", "respira": "Hhhh...", "risada": "Ha, ha, ha!", "riso": "Heh.",
    "tosse": "Cof, cof.", "grito": "Aaaah!", "hum": "Hmm...", "soluço": "Hic...", "soluco": "Hic...",
}

# Chatterbox: emoção -> (exaggeration, cfg_weight, temperature, pausa depois do trecho em s)
# exaggeration alto = mais dramático; cfg_weight baixo = ritmo mais solto/lento.
EMOCOES_CB = {
    "calmo": (0.40, 0.50, 0.70, 0.35), "frio": (0.30, 0.60, 0.60, 0.40),
    "sussurro": (0.30, 0.40, 0.70, 0.50), "tenso": (0.70, 0.40, 0.80, 0.35),
    "misterioso": (0.55, 0.35, 0.80, 0.50), "triste": (0.65, 0.35, 0.80, 0.50),
    "ironico": (0.60, 0.50, 0.85, 0.35), "irônico": (0.60, 0.50, 0.85, 0.35),
    "raiva": (0.95, 0.30, 0.85, 0.25), "medo": (0.85, 0.30, 0.85, 0.25),
    "pressa": (0.60, 0.30, 0.80, 0.20), "animado": (0.75, 0.40, 0.85, 0.30),
    "solene": (0.50, 0.60, 0.70, 0.50),
}
PADRAO_CB = (0.50, 0.50, 0.80, 0.35)

_MARCA = re.compile(r"\(([^()]{1,40})\)")
_FRASE = re.compile(r"(?<=[.!?…])\s+")


_VIRGULA = re.compile(r"(?<=[,;:—])\s+")


def quebrar_longa(f, maximo=110):
    """Frase muito longa: quebra nas vírgulas, para a voz começar mais cedo."""
    if len(f) <= maximo:
        return [f]
    partes, atual = [], ""
    for p in _VIRGULA.split(f):
        if atual and len(atual) + len(p) > maximo:
            partes.append(atual)
            atual = p
        else:
            atual = (atual + " " + p).strip()
    if atual:
        partes.append(atual)
    return partes


def frases(texto, limite=220):
    """Divide em frases (para a voz começar logo), juntando as muito curtas."""
    saida = []
    divididas = [p for f in _FRASE.split(texto.strip()) for p in quebrar_longa(f.strip())]
    for f in divididas:
        f = f.strip()
        if not f:
            continue
        if saida and (len(saida[-1]) < 40 or len(saida[-1]) + len(f) < 80) and len(saida[-1]) + len(f) < limite:
            saida[-1] += " " + f
        else:
            saida.append(f)
    return saida


def encurtar_primeiro(lista):
    """O primeiro pedaço falado vira só o começo da frase (até a 1ª vírgula), para a voz sair logo."""
    for i, (tipo, valor) in enumerate(lista):
        if tipo != "fala":
            continue
        m = re.search(r"[,;:—]\s+", valor)
        if m and 12 <= m.start() <= 70 and len(valor) - m.end() > 15:
            lista[i:i + 1] = [("fala", valor[:m.start() + 1]), ("fala", valor[m.end():])]
        return lista
    return lista


def pedacos(texto, primeiro=False):
    """Lista de ("fala", texto) / ("pausa", segundos) / ("som", onomatopeia), na ordem.
    primeiro=True: é o começo da narração; o primeiro pedaço sai curto para tocar mais cedo."""
    if primeiro:
        return encurtar_primeiro(pedacos(texto))
    saida = []
    pos = 0
    for m in _MARCA.finditer(texto):
        antes = texto[pos:m.start()].strip()
        if antes:
            saida += [("fala", f) for f in frases(antes)]
        nome = m.group(1).strip().lower()
        if nome in PAUSAS:
            saida.append(("pausa", PAUSAS[nome]))
        elif nome in SONS:
            saida.append(("som", SONS[nome]))
        pos = m.end()
    resto = texto[pos:].strip()
    if resto:
        saida += [("fala", f) for f in frases(resto)]
    return saida
