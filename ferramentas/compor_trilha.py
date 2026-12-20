#!/usr/bin/env python3
"""
Compõe a trilha sonora da mesa do zero (síntese de som com numpy, nada baixado da internet) e grava em MP3
nas pastas de ferramentas/trilha/<clima>/, com o nome "composta-<clima>-N.mp3".

Cada faixa é um loop sem emenda (dá a volta sem corte): o tocador da mesa e os aparelhos repetem à vontade.
As suas próprias músicas nas mesmas pastas continuam valendo; este script nunca apaga nem substitui
um arquivo que não tenha criado.

Uso:
  py -3.12 ferramentas/compor_trilha.py              # compõe o que falta (4 faixas por clima)
  py -3.12 ferramentas/compor_trilha.py misterio medo  # só esses climas
  py -3.12 ferramentas/compor_trilha.py --refazer    # compõe de novo (outras melodias) por cima das compostas
  py -3.12 ferramentas/compor_trilha.py --faixas 3   # quantas faixas por clima
  py -3.12 ferramentas/compor_trilha.py --apagar     # apaga só as faixas compostas por este script
  py -3.12 ferramentas/compor_trilha.py --segundos 150

Climas: os do jogo (CLIMAS no sistema.py). O compositor sabe fazer: calmo, misterio, tensao, medo, combate,
triste, natureza, cidade, sagrado, elisio, umbra, ritual, horror, investigacao, e os momentos próprios de cada jogo:
cacada, frenesi, boate, refugio (Vampiro); caern, furia, perseguicao, wyrm (Lobisomem); biblioteca, loucura, mar,
revelacao (Cthulhu); taverna, masmorra, viagem, chefe, vitoria (Mighty Blade, D&D, Edital); estudo, prova (Edital).

Cada jogo tem a sua cara (ESTILOS, pelo ID do sistema.py): os instrumentos, a tonalidade, o espaço (reverberação)
e uma camada própria. Vampiro: órgão, piano gótico, cravo e um pulso eletrônico nas ruas. Lobisomem: flauta,
tambores de pele e uivos. Cthulhu: piano de época desafinado, teremim e o chiado do gramofone. Mighty Blade: cravo
dedilhado (alaúde), metais e caixa de marcha. D&D: harpa, cordas, flauta e o burburinho nas cidades. Edital: piano
com celesta, cordas claras e o tique-taque do relógio da prova.
"""
import argparse
import pathlib
import random
import sys
import time

import numpy as np
import soundfile as sf

AQUI = pathlib.Path(__file__).resolve().parent
PASTA = AQUI / "trilha"
SR = 44100
PREFIXO = "composta-"
sys.path.insert(0, str(AQUI))
import sistema  # noqa: E402  os climas deste jogo

# ================================================================ notas e escalas

NOTAS = {"C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "F": 5, "F#": 6, "Gb": 6, "G": 7,
         "G#": 8, "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11}


TRANSP = [0]          # semitons somados a toda nota (o estilo do jogo + a variação da faixa)


def hz(nota):
    """"A4" -> 440.0; também aceita número MIDI."""
    if isinstance(nota, (int, float, np.integer, np.floating)):
        return 440.0 * 2 ** ((nota + TRANSP[0] - 69) / 12)
    nome, oit = nota[:-1], int(nota[-1])
    return 440.0 * 2 ** ((NOTAS[nome] + 12 * (oit + 1) + TRANSP[0] - 69) / 12)


def midi(nota):
    nome, oit = nota[:-1], int(nota[-1])
    return NOTAS[nome] + 12 * (oit + 1)


ESCALAS = {
    "menor": [0, 2, 3, 5, 7, 8, 10], "harmonica": [0, 2, 3, 5, 7, 8, 11], "dorico": [0, 2, 3, 5, 7, 9, 10],
    "frigio": [0, 1, 3, 5, 7, 8, 10], "maior": [0, 2, 4, 5, 7, 9, 11], "pentamenor": [0, 3, 5, 7, 10],
}


def escala(tonica_midi, nome, de=-12, ate=24):
    graus = ESCALAS[nome]
    return [tonica_midi + o + g for o in range(de, ate + 1, 12) for g in graus if de <= o + g <= ate]


# ================================================================ peças de som

def t_(n):
    return np.arange(n) / SR


def adsr(n, a=0.01, d=0.1, s=0.8, r=0.2):
    a, d, r = int(a * SR), int(d * SR), int(r * SR)
    e = np.full(n, s, dtype=np.float32)
    a = min(a, n)
    e[:a] = np.linspace(0, 1, a, endpoint=False) if a else e[:a]
    d = min(d, n - a)
    e[a:a + d] = np.linspace(1, s, d, endpoint=False) if d else e[a:a + d]
    r = min(r, n)
    if r:
        e[n - r:] *= np.linspace(1, 0, r)
    return e


def aditivo(f, n, harm, vib=0.0, vib_hz=5.0, fase=None, detune=0.0):
    """Som de harmônicos [(k, amp)], com vibrato opcional; corta o que passa de ~16 kHz."""
    t = t_(n)
    inst = f * (1 + detune) * (1 + vib * np.sin(2 * np.pi * vib_hz * t + (fase or 0)))
    ph = 2 * np.pi * np.cumsum(inst) / SR
    out = np.zeros(n, dtype=np.float64)
    for k, a in harm:
        if f * k < 16000:
            out += a * np.sin(k * ph + (fase or 0) * k)
    return out


def serra(nharm=14, brilho=1.0):
    return [(k, (1 / k) * np.exp(-(k - 1) * 0.18 / brilho)) for k in range(1, nharm + 1)]


CACHE = {}


def pad(f, dur, brilho=0.7, vozes=3, a=1.8, r=2.2, vib=0.002):
    """Cordas/sintetizador suave: serras desafinadas e abafadas, entrada e saída lentas. Estéreo."""
    chave = ("pad", round(f, 3), round(dur, 3), brilho, vozes, a, r, vib)
    if chave in CACHE:
        return CACHE[chave]
    n = int((dur + r) * SR)
    L = np.zeros(n)
    R = np.zeros(n)
    for v in range(vozes):
        dt = (v - (vozes - 1) / 2) * 0.0035
        s = aditivo(f, n, serra(12, brilho), vib=vib, vib_hz=4.5 + v * 0.7, fase=v * 1.7, detune=dt)
        pan = 0.5 + (v - (vozes - 1) / 2) * 0.3
        L += s * (1 - pan)
        R += s * pan
    e = adsr(n, a, 0.5, 0.85, r)
    out = np.stack([L * e, R * e], 1) / vozes
    CACHE[chave] = out
    return out


FORMANTES = {"a": [(730, 1.0, 90), (1090, 0.5, 110), (2440, 0.25, 160)],
             "o": [(570, 1.0, 80), (840, 0.45, 100), (2410, 0.15, 160)],
             "u": [(300, 1.0, 60), (870, 0.3, 100), (2240, 0.08, 160)]}


def coro(f, dur, vogal="a", vozes=4, a=1.5, r=2.0):
    """Coro "aah": harmônicos com o peso das formantes da vogal, várias vozes com vibrato."""
    chave = ("coro", round(f, 3), round(dur, 3), vogal, vozes)
    if chave in CACHE:
        return CACHE[chave]
    n = int((dur + r) * SR)
    L = np.zeros(n)
    R = np.zeros(n)
    for v in range(vozes):
        harm = []
        for k in range(1, 40):
            fk = f * k
            if fk > 5000:
                break
            amp = sum(g * np.exp(-((fk - c) / bw) ** 2 / 2) for c, g, bw in FORMANTES[vogal]) + 0.02 / k
            harm.append((k, amp))
        s = aditivo(f, n, harm, vib=0.006, vib_hz=5.2 + v * 0.31, fase=v * 2.1, detune=(v - vozes / 2) * 0.003)
        pan = (v + 0.5) / vozes
        L += s * (1 - pan)
        R += s * pan
    e = adsr(n, a, 0.4, 0.9, r)
    out = np.stack([L * e, R * e], 1) / vozes * 0.9
    CACHE[chave] = out
    return out


def orgao(f, dur, a=0.08, r=1.2):
    harm = [(0.5, 0.5), (1, 1.0), (2, 0.55), (3, 0.35), (4, 0.3), (6, 0.15), (8, 0.12)]
    n = int((dur + r) * SR)
    s = aditivo(f, n, harm) * (1 + 0.04 * np.sin(2 * np.pi * 6.2 * t_(n)))
    s *= adsr(n, a, 0.2, 0.92, r)
    return np.stack([s * 0.95, s], 1) * 0.5


def piano(f, dur=3.0, vel=0.8):
    """Piano simples: harmônicos levemente desafinados, os agudos somem antes; batida do martelo."""
    chave = ("piano", round(f, 3), round(dur, 2), round(vel, 2))
    if chave in CACHE:
        return CACHE[chave]
    n = int(dur * SR)
    t = t_(n)
    B = 0.0004
    out = np.zeros(n)
    for k in range(1, 12):
        fk = f * k * np.sqrt(1 + B * k * k)
        if fk > 12000:
            break
        decai = 1.2 + 0.9 * k + f / 300
        out += (vel ** (0.5 + k * 0.15)) / k ** 1.1 * np.sin(2 * np.pi * fk * t) * np.exp(-t * decai)
    martelo = np.random.default_rng(int(f)).standard_normal(int(0.004 * SR)) * 0.08 * vel
    out[:len(martelo)] += martelo
    out *= adsr(n, 0.002, 0.05, 1.0, 0.25)
    res = np.stack([out, out], 1) * 0.5
    CACHE[chave] = res
    return res


def caixinha(f, dur=2.5):
    """Caixinha de música / celesta."""
    n = int(dur * SR)
    t = t_(n)
    s = np.sin(2 * np.pi * f * t) * np.exp(-t * 2.2) + 0.35 * np.sin(2 * np.pi * f * 3.98 * t) * np.exp(-t * 6) \
        + 0.12 * np.sin(2 * np.pi * f * 8.1 * t) * np.exp(-t * 11)
    s *= adsr(n, 0.001, 0.02, 1, 0.1)
    return np.stack([s, s], 1) * 0.45


def sino(f, dur=7.0):
    """Sino de igreja: parciais inarmônicos com decaimento longo."""
    n = int(dur * SR)
    t = t_(n)
    parc = [(0.5, 0.6, 0.5), (1.0, 1.0, 0.7), (1.19, 0.55, 0.9), (1.5, 0.45, 1.1), (2.0, 0.5, 1.4),
            (2.52, 0.3, 1.8), (3.0, 0.2, 2.2), (4.07, 0.12, 3.0)]
    s = sum(a * np.sin(2 * np.pi * f * p * t + p) * np.exp(-t * d) for p, a, d in parc)
    s *= adsr(n, 0.002, 0.01, 1, 0.3)
    return np.stack([s, s * 0.97], 1) * 0.35


def cravo(f, dur=1.6, brilho=0.5):
    """Cravo: Karplus-Strong (corda dedilhada), calculado um período por vez."""
    N = max(2, int(round(SR / f)))
    n = int(dur * SR)
    rng = np.random.default_rng(int(f * 7))
    buf = rng.uniform(-1, 1, N)
    saida = np.empty(n + N)
    saida[:N] = buf
    pos = N
    perda = 0.996 if f < 400 else 0.992
    while pos < n + N:
        ant = saida[pos - N:pos]
        prox = perda * (brilho * ant + (1 - brilho) * np.roll(ant, 1))
        k = min(N, n + N - pos)
        saida[pos:pos + k] = prox[:k]
        pos += k
    s = saida[N:] * adsr(n, 0.001, 0.05, 1, 0.08)
    return np.stack([s * 0.9, s], 1) * 0.35


def tambor(f0=110, f1=45, dur=1.2, ruido=0.35, seed=0):
    """Taiko / bumbo: seno que cai de tom + estalo de ruído abafado."""
    n = int(dur * SR)
    t = t_(n)
    freq = f1 + (f0 - f1) * np.exp(-t * 18)
    s = np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-t * 4.5)
    rng = np.random.default_rng(seed)
    ru = passa_baixa(rng.standard_normal(n), 900) * np.exp(-t * 30) * ruido
    s = (s + ru) * adsr(n, 0.001, 0.01, 1, 0.05)
    return np.stack([s, s], 1) * 0.8


def coracao(dur=0.9):
    a = tambor(70, 38, 0.35, 0.1, 1)
    b = tambor(60, 34, 0.4, 0.1, 2) * 0.7
    out = np.zeros((int(dur * SR), 2))
    misturar(out, a, 0)
    misturar(out, b, 0.22)
    return out


def tique(seed=0):
    n = int(0.05 * SR)
    rng = np.random.default_rng(seed)
    s = passa_alta(rng.standard_normal(n), 2500) * np.exp(-t_(n) * 160)
    return np.stack([s, s], 1) * 0.25


def flauta(f, dur=1.5, vel=0.7):
    """Flauta de madeira: poucos harmônicos, vibrato e o sopro (ruído na altura da nota)."""
    chave = ("flauta", round(f, 3), round(dur, 2), round(vel, 2))
    if chave in CACHE:
        return CACHE[chave]
    n = int((dur + 0.35) * SR)
    s = aditivo(f, n, [(1, 1), (2, 0.32), (3, 0.14), (4, 0.05), (5, 0.02)], vib=0.005, vib_hz=5.2)
    sopro = passa_banda(ruido(n, int(f) % 997, False), min(f * 2, 9000), f * 0.8) * 0.5
    s = (s + sopro) * adsr(n, 0.07, 0.15, 0.8, 0.3) * (0.6 + 0.4 * vel)
    res = np.stack([s, s * 0.97], 1) * 0.42
    CACHE[chave] = res
    return res


def harpa(f, dur=2.6, vel=0.7):
    """Harpa / lira: corda beliscada, brilhante no ataque e que some devagar."""
    chave = ("harpa", round(f, 3), round(dur, 2), round(vel, 2))
    if chave in CACHE:
        return CACHE[chave]
    n = int(dur * SR)
    t = t_(n)
    s = np.zeros(n)
    for k in range(1, 8):
        if f * k < 14000:
            s += (vel ** (0.6 + 0.2 * k)) / k ** 1.6 * np.sin(2 * np.pi * f * k * t + k) * np.exp(-t * (1.1 + 0.9 * k + f / 900))
    s *= adsr(n, 0.002, 0.03, 1, 0.2)
    res = np.stack([s * 0.95, s], 1) * 0.5
    CACHE[chave] = res
    return res


def metais(f, dur, brilho=1.0, a=0.25, r=0.7):
    """Metais (trompa, trombeta): serra que abre o brilho na entrada, com vibrato leve."""
    chave = ("metais", round(f, 3), round(dur, 2), brilho, a, r)
    if chave in CACHE:
        return CACHE[chave]
    n = int((dur + r) * SR)
    s = aditivo(f, n, serra(16, brilho), vib=0.003, vib_hz=5.5) + 0.5 * aditivo(f, n, serra(10, brilho * 0.6), detune=0.003)
    s = passa_baixa(s, 900 + 2600 * brilho, 1) * adsr(n, a, 0.25, 0.75, r)
    res = np.stack([s, s * 0.96], 1) * 0.28
    CACHE[chave] = res
    return res


def teremim(f, dur=3.0, vel=0.7):
    """Teremim (o som da ficção científica antiga): seno que desliza até a nota e treme muito."""
    n = int((dur + 0.6) * SR)
    t = t_(n)
    inst = f * (0.94 + 0.06 * (1 - np.exp(-t * 6))) * (1 + 0.012 * np.sin(2 * np.pi * 6.3 * t))
    ph = 2 * np.pi * np.cumsum(inst) / SR
    s = (np.sin(ph) + 0.15 * np.sin(2 * ph)) * adsr(n, 0.25, 0.2, 0.85, 0.6) * vel
    return np.stack([s, s * 0.95], 1) * 0.3


def caixa(seed=0, vol=1.0):
    """Caixa de marcha: esteira (ruído) + o corpo do tambor."""
    n = int(0.25 * SR)
    t = t_(n)
    s = (passa_banda(ruido(n, seed, False), 2600, 1600) * np.exp(-t * 22) + np.sin(2 * np.pi * 190 * t) * np.exp(-t * 35) * 0.6) * vol
    return np.stack([s, s], 1) * 0.35


def chimbal(seed=0, aberto=False):
    n = int((0.25 if aberto else 0.06) * SR)
    s = passa_alta(ruido(n, seed, False), 7000) * np.exp(-t_(n) * (14 if aberto else 70))
    return np.stack([s, s], 1) * 0.22


def bumbo():
    return tambor(130, 42, 0.45, 0.12, 7) * 0.9


def uivo(dur=3.5, seed=0):
    """Uivo de lobo ao longe: voz em "u" que sobe, segura e cai."""
    n = int(dur * SR)
    x = np.linspace(0, 1, n)
    base = np.random.default_rng(seed).uniform(380, 460)
    fr = base * (1 + 0.45 * np.sin(np.pi * np.minimum(x * 1.4, 1)) - 0.25 * np.maximum(x - 0.7, 0) / 0.3)
    fr *= 1 + 0.01 * np.sin(2 * np.pi * 5.5 * x * dur)
    ph = 2 * np.pi * np.cumsum(fr) / SR
    s = (np.sin(ph) + 0.25 * np.sin(2 * ph) + 0.08 * np.sin(3 * ph)) * adsr(n, dur * 0.25, 0.2, 0.9, dur * 0.35)
    s = passa_baixa(s, 1500, 1)
    return np.stack([s, s * 0.9], 1) * 0.3


def murmurio(n, seed):
    """Burburinho de gente conversando (taverna, mercado): ruído na faixa da voz que sobe e desce rápido."""
    return passa_banda(ruido(n, seed), 650, 380) * (0.5 + 0.5 * lfo_lento(n, seed + 1, 2.5, 0.2))[:, None]


def chiado_vinil(n, seed):
    """O chiado e os estalos de um disco de gramofone."""
    rng = np.random.default_rng(seed)
    x = passa_baixa(passa_alta(ruido(n, seed), 1200), 6000) * 0.05
    caida = np.exp(-np.arange(60) / 8)[:, None]
    for _ in range(int(n / SR * 9)):
        i = int(rng.integers(0, n - 200))
        x[i:i + 60] += rng.uniform(-0.6, 0.6) * caida
    return x


def ondas(n, seed, periodo=9.0):
    """Mar: ondas que quebram e voltam (ruído grave e médio que respira)."""
    resp = (0.5 + 0.5 * np.sin(2 * np.pi * t_(n) / periodo + seed)) ** 2.2
    x = passa_baixa(ruido(n, seed), 900, 2) * (0.25 + resp)[:, None]
    return x + passa_banda(ruido(n, seed + 1), 2800, 1500) * (resp ** 2)[:, None] * 0.5


def gota(seed=0):
    m = int(0.18 * SR)
    f0 = np.random.default_rng(seed).uniform(900, 1800)
    fr = f0 * (1 + 0.6 * np.exp(-t_(m) * 40))
    s = np.sin(2 * np.pi * np.cumsum(fr) / SR) * np.exp(-t_(m) * 28)
    return np.stack([s, s], 1) * 0.3


# ================================================================ filtros, ruído e espaço

def filtro_fft(x, ganho):
    """Filtra pelo espectro: ganho(freqs) -> multiplicador. x mono ou estéreo."""
    if x.ndim == 2:
        return np.stack([filtro_fft(x[:, c], ganho) for c in range(x.shape[1])], 1)
    X = np.fft.rfft(x)
    fr = np.fft.rfftfreq(len(x), 1 / SR)
    return np.fft.irfft(X * ganho(fr), len(x))


def passa_baixa(x, corte, ordem=2):
    return filtro_fft(x, lambda f: 1 / np.sqrt(1 + (f / corte) ** (2 * ordem)))


def passa_alta(x, corte, ordem=2):
    return filtro_fft(x, lambda f: 1 / np.sqrt(1 + (corte / np.maximum(f, 1e-3)) ** (2 * ordem)))


def passa_banda(x, centro, largura):
    return filtro_fft(x, lambda f: np.exp(-((f - centro) / largura) ** 2 / 2))


def ruido(n, seed, estereo=True):
    rng = np.random.default_rng(seed)
    return rng.standard_normal((n, 2) if estereo else n)


def lfo_lento(n, seed, vel=0.1, minimo=0.0):
    """Curva aleatória suave entre `minimo` e 1 (vento, ondas de trânsito)."""
    rng = np.random.default_rng(seed)
    pontos = max(4, int(n / SR * vel) + 4)
    v = rng.uniform(0, 1, pontos)
    x = np.linspace(0, pontos - 1, n)
    c = np.interp(x, np.arange(pontos), v)
    c = passa_baixa(c, max(0.05, vel), 1)
    c = (c - c.min()) / (np.ptp(c) + 1e-9)
    return minimo + (1 - minimo) * c


REV = [1.0, 1.0]      # multiplicadores do estilo: tamanho da sala e quanto de reverberação


def reverb(x, seg=3.0, molhado=0.35, brilho=4000, seed=11, pre=0.02):
    """Reverberação por convolução com uma resposta de ruído que decai (sala grande, igreja)."""
    seg, molhado = seg * REV[0], min(0.85, molhado * REV[1])
    n = int(seg * SR)
    rng = np.random.default_rng(seed)
    t = t_(n)
    ir = rng.standard_normal((n, 2)) * np.exp(-t * 6.9 / seg)[:, None]
    ir = passa_baixa(ir, brilho, 1)
    ir[:int(pre * SR)] = 0
    ir /= np.sqrt((ir ** 2).sum(0, keepdims=True))
    tam = len(x) + n
    nfft = 1 << (tam - 1).bit_length()
    mol = np.stack([np.fft.irfft(np.fft.rfft(x[:, c], nfft) * np.fft.rfft(ir[:, c], nfft), nfft)[:tam]
                    for c in range(2)], 1)
    seco = np.zeros_like(mol)
    seco[:len(x)] = x
    return seco * (1 - molhado * 0.5) + mol * molhado


# ================================================================ montagem

class Faixa:
    """Buffer com sobra no fim; no final a sobra volta para o começo (o loop não tem emenda)."""

    def __init__(self, segundos, sobra=14):
        self.L = int(segundos * SR)
        self.buf = np.zeros((self.L + int(sobra * SR), 2))

    def por(self, som, quando, vol=1.0, pan=0.0):
        i = int(quando * SR) % self.L
        g = np.array([min(1, 1 - pan), min(1, 1 + pan)]) * vol
        k = min(len(som), len(self.buf) - i)
        self.buf[i:i + k] += som[:k] * g

    def camada(self, som, vol=1.0):
        """Som contínuo do tamanho do loop (ambiente)."""
        k = min(len(som), len(self.buf))
        self.buf[:k] += som[:k] * vol

    def fechar(self, rev=None):
        x = self.buf
        if rev:
            x = reverb(x, **rev)
        out = x[:self.L].copy()
        resto = x[self.L:]
        while len(resto):
            k = min(len(resto), self.L)
            out[:k] += resto[:k]
            resto = resto[k:]
        return out


def misturar(dest, som, quando):
    i = int(quando * SR)
    k = min(len(som), len(dest) - i)
    if k > 0:
        dest[i:i + k] += som[:k]


def ambiente_loop(gerar, segundos, cruz=6.0):
    """Ambiente contínuo que dá a volta sem emenda: gera um pouco a mais e funde o fim com o começo."""
    n, c = int(segundos * SR), int(cruz * SR)
    x = gerar(n + c)
    r = np.linspace(0, np.pi / 2, c)                      # potência constante: ruídos diferentes não perdem volume
    entra, sai = np.sin(r), np.cos(r)
    if x.ndim == 2:
        entra, sai = entra[:, None], sai[:, None]
    out = x[:n].copy()
    out[:c] = x[:c] * entra + x[n:n + c] * sai
    return out


def acorde(raiz, tipo="m", inv=0):
    iv = {"m": [0, 3, 7], "M": [0, 4, 7], "m7": [0, 3, 7, 10], "M7": [0, 4, 7, 11], "7": [0, 4, 7, 10],
          "dim": [0, 3, 6], "sus4": [0, 5, 7], "m9": [0, 3, 7, 10, 14], "add9": [0, 4, 7, 14]}[tipo]
    notas = [raiz + i for i in iv]
    for _ in range(inv):
        notas = notas[1:] + [notas[0] + 12]
    return notas


def melodia(rng, notas_escala, n, centro, salto=2, pausa=0.25):
    """Passeio pela escala, com mais passos curtos que saltos, voltando ao centro de vez em quando."""
    idx = min(range(len(notas_escala)), key=lambda i: abs(notas_escala[i] - centro))
    saida = []
    for _ in range(n):
        if rng.random() < pausa:
            saida.append(None)
            continue
        passo = int(rng.choice([-2, -1, -1, 0, 1, 1, 2] + ([-salto, salto] if salto > 2 else [])))
        if abs(notas_escala[idx] - centro) > 9:
            passo = -1 if notas_escala[idx] > centro else 1
        idx = max(0, min(len(notas_escala) - 1, idx + passo))
        saida.append(notas_escala[idx])
    return saida


def normalizar(x, rms_alvo=0.11, pico=0.93):
    rms = np.sqrt((x ** 2).mean()) + 1e-9
    x = x * (rms_alvo / rms)
    p = np.abs(x).max()
    if p > pico:                     # limitador suave: o som baixo passa igual, o pico nunca passa de `pico`
        x = np.tanh(x / pico) * pico
    return x.astype(np.float32)


# ================================================================ os climas

def c_calmo(seg, rng, v):
    f = Faixa(seg)
    ton = midi("A3") if v % 2 == 0 else midi("D3")
    prog = [(0, "m7"), (-4, "M7"), (3, "M7"), (-2, "add9")] if v % 2 == 0 else [(0, "M7"), (5, "M7"), (-3, "m7"), (7, "sus4")]
    bpm = 66
    comp = 4 * 60 / bpm * 2                        # dois compassos por acorde
    t = 0.0
    k = 0
    esc = escala(ton + 12, "dorico" if v % 2 == 0 else "maior", 0, 19)
    while t < seg - 0.1:
        r, tp = prog[k % len(prog)]
        notas = acorde(ton + r, tp)
        for nn in notas:
            f.por(pad(hz(nn - 12), comp, brilho=0.45, a=2.5, r=3), t, 0.10)
        f.por(pad(hz(ton + r - 24), comp, brilho=0.3, vozes=2), t, 0.10)
        arp = notas + [notas[1] + 12, notas[2] + 12]
        passo = 60 / bpm / 2
        for i in range(int(comp / passo)):
            if rng.random() < 0.82:
                nota = arp[(i * 2 + (i // 4)) % len(arp)]
                f.por(piano(hz(nota), 2.6, 0.45 + 0.2 * rng.random()), t + i * passo + rng.normal(0, 0.008), 0.32,
                      pan=rng.uniform(-0.3, 0.3))
        mel = melodia(rng, esc, 8, ton + 19, pausa=0.4)
        for i, m in enumerate(mel):
            if m:
                f.por(piano(hz(m), 3.0, 0.65), t + i * comp / 8, 0.30, pan=0.15)
        t += comp
        k += 1
    return f.fechar({"seg": 3.2, "molhado": 0.4})


def c_misterio(seg, rng, v):
    f = Faixa(seg)
    ton = midi("D3") if v % 2 == 0 else midi("E3")
    prog = [(0, "m"), (-4, "M"), (-7, "m"), (-5, "M"), (0, "m"), (1, "M"), (-2, "M"), (0, "sus4")]
    dur = 7.5
    n_drone = int((seg + 2) * SR)
    drone = aditivo(hz(ton - 24), n_drone, [(1, 1), (2, 0.4), (3, 0.25), (1.5, 0.3)]) * lfo_lento(n_drone, 3, 0.15, 0.5)
    f.camada(np.stack([drone, drone * 0.95], 1) * 0.11)
    t, k = 0.0, 0
    esc = escala(ton + 12, "pentamenor", 0, 19)
    while t < seg - 0.1:
        r, tp = prog[k % len(prog)]
        for nn in acorde(ton + r, tp):
            f.por(pad(hz(nn), dur, brilho=0.35, a=3, r=4, vib=0.003), t, 0.085)
        mel = melodia(rng, esc, 6, ton + 19, pausa=0.45)
        for i, m in enumerate(mel):
            if m:
                q = t + i * dur / 6 + rng.uniform(0, 0.25)
                f.por(caixinha(hz(m + 12)), q, 0.22, pan=rng.uniform(-0.6, 0.6))
                if rng.random() < 0.3:
                    f.por(caixinha(hz(m + 12)), q + 0.42, 0.08, pan=rng.uniform(-0.8, 0.8))   # eco
        t += dur
        k += 1
    return f.fechar({"seg": 5.5, "molhado": 0.55, "brilho": 3000})


def c_tensao(seg, rng, v):
    f = Faixa(seg)
    ton = midi("C2") if v % 2 == 0 else midi("F2")
    n = int((seg + 2) * SR)
    d1 = aditivo(hz(ton), n, serra(8, 0.4))
    d2 = aditivo(hz(ton + 1), n, serra(6, 0.3)) * lfo_lento(n, 5, 0.12)
    f.camada(np.stack([d1 * 0.9 + d2 * 0.5, d1 * 0.85 + d2 * 0.6], 1) * 0.07)
    bpm = 62
    batida = 60 / bpm
    i = 0
    while i * batida < seg:
        f.por(coracao(), i * batida, 0.55)
        if i % 2 == 0:
            f.por(tique(i), i * batida + batida / 2, 0.35, pan=0.4)
        i += 1
    colcheia = batida / 2
    for j in range(int(seg / colcheia)):
        if (j // 16) % 4 in (1, 2, 3):
            vol = 0.05 + 0.05 * ((j % 64) / 64)
            s = aditivo(hz(ton + 12), int(colcheia * 0.7 * SR), serra(10, 0.6)) * adsr(int(colcheia * 0.7 * SR), 0.005, 0.05, 0.6, 0.05)
            f.por(np.stack([s, s], 1), j * colcheia, vol)
    t = 4.0
    while t < seg - 6:
        cl = [ton + 24 + rng.choice([0, 1, 6, 11]), ton + 25 + 12, ton + 30]
        for nn in cl:
            f.por(pad(hz(nn), 5, brilho=1.0, a=4, r=1.5, vib=0.004), t, 0.05)
        t += rng.uniform(9, 15)
    return f.fechar({"seg": 2.5, "molhado": 0.3})


def c_medo(seg, rng, v):
    f = Faixa(seg)
    n = int((seg + 2) * SR)
    sub = passa_baixa(ruido(n, 21), 70, 3) * lfo_lento(n, 22, 0.2, 0.3)[:, None]
    f.camada(sub * 1.6)
    ton = midi("C2") if v % 2 == 0 else midi("D#2")
    d = aditivo(hz(ton), n, [(1, 1), (1.414, 0.5), (2.03, 0.3)])          # trítono desafinado
    f.camada(np.stack([d, d], 1) * 0.08)
    t = 2.0
    while t < seg - 3:
        tipo = rng.choice(["guincho", "sino", "subida", "cluster"])
        if tipo == "guincho":
            dur = rng.uniform(2, 4)
            m = int(dur * SR)
            fr = rng.uniform(1800, 2800) * (1 + 0.15 * np.sin(np.linspace(0, rng.uniform(3, 9), m))) * np.linspace(1, rng.uniform(0.7, 1.3), m)
            s = np.sin(2 * np.pi * np.cumsum(fr) / SR) * adsr(m, dur * 0.4, 0.1, 0.7, dur * 0.4)
            f.por(np.stack([s, s], 1), t, 0.05, pan=rng.uniform(-0.8, 0.8))
        elif tipo == "sino":
            f.por(sino(hz(ton + 36 + rng.choice([0, 1, 6])), 6), t, 0.18, pan=rng.uniform(-0.5, 0.5))
        elif tipo == "subida":
            dur = rng.uniform(3, 6)
            m = int(dur * SR)
            s = passa_banda(ruido(m, int(t * 10)), 1500, 900) * (np.linspace(0, 1, m) ** 3)[:, None]
            s[-int(0.03 * SR):] *= np.linspace(1, 0, int(0.03 * SR))[:, None]
            f.por(s, t, 0.35)
            f.por(tambor(80, 30, 1.5, 0.6, int(t)), t + dur, 0.6)
        else:
            for nn in [ton + 24, ton + 25, ton + 30, ton + 31]:
                f.por(pad(hz(nn), 4, brilho=1.2, a=0.05, r=2.5, vib=0.01), t, 0.05)
        t += rng.uniform(6, 12)
    for i in range(int(seg / 0.75)):
        if (i // 20) % 3 == 1:
            f.por(coracao(0.6), i * 0.75, 0.45)
    return f.fechar({"seg": 6.0, "molhado": 0.5, "brilho": 2500})


def c_combate(seg, rng, v):
    f = Faixa(seg)
    ton = midi("D2") if v % 2 == 0 else midi("A1")
    bpm = 138 if v % 2 == 0 else 126
    b = 60 / bpm
    prog = [(0, "m"), (-2, "M"), (-4, "M"), (-5, "M")] if v % 2 == 0 else [(0, "m"), (3, "M"), (-2, "M"), (-5, "7")]
    padrao = [1, 0, 0, 1, 0, 0, 1, 0, 1, 0, 0, 1, 0, 1, 1, 1]
    comp = 4 * b
    t, k = 0.0, 0
    while t < seg - 0.05:
        r, tp = prog[k % len(prog)]
        notas = acorde(ton + r, tp)
        for i, on in enumerate(padrao):
            q = t + i * b / 4
            if on:
                f.por(tambor(95 if i % 4 == 0 else 120, 42, 0.9, 0.5, i + k), q, 0.75 if i % 4 == 0 else 0.5,
                      pan=0.2 * (i % 2 - 0.5))
            m = int(b / 4 * 0.8 * SR)
            nota = notas[0] + (12 if i % 4 == 2 else 0) + (7 if i % 8 == 6 else 0)
            s = aditivo(hz(nota + 12), m, serra(14, 0.8)) * adsr(m, 0.004, 0.06, 0.5, 0.04)
            f.por(np.stack([s, s * 0.95], 1), q, 0.07)
        if k % 2 == 0:
            for nn in notas:
                m = int(b * 1.5 * SR)
                s = aditivo(hz(nn + 24), m, serra(16, 1.3)) * adsr(m, 0.02, 0.25, 0.4, 0.3)
                f.por(np.stack([s, s], 1), t, 0.05)
        for nn in notas[:2]:
            f.por(coro(hz(nn + 24), comp, "a", a=0.6, r=1), t, 0.06)
        t += comp
        k += 1
    return f.fechar({"seg": 2.2, "molhado": 0.28})


def c_triste(seg, rng, v):
    f = Faixa(seg)
    ton = midi("A2") if v % 2 == 0 else midi("C3")
    prog = [(0, "m"), (-4, "M"), (3, "M"), (-5, "M")] if v % 2 == 0 else [(0, "m"), (5, "m"), (-2, "M"), (7, "M")]
    bpm = 58
    comp = 4 * 60 / bpm
    esc = escala(ton + 24, "harmonica" if v % 2 else "menor", -5, 14)
    t, k = 0.0, 0
    while t < seg - 0.1:
        r, tp = prog[k % len(prog)]
        notas = acorde(ton + r, tp)
        for nn in notas:
            f.por(pad(hz(nn + 12), comp, brilho=0.4, a=2.5, r=3, vib=0.004), t, 0.07)
        f.por(piano(hz(notas[0]), 4, 0.6), t, 0.3)
        for i, nn in enumerate([notas[1] + 12, notas[2] + 12, notas[0] + 24]):
            f.por(piano(hz(nn), 3, 0.4), t + (i + 1) * comp / 4, 0.2)
        mel = melodia(rng, esc, 4, ton + 26, pausa=0.3)
        for i, m in enumerate(mel):
            if m:
                dur = comp / 4 * (2 if rng.random() < 0.3 else 1)
                s = aditivo(hz(m - 12), int((dur + 0.6) * SR), serra(14, 0.7), vib=0.006, vib_hz=5.3)
                s *= adsr(len(s), 0.25, 0.3, 0.8, 0.6)
                f.por(np.stack([s, s * 0.92], 1), t + i * comp / 4, 0.07, pan=-0.2)
        t += comp
        k += 1
    return f.fechar({"seg": 4.0, "molhado": 0.45})


def c_natureza(seg, rng, v):
    f = Faixa(seg)
    vento = ambiente_loop(lambda n: passa_banda(ruido(n, 31 + v), 500, 380) * lfo_lento(n, 32 + v, 0.15, 0.15)[:, None], seg)
    f.camada(vento * 0.9)
    folhas = ambiente_loop(lambda n: passa_alta(ruido(n, 33 + v), 3500) * (lfo_lento(n, 34 + v, 0.3, 0.0) ** 2)[:, None], seg)
    f.camada(folhas * 0.12)
    if v % 2 == 0:                                       # noite: grilos e coruja
        for g in range(3):
            freq = rng.uniform(4200, 5200)
            n = int((seg + 1) * SR)
            t = t_(n)
            pulso = (np.sin(2 * np.pi * rng.uniform(25, 40) * t) > 0.3).astype(float)
            surtos = (np.sin(2 * np.pi * rng.uniform(0.6, 1.1) * t + g) > -0.2).astype(float)
            s = np.sin(2 * np.pi * freq * t) * passa_baixa(pulso * surtos, 300, 1) * lfo_lento(n, 40 + g, 0.05, 0.4)
            p = rng.uniform(-0.7, 0.7)
            f.camada(np.stack([s * (1 - p), s * (1 + p)], 1) * 0.012)
        t = 8.0
        while t < seg - 4:
            for h, (fr, du) in enumerate([(380, 0.35), (360, 0.9)]):
                m = int(du * SR)
                s = np.sin(2 * np.pi * fr * t_(m) * (1 - 0.04 * t_(m))) * adsr(m, 0.08, 0.1, 0.8, 0.25)
                f.por(np.stack([s, s], 1), t + h * 0.55, 0.08, pan=rng.uniform(-0.6, 0.6))
            t += rng.uniform(18, 35)
    else:                                                # chuva na mata e trovão longe
        chuva = ambiente_loop(lambda n: passa_banda(ruido(n, 50), 2500, 1800), seg)
        f.camada(chuva * 0.22)
        for _ in range(int(seg * 9)):
            q = rng.uniform(0, seg)
            m = int(0.02 * SR)
            gota = np.sin(2 * np.pi * rng.uniform(1500, 4000) * t_(m)) * np.exp(-t_(m) * 300)
            f.por(np.stack([gota, gota], 1), q, rng.uniform(0.01, 0.04), pan=rng.uniform(-1, 1))
        t = 10.0
        while t < seg - 8:
            m = int(7 * SR)
            tr = passa_baixa(ruido(m, int(t)), 120, 2) * (np.exp(-t_(m) * 0.6) * (1 - np.exp(-t_(m) * 8)))[:, None]
            f.por(tr, t, 2.2)
            t += rng.uniform(25, 45)
    for _ in range(int(seg / 14)):                       # pássaros / bichos ao longe
        q = rng.uniform(0, seg)
        base = rng.uniform(2200, 3800)
        for c in range(rng.integers(2, 6)):
            m = int(0.09 * SR)
            fr = base * (1 + 0.35 * np.sin(np.linspace(0, np.pi, m)))
            s = np.sin(2 * np.pi * np.cumsum(fr) / SR) * adsr(m, 0.01, 0.02, 0.7, 0.04)
            f.por(np.stack([s, s], 1), q + c * 0.13, 0.02 if v % 2 == 0 else 0.03, pan=rng.uniform(-0.8, 0.8))
    return f.fechar({"seg": 2.0, "molhado": 0.25, "brilho": 6000})


def c_cidade(seg, rng, v):
    f = Faixa(seg)
    transito = ambiente_loop(lambda n: passa_baixa(ruido(n, 60 + v), 260, 2) * lfo_lento(n, 61 + v, 0.12, 0.25)[:, None], seg)
    f.camada(transito * 1.3)
    chuva = ambiente_loop(lambda n: passa_alta(passa_baixa(ruido(n, 62), 7000), 900), seg)
    f.camada(chuva * (0.08 if v % 2 == 0 else 0.15))
    t = rng.uniform(5, 20)
    while t < seg - 12:                                   # sirene ao longe
        m = int(9 * SR)
        fr = 700 + 180 * np.sin(2 * np.pi * 0.45 * t_(m))
        s = passa_baixa(np.sin(2 * np.pi * np.cumsum(fr) / SR), 1500, 1) * adsr(m, 3, 0.5, 0.8, 4)
        f.por(np.stack([s, s], 1), t, 0.025, pan=rng.uniform(-0.7, 0.7))
        t += rng.uniform(40, 70)
    for _ in range(int(seg / 9)):                         # carro passando
        q = rng.uniform(0, seg)
        m = int(4 * SR)
        s = passa_baixa(ruido(m, int(q * 100)), 600, 2) * np.hanning(m)[:, None]
        pan = np.linspace(-0.8, 0.8, m) * rng.choice([-1, 1])
        s[:, 0] *= 1 - pan
        s[:, 1] *= 1 + pan
        f.por(s, q, 0.5)
    if v % 2 == 0:                                        # piano elétrico noir, lento
        ton = midi("C3")
        prog = [(0, "m9"), (-4, "M7"), (5, "m7"), (-5, "7")]
        comp = 4 * 60 / 54
        t, k = 0.0, 0
        while t < seg - 0.1:
            r, tp = prog[k % len(prog)]
            for i, nn in enumerate(acorde(ton + r, tp)):
                n = int(4 * SR)
                s = aditivo(hz(nn + 12), n, [(1, 1), (2, 0.25), (3, 0.08), (7, 0.02)]) * np.exp(-t_(n) * 0.9)
                s *= (1 + 0.25 * np.sin(2 * np.pi * 4.5 * t_(n)))
                f.por(np.stack([s, s], 1), t + i * 0.05, 0.05, pan=(i - 2) * 0.2)
            m = int(comp * SR)
            b = aditivo(hz(ton + r - 12), m, [(1, 1), (2, 0.3)]) * adsr(m, 0.02, 0.3, 0.6, 0.5)
            f.por(np.stack([b, b], 1), t, 0.12)
            t += comp
            k += 1
    return f.fechar({"seg": 1.8, "molhado": 0.25})


def c_sagrado(seg, rng, v):
    f = Faixa(seg)
    ton = midi("D3") if v % 2 == 0 else midi("G2")
    prog = [(0, "m"), (5, "M"), (3, "M"), (-2, "M"), (0, "m"), (-4, "M"), (-5, "M"), (0, "m")]
    dur = 6.0
    t, k = 0.0, 0
    while t < seg - 0.1:
        r, tp = prog[k % len(prog)]
        notas = acorde(ton + r, tp, inv=k % 2)
        for nn in notas:
            f.por(coro(hz(nn), dur, "a" if k % 3 else "o"), t, 0.16)
        f.por(coro(hz(notas[0] - 12), dur, "o", vozes=3), t, 0.12)
        if v % 2 == 0:
            for nn in notas:
                f.por(orgao(hz(nn - 12), dur, a=0.6, r=2), t, 0.05)
        t += dur
        k += 1
    t = 0.5
    while t < seg - 5:
        f.por(sino(hz(ton + 12 - 5)), t, 0.3, pan=-0.3)
        t += 24
    return f.fechar({"seg": 7.0, "molhado": 0.6, "brilho": 3500, "pre": 0.05})


def c_elisio(seg, rng, v):
    f = Faixa(seg)
    ton = midi("D3") if v % 2 == 0 else midi("G3")
    # minueto barroco (3/4): i iv V i VI ii° V i
    prog = [(0, "m"), (5, "m"), (7, "M"), (0, "m"), (-4, "M"), (2, "dim"), (7, "7"), (0, "m")]
    bpm = 104 if v % 2 == 0 else 84
    b = 60 / bpm
    comp = 3 * b
    esc = escala(ton + 12, "harmonica", 0, 19)
    t, k = 0.0, 0
    while t < seg - 0.1:
        r, tp = prog[k % len(prog)]
        notas = acorde(ton + r, tp)
        f.por(cravo(hz(notas[0] - 12), comp * 1.2), t, 0.55)
        for i in (1, 2):
            for j, nn in enumerate(notas[1:3]):
                f.por(cravo(hz(nn), 1.0), t + i * b + j * 0.012, 0.3)
        figura = melodia(rng, esc, 6, notas[0] + 12 + 12, salto=3, pausa=0.08)
        for i, m in enumerate(figura):
            if m:
                f.por(cravo(hz(m), 1.2, 0.55), t + i * b / 2, 0.42, pan=0.15)
        for nn in notas:
            f.por(pad(hz(nn), comp, brilho=0.35, a=0.8, r=1.2, vib=0.004), t, 0.035)
        t += comp
        k += 1
    return f.fechar({"seg": 2.2, "molhado": 0.3})


# ---- climas das outras mesas (Lobisomem: umbra, ritual; Cthulhu: horror, investigacao)

def c_umbra(seg, rng, v):
    """O mundo espiritual: acordes suspensos que flutuam (tons inteiros), brilho de sinos e um vento distante."""
    f = Faixa(seg)
    ton = midi("E3") if v % 2 == 0 else midi("C3")
    n = int((seg + 2) * SR)
    vento = passa_banda(ruido(n, 31), 700, 500) * lfo_lento(n, 32, 0.08, 0.15)[:, None]
    f.camada(vento * 0.5)
    prog = [(0, [0, 4, 8, 14]), (2, [0, 4, 10, 14]), (-2, [0, 6, 10, 16]), (4, [0, 4, 8, 12])]
    dur = 8.0
    esc = [ton + 12 + g for g in (0, 2, 4, 6, 8, 10, 12, 14, 16, 18)]
    t, k = 0.0, 0
    while t < seg - 0.1:
        r, iv = prog[k % len(prog)]
        for i in iv:
            f.por(pad(hz(ton + r + i), dur, brilho=0.5, a=3.5, r=4.5, vib=0.006), t, 0.07, pan=rng.uniform(-0.5, 0.5))
        for i, m in enumerate(melodia(rng, esc, 5, ton + 20, salto=3, pausa=0.5)):
            if m:
                f.por(sino(hz(m + 12), 6), t + i * dur / 5 + rng.uniform(0, 0.4), 0.09, pan=rng.uniform(-0.8, 0.8))
        t += dur
        k += 1
    return f.fechar({"seg": 8.0, "molhado": 0.7, "brilho": 5000, "pre": 0.06})


def c_ritual(seg, rng, v):
    """Ritual da seita: tambores graves em roda, um coro grave que entoa e um bordão que não para."""
    f = Faixa(seg)
    ton = midi("D2") if v % 2 == 0 else midi("A1")
    bpm = 84 if v % 2 == 0 else 72
    b = 60 / bpm
    n = int((seg + 2) * SR)
    bordao = aditivo(hz(ton), n, [(1, 1), (2, 0.5), (3, 0.35), (1.5, 0.25)]) * lfo_lento(n, 41, 0.1, 0.6)
    f.camada(np.stack([bordao, bordao * 0.97], 1) * 0.09)
    padrao = [1, 0, 0, 1, 0, 1, 0, 0] if v % 2 == 0 else [1, 0, 1, 0, 0, 1, 0, 1]
    esc = escala(ton + 12, "frigio" if v % 2 == 0 else "dorico", 0, 12)
    t, k = 0.0, 0
    comp = 4 * b
    while t < seg - 0.05:
        for i, on in enumerate(padrao):
            if on:
                f.por(tambor(70 if i == 0 else 95, 38, 1.4, 0.4, i + k * 8), t + i * b / 2 + rng.normal(0, 0.006),
                      0.8 if i == 0 else 0.5, pan=0.3 * (1 if i % 2 else -1))
        if k % 2 == 0:
            frase = melodia(rng, esc, 4, ton + 14, pausa=0.2)
            for i, m in enumerate(frase):
                if m:
                    f.por(coro(hz(m), comp / 2, "o" if i % 2 else "a", vozes=4, a=0.4, r=1.2), t + i * comp / 4, 0.09)
        t += comp
        k += 1
    return f.fechar({"seg": 4.5, "molhado": 0.45, "brilho": 2500})


def c_horror(seg, rng, v):
    """Horror cósmico: grave que treme sem tonalidade, aglomerados de notas que não se resolvem e ecos distantes."""
    f = Faixa(seg)
    n = int((seg + 2) * SR)
    ton = midi("B1") if v % 2 == 0 else midi("F1")
    for i, (mult, ganho) in enumerate([(1, 0.10), (1.06, 0.07), (1.5 * 1.03, 0.05)]):
        d = aditivo(hz(ton) * mult, n, [(1, 1), (2.01, 0.35), (3.03, 0.2)]) * lfo_lento(n, 50 + i, 0.05 + 0.03 * i, 0.3)
        f.camada(np.stack([d, np.roll(d, 900 * (i + 1))], 1) * ganho)
    sub = passa_baixa(ruido(n, 55), 60, 3) * lfo_lento(n, 56, 0.07, 0.2)[:, None]
    f.camada(sub * 1.4)
    t = 3.0
    while t < seg - 6:
        base = ton + 24 + int(rng.integers(0, 12))
        cluster = [base, base + 1, base + 6, base + 11] if rng.random() < 0.5 else [base, base + 1, base + 2]
        for nn in cluster:
            f.por(pad(hz(nn), rng.uniform(5, 8), brilho=0.9, a=2.5, r=3, vib=0.012), t, 0.045,
                  pan=rng.uniform(-0.7, 0.7))
        if rng.random() < 0.5:
            f.por(coro(hz(ton + 12 + int(rng.choice([0, 1, 6]))), 6, "o", vozes=5, a=2.5, r=3), t + 1.5, 0.06)
        if rng.random() < 0.4:
            f.por(sino(hz(ton + 48 + int(rng.choice([0, 1, 6, 11]))), 7), t + rng.uniform(0, 3), 0.08,
                  pan=rng.uniform(-0.9, 0.9))
        t += rng.uniform(7, 13)
    return f.fechar({"seg": 9.0, "molhado": 0.65, "brilho": 2200, "pre": 0.08})


def c_investigacao(seg, rng, v):
    """Investigação nos anos 1920: piano de clube em compasso lento, baixo que caminha e escovinha na caixa."""
    f = Faixa(seg)
    ton = midi("D3") if v % 2 == 0 else midi("G2")
    prog = [(0, "m7"), (5, "7"), (-2, "M7"), (-5, "7")] if v % 2 == 0 else [(0, "m7"), (-4, "M7"), (2, "dim"), (-5, "7")]
    bpm = 78 if v % 2 == 0 else 70
    b = 60 / bpm
    comp = 4 * b
    esc = escala(ton + 12, "dorico" if v % 2 == 0 else "harmonica", 0, 19)
    t, k = 0.0, 0
    while t < seg - 0.05:
        r, tp = prog[k % len(prog)]
        notas = acorde(ton + r, tp)
        for i in range(4):                                     # baixo que caminha
            nota = [notas[0], notas[0] + 7, notas[1] + 12 if len(notas) > 1 else notas[0] + 12, notas[0] + 5][i]
            f.por(piano(hz(nota - 12), b * 1.1, 0.55), t + i * b, 0.35)
            m = int(0.09 * SR)                                 # escovinha
            s = passa_alta(ruido(m, i + k * 4), 3000) * adsr(m, 0.005, 0.03, 0.4, 0.05)[:, None]
            f.por(s, t + i * b + (b / 2 if i % 2 else 0), 0.12)
        for nn in notas:                                       # acorde no contratempo
            f.por(piano(hz(nn), b * 1.5, 0.35), t + b * 1.5 + rng.normal(0, 0.01), 0.16)
        for i, m in enumerate(melodia(rng, esc, 6, ton + 19, pausa=0.4)):
            if m:
                f.por(piano(hz(m + 12), 2.2, 0.5), t + i * comp / 6 + rng.normal(0, 0.012), 0.22, pan=0.2)
        t += comp
        k += 1
    return f.fechar({"seg": 2.6, "molhado": 0.3, "brilho": 3500})


# ---- momentos próprios de cada jogo (veja ESTILOS, mais abaixo, para a cara de cada um)

def c_taverna(seg, rng, v):
    """Taverna: giga em 6/8 com alaúde, flauta e pandeiro; burburinho e canecas batendo."""
    f = Faixa(seg)
    f.camada(ambiente_loop(lambda n: murmurio(n, 70 + v), seg) * 0.35)
    ton = midi("D3") if v % 2 == 0 else midi("G3")
    prog = [(0, "M"), (5, "M"), (7, "M"), (0, "M"), (-3, "m"), (5, "M"), (7, "7"), (0, "M")]
    b = 60 / (118 if v % 2 == 0 else 104)             # tempo = semínima pontuada; 6 colcheias por compasso
    col = b / 3
    comp = 6 * col
    esc = escala(ton + 12, "maior" if v % 2 == 0 else "dorico", 0, 19)
    t, k = 0.0, 0
    while t < seg - 0.05:
        r, tp = prog[k % len(prog)]
        notas = acorde(ton + r, tp)
        f.por(harpa(hz(notas[0] - 12), comp * 1.3, 0.7), t, 0.45)
        for i in (1, 2, 4, 5):
            f.por(cravo(hz(notas[1 + i % 2]), 0.9, 0.45), t + i * col, 0.3, pan=0.25)
        for i in range(6):
            f.por(chimbal(i + k, aberto=i == 3), t + i * col, 0.5 if i in (0, 3) else 0.25, pan=-0.3)
        for i, m in enumerate(melodia(rng, esc, 6, ton + 19, pausa=0.15)):
            if m:
                f.por(flauta(hz(m + 12), col * 1.4, 0.7), t + i * col, 0.28, pan=-0.15)
        t += comp
        k += 1
    for _ in range(int(seg / 6)):                     # canecas
        m = int(0.08 * SR)
        s = sum(np.sin(2 * np.pi * fr * t_(m)) for fr in rng.uniform(2200, 4200, 3)) * np.exp(-t_(m) * 45)
        f.por(np.stack([s, s], 1), rng.uniform(0, seg), 0.04, pan=rng.uniform(-0.8, 0.8))
    return f.fechar({"seg": 1.6, "molhado": 0.25})


def c_viagem(seg, rng, v):
    """Estrada: marcha folclórica, tambor que anda junto e uma melodia de quem vai longe."""
    f = Faixa(seg)
    f.camada(ambiente_loop(lambda n: passa_banda(ruido(n, 80 + v), 500, 380) * lfo_lento(n, 81 + v, 0.15, 0.2)[:, None], seg) * 0.35)
    ton = midi("E3") if v % 2 == 0 else midi("A2")
    prog = [(0, "m"), (-2, "M"), (-4, "M"), (-2, "M")] if v % 2 == 0 else [(0, "m"), (3, "M"), (5, "m"), (-2, "M")]
    b = 60 / 96
    comp = 4 * b
    esc = escala(ton + 12, "dorico", 0, 19)
    t, k = 0.0, 0
    while t < seg - 0.05:
        r, tp = prog[k % len(prog)]
        notas = acorde(ton + r, tp)
        for i in range(4):
            f.por(tambor(85, 45, 0.6, 0.3, i + k), t + i * b, 0.4 if i % 2 == 0 else 0.25)
            f.por(piano(hz(notas[i % 3]), b * 1.6, 0.55), t + i * b + b / 2, 0.18, pan=0.2)
        for nn in notas:
            f.por(pad(hz(nn), comp, brilho=0.4, a=0.8, r=1.2), t, 0.05)
        if k % 2 == 1:
            for i, m in enumerate(melodia(rng, esc, 8, ton + 19, pausa=0.25)):
                if m:
                    f.por(flauta(hz(m + 12), b * 0.9, 0.7), t + i * b / 2, 0.22, pan=-0.2)
        t += comp
        k += 1
    return f.fechar({"seg": 2.4, "molhado": 0.3})


def c_vitoria(seg, rng, v):
    """Vitória: fanfarra em maior, metais, tímpanos e um coro que se abre."""
    f = Faixa(seg)
    ton = midi("C3") if v % 2 == 0 else midi("F3")
    prog = [(0, "M"), (5, "M"), (7, "M"), (0, "M"), (-3, "m"), (5, "M"), (2, "m"), (7, "sus4")]
    b = 60 / 92
    comp = 4 * b
    esc = escala(ton + 12, "maior", 0, 19)
    t, k = 0.0, 0
    while t < seg - 0.05:
        r, tp = prog[k % len(prog)]
        notas = acorde(ton + r, tp)
        for nn in notas:
            f.por(metais(hz(nn), comp * 0.9, 0.9, a=0.12), t, 0.22)
        f.por(tambor(90, 50, 1.6, 0.2, k), t, 0.6)
        if k % 2:
            for i in range(4):
                f.por(tambor(100, 55, 0.6, 0.15, i), t + comp - b + i * b / 4, 0.25)
        for i, m in enumerate(melodia(rng, esc, 4, ton + 19, pausa=0.1)):
            if m:
                f.por(metais(hz(m + 12), b * 0.9, 1.0, a=0.04, r=0.3), t + i * b, 0.2, pan=0.15)
        for nn in notas[:2]:
            f.por(coro(hz(nn + 12), comp, "a", a=0.8, r=1.2), t, 0.05)
        t += comp
        k += 1
    return f.fechar({"seg": 3.0, "molhado": 0.35})


def c_chefe(seg, rng, v):
    """Chefe: andamento pesado, coro grave, metais e tambores enormes."""
    f = Faixa(seg)
    ton = midi("C2") if v % 2 == 0 else midi("D2")
    b = 60 / 104
    prog = [(0, "m"), (1, "M"), (0, "m"), (-4, "M"), (0, "m"), (1, "M"), (3, "M"), (-1, "dim")]
    comp = 4 * b
    padrao = [1, 0, 0, 1, 0, 0, 1, 0, 1, 0, 1, 0, 1, 1, 1, 1]
    t, k = 0.0, 0
    while t < seg - 0.05:
        r, tp = prog[k % len(prog)]
        notas = acorde(ton + r, tp)
        for i, on in enumerate(padrao):
            if on:
                f.por(tambor(75 if i % 4 == 0 else 105, 38, 1.2, 0.5, i + k), t + i * b / 4, 0.8 if i % 4 == 0 else 0.45)
            m = int(b / 4 * 0.85 * SR)
            s = aditivo(hz(notas[0] + 12), m, serra(14, 0.9)) * adsr(m, 0.004, 0.05, 0.5, 0.03)
            f.por(np.stack([s, s], 1), t + i * b / 4, 0.06)
        for nn in notas:
            f.por(metais(hz(nn), comp, 0.7, a=0.1), t, 0.16)
            f.por(coro(hz(nn + 12), comp, "o" if k % 2 else "a", vozes=5, a=0.3, r=0.8), t, 0.07)
        t += comp
        k += 1
    return f.fechar({"seg": 3.5, "molhado": 0.35, "brilho": 3000})


def c_masmorra(seg, rng, v):
    """Masmorra: pedra fria, gotas, correntes ao longe, um grave que não para e notas soltas no escuro."""
    f = Faixa(seg)
    n = int((seg + 2) * SR)
    ton = midi("A1") if v % 2 == 0 else midi("C2")
    d = aditivo(hz(ton), n, [(1, 1), (2, 0.4), (3, 0.2)]) * lfo_lento(n, 90 + v, 0.08, 0.4)
    f.camada(np.stack([d, d * 0.97], 1) * 0.1)
    f.camada(ambiente_loop(lambda m: passa_banda(ruido(m, 91 + v), 300, 200) * lfo_lento(m, 92, 0.1, 0.3)[:, None], seg) * 0.5)
    for _ in range(int(seg / 2.5)):
        f.por(gota(int(rng.integers(0, 10 ** 6))), rng.uniform(0, seg), rng.uniform(0.05, 0.15), pan=rng.uniform(-0.9, 0.9))
    t = 5.0
    while t < seg - 4:                                    # correntes
        for c in range(int(rng.integers(3, 7))):
            m = int(0.12 * SR)
            s = passa_banda(ruido(m, int(t * 10) + c, False), 3500, 2000) * np.exp(-t_(m) * 30)
            f.por(np.stack([s, s], 1), t + c * rng.uniform(0.08, 0.2), 0.12, pan=rng.uniform(-0.6, 0.6))
        t += rng.uniform(14, 26)
    esc = escala(ton + 24, "frigio", 0, 12)
    t = 2.0
    while t < seg - 4:
        f.por(piano(hz(int(rng.choice(esc))), 4.0, 0.5), t, 0.2, pan=rng.uniform(-0.5, 0.5))
        t += rng.uniform(4, 9)
    return f.fechar({"seg": 5.0, "molhado": 0.55, "brilho": 2500})


def c_estudo(seg, rng, v):
    """Estudo: arpejos calmos e claros, chuva fina na janela e o relógio da biblioteca, para concentrar."""
    f = Faixa(seg)
    f.camada(ambiente_loop(lambda n: passa_alta(passa_baixa(ruido(n, 100 + v), 6000), 1200), seg) * 0.05)
    ton = midi("F3") if v % 2 == 0 else midi("C3")
    prog = [(0, "M7"), (-3, "m7"), (5, "M7"), (7, "add9")] if v % 2 == 0 else [(0, "add9"), (4, "m7"), (5, "M7"), (-5, "M7")]
    b = 60 / 72
    comp = 8 * b
    esc = escala(ton + 12, "maior", 0, 19)
    t, k = 0.0, 0
    while t < seg - 0.1:
        r, tp = prog[k % len(prog)]
        notas = acorde(ton + r, tp)
        for nn in notas:
            f.por(pad(hz(nn), comp, brilho=0.35, a=2, r=2.5), t, 0.06)
        arp = notas + [notas[1] + 12, notas[2] + 12]
        for i in range(16):
            if rng.random() < 0.75:
                f.por(piano(hz(arp[(i * 2) % len(arp)] + 12), 2.2, 0.45), t + i * b / 2, 0.18, pan=rng.uniform(-0.3, 0.3))
        for i, m in enumerate(melodia(rng, esc, 4, ton + 19, pausa=0.5)):
            if m:
                f.por(caixinha(hz(m + 12)), t + i * comp / 4, 0.14, pan=0.25)
        t += comp
        k += 1
    for i in range(int(seg)):                             # relógio de parede, baixinho
        f.por(tique(i % 2), i, 0.12 if i % 2 else 0.16, pan=0.5)
    return f.fechar({"seg": 2.4, "molhado": 0.35})


def c_prova(seg, rng, v):
    """Prova: o relógio alto, um ostinato que acelera a respiração e acordes que sobem sem resolver."""
    f = Faixa(seg)
    ton = midi("D3") if v % 2 == 0 else midi("B2")
    b = 60 / 120
    for i in range(int(seg / b)):
        f.por(tique(i % 2), i * b, 0.35 if i % 2 == 0 else 0.25, pan=0.3)
    prog = [(0, "m"), (0, "sus4"), (-2, "M"), (-4, "M"), (0, "m"), (1, "M"), (3, "M"), (-1, "dim")]
    comp = 8 * b
    t, k = 0.0, 0
    while t < seg - 0.05:
        r, tp = prog[k % len(prog)]
        notas = acorde(ton + r, tp)
        for i in range(16):
            m = int(b / 2 * 0.8 * SR)
            s = aditivo(hz(notas[i % 3] + 12 * (i % 2) + 12), m, serra(10, 0.7)) * adsr(m, 0.004, 0.05, 0.5, 0.04)
            f.por(np.stack([s, s * 0.9], 1), t + i * b / 2, 0.05, pan=0.2 * ((i % 2) - 0.5))
        for nn in notas:
            f.por(pad(hz(nn), comp, brilho=0.8, a=comp * 0.6, r=1.5, vib=0.004), t, 0.06)
        if k % 2:
            f.por(coracao(), t + comp - 1.0, 0.4)
        t += comp
        k += 1
    return f.fechar({"seg": 2.0, "molhado": 0.3})


def c_cacada(seg, rng, v):
    """Caçada (Vampiro): a cidade grave ao fundo, o coração da presa e cordas beliscadas que espreitam."""
    f = Faixa(seg)
    f.camada(ambiente_loop(lambda n: passa_baixa(ruido(n, 110 + v), 260, 2) * lfo_lento(n, 111, 0.1, 0.3)[:, None], seg) * 0.8)
    ton = midi("E2") if v % 2 == 0 else midi("G2")
    b = 60 / 88
    for i in range(int(seg / b)):
        f.por(coracao(0.7), i * b, 0.35 + 0.15 * ((i // 8) % 2))
    prog = [(0, "m"), (1, "M"), (0, "m"), (-2, "M")]
    comp = 8 * b
    t, k = 0.0, 0
    while t < seg - 0.05:
        r, tp = prog[k % len(prog)]
        for i in range(8):
            if (i + k) % 3:
                f.por(cravo(hz(ton + r + (0, 7, 12, 7)[i % 4]), 0.7, 0.4), t + i * comp / 8, 0.3, pan=-0.3)
        for nn in acorde(ton + r + 12, tp):
            f.por(pad(hz(nn), comp, brilho=0.5, a=3, r=2, vib=0.006), t, 0.06)
        t += comp
        k += 1
    return f.fechar({"seg": 2.8, "molhado": 0.35})


def c_frenesi(seg, rng, v):
    """Frenesi (Vampiro): a Besta solta. Tambores rápidos, serra rasgada, coração disparado e um grito de metal."""
    f = Faixa(seg)
    ton = midi("C2") if v % 2 == 0 else midi("F#1")
    b = 60 / 168
    prog = [(0, "m"), (1, "M"), (0, "m"), (6, "dim")]
    comp = 4 * b
    t, k = 0.0, 0
    while t < seg - 0.05:
        r, _ = prog[k % len(prog)]
        for i in range(16):
            if i % 4 == 0 or rng.random() < 0.35:
                f.por(tambor(110, 40, 0.5, 0.6, i + k), t + i * b / 4, 0.55)
            m = int(b / 4 * 0.9 * SR)
            s = np.tanh(3 * aditivo(hz(ton + r + 12), m, serra(18, 1.4))) * adsr(m, 0.002, 0.03, 0.7, 0.02)
            f.por(np.stack([s, s], 1), t + i * b / 4, 0.05)
        f.por(coracao(0.45), t, 0.5)
        f.por(coracao(0.45), t + comp / 2, 0.5)
        if k % 4 == 3:
            m = int(1.2 * SR)
            s = np.tanh(2 * np.sin(2 * np.pi * np.cumsum(np.linspace(2600, 900, m)) / SR)) * adsr(m, 0.05, 0.1, 0.7, 0.4)
            f.por(np.stack([s, s], 1), t + comp / 2, 0.05, pan=rng.uniform(-0.7, 0.7))
        t += comp
        k += 1
    return f.fechar({"seg": 1.6, "molhado": 0.22})


def c_boate(seg, rng, v):
    """Boate (Vampiro): batida eletrônica escura, baixo pulsante e acordes de sintetizador. Na faixa par, ouvida
    do lado de fora (abafada pela parede)."""
    f = Faixa(seg)
    ton = midi("A1") if v % 2 == 0 else midi("D2")
    b = 60 / 122
    prog = [(0, "m7"), (-4, "M7"), (-2, "M"), (-5, "m")]
    comp = 8 * b
    t, k = 0.0, 0
    while t < seg - 0.05:
        r, tp = prog[k % len(prog)]
        for i in range(8):
            f.por(bumbo(), t + i * b, 0.7)
            f.por(chimbal(i + k, aberto=True), t + i * b + b / 2, 0.45)
        for i in range(16):
            m = int(b / 2 * 0.8 * SR)
            s = passa_baixa(aditivo(hz(ton + r + 12 * (i % 2)), m, serra(12, 1.0)), 500, 2) * adsr(m, 0.003, 0.08, 0.4, 0.05)
            f.por(np.stack([s, s], 1), t + i * b / 2, 0.16)
        for nn in acorde(ton + r + 24, tp):
            f.por(pad(hz(nn), comp, brilho=0.9, a=0.6, r=1.5, vib=0.004), t, 0.05)
        t += comp
        k += 1
    x = f.fechar({"seg": 1.4, "molhado": 0.2})
    return passa_baixa(x, 700, 2) if v % 2 else x


def c_refugio(seg, rng, v):
    """Refúgio (Vampiro): o abrigo antes do sol. Chuva na janela, órgão baixinho e um piano cansado."""
    f = Faixa(seg)
    f.camada(ambiente_loop(lambda n: passa_alta(passa_baixa(ruido(n, 120 + v), 5000), 800), seg) * 0.09)
    ton = midi("D3") if v % 2 == 0 else midi("F3")
    prog = [(0, "m"), (-4, "M"), (-2, "M"), (-7, "m")]
    comp = 4 * 60 / 52
    esc = escala(ton + 12, "menor", 0, 19)
    t, k = 0.0, 0
    while t < seg - 0.1:
        r, tp = prog[k % len(prog)]
        for nn in acorde(ton + r, tp):
            f.por(orgao(hz(nn - 12), comp, a=1.5, r=2.5), t, 0.05)
        for i, m in enumerate(melodia(rng, esc, 4, ton + 17, pausa=0.45)):
            if m:
                f.por(piano(hz(m), 3.5, 0.45), t + i * comp / 4, 0.25)
        t += comp
        k += 1
    return f.fechar({"seg": 4.0, "molhado": 0.45})


def c_caern(seg, rng, v):
    """Caern (Lobisomem): o lugar sagrado. Vento no alto, tambor lento de pele, coro grave e flauta."""
    f = Faixa(seg)
    f.camada(ambiente_loop(lambda n: passa_banda(ruido(n, 130 + v), 600, 420) * lfo_lento(n, 131, 0.12, 0.2)[:, None], seg) * 0.6)
    ton = midi("D2") if v % 2 == 0 else midi("E2")
    b = 1.0
    comp = 8 * b
    esc = escala(ton + 24, "pentamenor", 0, 12)
    prog = [(0, "sus4"), (-2, "M"), (0, "m"), (5, "sus4")]
    t, k = 0.0, 0
    while t < seg - 0.05:
        r, tp = prog[k % len(prog)]
        for i in range(0, 8, 2):
            f.por(tambor(70, 38, 1.6, 0.25, i + k), t + i * b, 0.6 if i % 4 == 0 else 0.35)
        for nn in acorde(ton + r + 12, tp):
            f.por(coro(hz(nn), comp, "o", vozes=4, a=2, r=2), t, 0.08)
        for i, m in enumerate(melodia(rng, esc, 4, ton + 31, pausa=0.4)):
            if m:
                f.por(flauta(hz(m + 12), 1.8, 0.6), t + i * comp / 4, 0.25, pan=-0.2)
        t += comp
        k += 1
    return f.fechar({"seg": 4.5, "molhado": 0.45, "brilho": 4000})


def c_furia(seg, rng, v):
    """Fúria (Lobisomem): tambores de guerra muito rápidos, um rosnado grave e uma serra que rasga."""
    f = Faixa(seg)
    n = int((seg + 2) * SR)
    rosnado = passa_baixa(ruido(n, 140 + v), 180, 2) * (0.4 + 0.6 * np.abs(np.sin(2 * np.pi * 9 * t_(n))))[:, None]
    f.camada(rosnado * 0.8)
    ton = midi("E1") if v % 2 == 0 else midi("G1")
    b = 60 / 156
    comp = 4 * b
    padrao = [1, 0, 1, 1, 0, 1, 1, 0, 1, 0, 1, 1, 0, 1, 1, 1]
    t, k = 0.0, 0
    while t < seg - 0.05:
        for i, on in enumerate(padrao):
            if on:
                f.por(tambor(90 if i % 4 == 0 else 130, 40, 0.6, 0.7, i + k), t + i * b / 4, 0.65 if i % 4 == 0 else 0.4,
                      pan=0.4 * (1 if i % 2 else -1))
        m = int(comp * SR)
        s = np.tanh(4 * aditivo(hz(ton + (0, 0, 3, 1)[k % 4] + 12), m, serra(16, 1.2))) * adsr(m, 0.01, 0.2, 0.6, 0.1)
        f.por(np.stack([s, s], 1), t, 0.06)
        t += comp
        k += 1
    return f.fechar({"seg": 1.5, "molhado": 0.2})


def c_perseguicao(seg, rng, v):
    """Perseguição (Lobisomem): correndo pela mata. Galope, respiração, galhos quebrando e um ostinato apressado."""
    f = Faixa(seg)
    ton = midi("A1") if v % 2 == 0 else midi("C2")
    b = 60 / 148
    for i in range(int(seg / (b / 2))):
        if i % 4 in (0, 1):
            f.por(tambor(95, 45, 0.4, 0.5, i), i * b / 2, 0.45 if i % 4 == 0 else 0.3)
    for i in range(int(seg / (b * 2))):
        m = int(b * 0.9 * SR)
        s = passa_banda(ruido(m, i, False), 1400, 900) * np.hanning(m)
        f.por(np.stack([s, s], 1), i * b * 2, 0.2)
    prog = [0, -2, -4, -5]
    comp = 4 * b
    t, k = 0.0, 0
    while t < seg - 0.05:
        r = prog[k % len(prog)]
        for i in range(8):
            m = int(b / 2 * 0.8 * SR)
            s = aditivo(hz(ton + r + 12 + (0, 12, 7, 12)[i % 4]), m, serra(10, 0.7)) * adsr(m, 0.003, 0.05, 0.5, 0.04)
            f.por(np.stack([s, s], 1), t + i * b / 2, 0.05)
        t += comp
        k += 1
    for _ in range(int(seg / 3)):
        m = int(0.05 * SR)
        s = passa_alta(ruido(m, int(rng.integers(0, 10 ** 6)), False), 1500) * np.exp(-t_(m) * 90)
        f.por(np.stack([s, s], 1), rng.uniform(0, seg), 0.25, pan=rng.uniform(-1, 1))
    return f.fechar({"seg": 1.4, "molhado": 0.2})


def c_wyrm(seg, rng, v):
    """Wyrm (Lobisomem): a corrupção industrial. Máquinas, metal batendo, zumbido tóxico e acordes doentes."""
    f = Faixa(seg)
    n = int((seg + 2) * SR)
    z = aditivo(hz(midi("A1")), n, [(1, 1), (2, 0.6), (3, 0.5), (5, 0.3), (7, 0.2)]) * (0.7 + 0.3 * np.sin(2 * np.pi * 0.37 * t_(n)))
    f.camada(np.stack([z, np.roll(z, 700)], 1) * 0.05)
    b = 60 / 96
    for i in range(int(seg / b)):
        f.por(tambor(160, 60, 0.3, 0.9, i), i * b, 0.3 if i % 2 == 0 else 0.15)
        if i % 4 == 3:
            m = int(0.4 * SR)
            s = sum(np.sin(2 * np.pi * fr * t_(m)) for fr in (523, 1187, 2311)) * np.exp(-t_(m) * 10)
            f.por(np.stack([s, s], 1), i * b + b / 2, 0.05, pan=rng.uniform(-0.6, 0.6))
    ton = midi("A2") if v % 2 == 0 else midi("C3")
    t = 3.0
    while t < seg - 6:
        for nn in (ton, ton + 1, ton + 6):
            f.por(pad(hz(nn), 6, brilho=1.1, a=2, r=2.5, vib=0.015), t, 0.05)
        t += rng.uniform(8, 12)
    return f.fechar({"seg": 3.0, "molhado": 0.4, "brilho": 2500})


def c_biblioteca(seg, rng, v):
    """Biblioteca (Cthulhu): relógio de pêndulo, lareira, páginas virando e um piano de época bem baixo."""
    f = Faixa(seg)
    f.camada(ambiente_loop(lambda n: chiado_vinil(n, 150 + v) * 0.6 + passa_baixa(ruido(n, 151 + v), 500, 1) * 0.15, seg))
    for i in range(int(seg)):
        f.por(tique(i % 2), i, 0.28 if i % 2 == 0 else 0.2, pan=-0.4)
    for _ in range(int(seg / 11)):
        m = int(0.5 * SR)
        s = passa_banda(ruido(m, int(rng.integers(0, 10 ** 6)), False), 3000, 2000) * np.hanning(m)
        f.por(np.stack([s, s], 1), rng.uniform(0, seg), 0.15, pan=rng.uniform(-0.5, 0.5))
    ton = midi("D3") if v % 2 == 0 else midi("A2")
    prog = [(0, "m7"), (5, "m7"), (-2, "M7"), (-5, "7")]
    comp = 4 * 60 / 56
    esc = escala(ton + 12, "dorico", 0, 19)
    t, k = 0.0, 0
    while t < seg - 0.1:
        r, tp = prog[k % len(prog)]
        for nn in acorde(ton + r, tp):
            f.por(piano(hz(nn), comp, 0.3), t + rng.normal(0, 0.01), 0.12)
        for i, m in enumerate(melodia(rng, esc, 4, ton + 19, pausa=0.55)):
            if m:
                f.por(piano(hz(m + 12), 2.5, 0.4), t + i * comp / 4, 0.16, pan=0.2)
        t += comp
        k += 1
    return f.fechar({"seg": 2.2, "molhado": 0.3})


def c_loucura(seg, rng, v):
    """Loucura (Cthulhu): a Sanidade indo embora. Uma valsa de caixinha que desafina, sussurros e teremim."""
    f = Faixa(seg)
    n = int((seg + 2) * SR)
    f.camada(passa_banda(ruido(n, 160 + v), 2500, 1200) * (lfo_lento(n, 161, 1.5, 0.0) ** 3)[:, None] * 0.25)
    ton = midi("C3") if v % 2 == 0 else midi("F3")
    b = 60 / 84
    comp = 3 * b
    prog = [(0, "M"), (6, "M"), (1, "m"), (-1, "dim")]
    t, k = 0.0, 0
    while t < seg - 0.05:
        r, tp = prog[k % len(prog)]
        notas = acorde(ton + r, tp)
        desafina = 1 + 0.03 * np.sin(k * 1.7)
        f.por(_caixinha(hz(notas[0]) * desafina, 2.0), t, 0.35)
        for i in (1, 2):
            for nn in notas[1:]:
                f.por(_caixinha(hz(nn + 12) * desafina * (1 + rng.normal(0, 0.01)), 1.2), t + i * b, 0.18)
        if rng.random() < 0.3:
            f.por(teremim(hz(ton + 24 + int(rng.integers(0, 12))), 3, 0.6), t, 0.2, pan=rng.uniform(-0.8, 0.8))
        t += comp
        k += 1
    x = f.fechar({"seg": 5.0, "molhado": 0.55})
    m = len(x)                                            # tudo oscila (como fita derretendo)
    idx = np.arange(m) + (0.004 * SR) * np.sin(2 * np.pi * 0.25 * np.arange(m) / SR)
    return np.stack([np.interp(idx, np.arange(m), x[:, c], period=m) for c in range(2)], 1)


def c_mar(seg, rng, v):
    """Mar (Cthulhu): ondas, o casco que range, a sirene de nevoeiro e algo grande cantando no fundo."""
    f = Faixa(seg)
    f.camada(ambiente_loop(lambda n: ondas(n, 170 + v, periodo=8 + v), seg) * 0.55)
    t = 6.0
    while t < seg - 8:
        m = int(4 * SR)
        s = aditivo(hz(midi("A1")), m, [(1, 1), (2, 0.5), (3, 0.3)]) * adsr(m, 0.6, 0.3, 0.8, 1.5)
        f.por(np.stack([s, s], 1), t, 0.1, pan=rng.uniform(-0.5, 0.5))
        t += rng.uniform(25, 40)
    for _ in range(int(seg / 7)):
        m = int(1.2 * SR)
        fr = rng.uniform(180, 320) * (1 + 0.2 * np.sin(np.linspace(0, 3, m)))
        s = passa_banda(np.sign(np.sin(2 * np.pi * np.cumsum(fr) / SR)) * 0.3, 900, 500) * np.hanning(m)
        f.por(np.stack([s, s], 1), rng.uniform(0, seg), 0.1, pan=rng.uniform(-0.7, 0.7))
    t = 10.0
    while t < seg - 10:
        f.por(coro(hz(midi("D2") + int(rng.choice([0, 1, 6]))), 7, "u", vozes=3, a=3, r=3), t, 0.06)
        t += rng.uniform(20, 30)
    return f.fechar({"seg": 4.0, "molhado": 0.4, "brilho": 3000})


def c_revelacao(seg, rng, v):
    """Revelação (Cthulhu): o mistério se mostra. Ondas de coro e metais que crescem e caem, com tambor."""
    f = Faixa(seg)
    ton = midi("C2") if v % 2 == 0 else midi("E2")
    ciclo = 24.0
    t = 0.0
    while t < seg - 0.1:
        for nn in (ton + 12, ton + 13, ton + 19, ton + 24):
            f.por(coro(hz(nn), ciclo * 0.8, "a", vozes=5, a=ciclo * 0.6, r=ciclo * 0.2), t, 0.06)
        f.por(metais(hz(ton), ciclo * 0.8, 0.8, a=ciclo * 0.6, r=2), t, 0.15)
        for i in range(8):
            f.por(tambor(70, 35, 1.5, 0.3, i), t + ciclo * 0.6 + i * 0.4, 0.15 + 0.08 * i)
        f.por(sino(hz(ton + 36)), t + ciclo * 0.8, 0.3)
        t += ciclo
    return f.fechar({"seg": 7.0, "molhado": 0.55, "brilho": 2800})


CLIMAS = {"calmo": c_calmo, "misterio": c_misterio, "tensao": c_tensao, "medo": c_medo, "combate": c_combate,
          "triste": c_triste, "natureza": c_natureza, "cidade": c_cidade, "sagrado": c_sagrado, "elisio": c_elisio,
          "umbra": c_umbra, "ritual": c_ritual, "horror": c_horror, "investigacao": c_investigacao,
          "taverna": c_taverna, "viagem": c_viagem, "vitoria": c_vitoria, "chefe": c_chefe, "masmorra": c_masmorra,
          "estudo": c_estudo, "prova": c_prova, "cacada": c_cacada, "frenesi": c_frenesi, "boate": c_boate,
          "refugio": c_refugio, "caern": c_caern, "furia": c_furia, "perseguicao": c_perseguicao, "wyrm": c_wyrm,
          "biblioteca": c_biblioteca, "loucura": c_loucura, "mar": c_mar, "revelacao": c_revelacao}

# ================================================================ a cara de cada jogo

_piano, _pad, _caixinha = piano, pad, caixinha
AMBIENTES = ("natureza", "cidade", "mar", "masmorra", "biblioteca")


def _somar(a, b, ga=1.0, gb=1.0):
    out = np.zeros((max(len(a), len(b)), 2))
    out[:len(a)] += a * ga
    out[:len(b)] += b * gb
    return out


def _bloco(pedacos, seg):
    """Camada extra do estilo, montada numa Faixa (dá a volta sem emenda)."""
    f = Faixa(seg)
    for som, quando, vol, pan in pedacos:
        f.por(som, quando, vol, pan)
    return f.fechar()


def extra_pulso(seg, rng, clima):          # Vampiro: o pulso eletrônico da noite urbana
    if clima not in ("cidade", "combate", "cacada", "tensao"):
        return None
    b = 60 / (128 if clima == "combate" else 100)
    ped = []
    for i in range(int(seg / b)):
        ped.append((bumbo(), i * b, 0.2 if clima == "tensao" else 0.35, 0))
        if clima != "tensao":
            ped.append((chimbal(i, aberto=i % 2 == 1), i * b + b / 2, 0.25, 0.3))
    return _bloco(ped, seg)


def extra_tribal(seg, rng, clima):         # Lobisomem: tambores de pele e uivos ao longe
    ped = []
    if clima in ("combate", "tensao", "ritual", "perseguicao", "natureza"):
        b = 60 / (92 if clima in ("tensao", "natureza") else 120)
        for i in range(int(seg / (b / 2))):
            if i % 8 in (0, 3, 6) and (clima != "natureza" or (i // 32) % 2):
                ped.append((tambor(80 if i % 8 == 0 else 110, 42, 0.7, 0.45, i), i * b / 2,
                            0.3 if i % 8 == 0 else 0.18, 0.3 * (1 if i % 2 else -1)))
    if clima in ("natureza", "umbra", "medo", "caern", "calmo", "triste"):
        t = rng.uniform(10, 30)
        while t < seg - 5:
            ped.append((uivo(rng.uniform(3, 5), int(t)), t, 0.25, rng.uniform(-0.8, 0.8)))
            t += rng.uniform(35, 70)
    return _bloco(ped, seg) if ped else None


def extra_vinil(seg, rng, clima):          # Cthulhu: tudo soa como um disco de 1920
    if clima in ("natureza", "mar", "biblioteca"):
        return None
    return ambiente_loop(lambda n: chiado_vinil(n, 200 + int(rng.integers(0, 1000))), seg)


def extra_marcha(seg, rng, clima):         # Mighty Blade: caixa de marcha nas lutas e na estrada
    if clima not in ("combate", "chefe", "viagem", "tensao", "vitoria"):
        return None
    b = 60 / (96 if clima in ("viagem", "tensao") else 120)
    ped = []
    for i in range(int(seg / (b / 2))):
        if clima == "tensao" and (i // 16) % 2 == 0:
            continue
        if i % 2 == 0 or i % 8 == 7:
            ped.append((caixa(i, 0.8 if i % 4 == 0 else 0.5), i * b / 2, 0.3, 0.15))
    return _bloco(ped, seg)


def extra_burburinho(seg, rng, clima):     # D&D: gente conversando nas cidades
    if clima != "cidade":
        return None
    return ambiente_loop(lambda n: murmurio(n, 300 + int(rng.integers(0, 1000))), seg)


def extra_relogio(seg, rng, clima):        # Edital: o relógio da prova
    if clima not in ("tensao", "misterio", "combate"):
        return None
    return _bloco([(tique(i % 2), i, 0.2, 0.4) for i in range(int(seg))], seg)


def _pad_orgao(f, dur, brilho=0.7, vozes=3, a=1.8, r=2.2, vib=0.002):
    return _somar(_pad(f, dur, brilho * 0.8, vozes, a, r, vib), orgao(f, dur, min(a, 1.0), r), 0.6, 0.5)


def _pad_lobo(f, dur, brilho=0.7, vozes=3, a=1.8, r=2.2, vib=0.002):
    return _pad(f, dur, brilho * 0.55, vozes, a, r, vib * 2)


def _pad_desafinado(f, dur, brilho=0.7, vozes=3, a=1.8, r=2.2, vib=0.002):
    return _somar(_pad(f, dur, brilho, vozes, a, r, vib), _pad(f * 1.029, dur, brilho * 0.7, 2, a, r, vib * 3), 1.0, 0.3)


def _pad_metais(f, dur, brilho=0.7, vozes=3, a=1.8, r=2.2, vib=0.002):
    return _somar(_pad(f, dur, brilho * 1.2, 2, a, r, vib), metais(f, dur, min(1.0, brilho * 1.3), max(0.2, a * 0.5), r), 0.6, 0.6)


def _pad_cordas(f, dur, brilho=0.7, vozes=3, a=1.8, r=2.2, vib=0.002):
    return _pad(f, dur, brilho * 1.15, 4, a, r, max(vib, 0.004))


def _pad_claro(f, dur, brilho=0.7, vozes=3, a=1.8, r=2.2, vib=0.002):
    return _pad(f, dur, brilho * 1.25, vozes, a, r, vib)


ESTILOS = {
    "vampiro": {"transpor": -2, "rev": (1.3, 1.15), "extra": extra_pulso, "pad": _pad_orgao,
                "piano": lambda f, dur=3.0, vel=0.8: _somar(_piano(f, dur * 1.3, vel), _piano(f / 2, dur, vel * 0.6), 0.8, 0.35),
                "caixinha": lambda f, dur=2.5: cravo(f, min(dur, 1.8), 0.5) * 1.3},
    "lobisomem": {"transpor": -3, "rev": (1.1, 1.0), "extra": extra_tribal, "pad": _pad_lobo,
                  "piano": lambda f, dur=3.0, vel=0.8: flauta(f if f > 180 else f * 2, min(dur, 2.4), vel) * 1.3,
                  "caixinha": lambda f, dur=2.5: harpa(f / 2, dur, 0.6)},
    "cthulhu": {"transpor": 0, "rev": (1.3, 1.2), "extra": extra_vinil, "pad": _pad_desafinado,
                "piano": lambda f, dur=3.0, vel=0.8: passa_baixa(_somar(_piano(f * 1.0045, dur, vel), _piano(f * 0.9955, dur, vel), 0.55, 0.55), 3800, 1),
                "caixinha": lambda f, dur=2.5: teremim(f / 2, dur, 0.7)},
    "mightyblade": {"transpor": 2, "rev": (0.9, 0.9), "extra": extra_marcha, "pad": _pad_metais,
                    "piano": lambda f, dur=3.0, vel=0.8: cravo(f, min(dur, 2.2), 0.3) * 1.7,
                    "caixinha": lambda f, dur=2.5: harpa(f, dur, 0.7)},
    "dnd": {"transpor": 0, "rev": (1.0, 1.0), "extra": extra_burburinho, "pad": _pad_cordas,
            "piano": lambda f, dur=3.0, vel=0.8: harpa(f, min(dur, 3.0), vel) * 1.1,
            "caixinha": lambda f, dur=2.5: flauta(f, min(dur, 1.4), 0.7)},
    "edital": {"transpor": 3, "rev": (1.0, 0.95), "extra": extra_relogio, "pad": _pad_claro,
               "piano": lambda f, dur=3.0, vel=0.8: _somar(_piano(f, dur, vel), _caixinha(f * 2, min(dur, 2.0)), 0.6, 0.3)},
}
VARIA = (0, 0, 3, -2)                      # as faixas 3 e 4 de cada clima: outra semente e outra tonalidade


def aplicar_estilo(nome):
    """Troca os instrumentos das receitas pelos do jogo (as receitas chamam piano, pad e caixinha pelo nome)."""
    global piano, pad, caixinha
    e = ESTILOS.get((nome or "").lower(), {})
    piano, pad, caixinha = e.get("piano", _piano), e.get("pad", _pad), e.get("caixinha", _caixinha)
    REV[0], REV[1] = e.get("rev", (1.0, 1.0))
    return e



# ================================================================ linha de comando

def compor(clima, v, segundos, semente, estilo=None):
    CACHE.clear()
    e = aplicar_estilo(estilo if estilo is not None else getattr(sistema, "ID", ""))
    TRANSP[0] = e.get("transpor", 0) + VARIA[v % len(VARIA)]
    try:
        rng = np.random.default_rng(semente)
        x = CLIMAS[clima](segundos, rng, v)
        # o grave abaixo de ~45 Hz não sai em caixinha de PC nem de celular: só rouba volume do resto
        x = passa_alta(x, 45, 2)
        x = x - passa_baixa(x, 120, 2) * 0.5      # e o grave grosso pela metade: a música aparece no volume normal
        extra = e.get("extra")
        camada = extra(segundos, rng, clima) if extra else None
        if camada is not None:
            k = min(len(x), len(camada))
            # a camada (chiado, burburinho, relógio) acompanha a parte que se ouve (acima de ~180 Hz), bem por baixo,
            # para nunca cobrir a música numa faixa feita quase só de grave (medo, tensão)
            audivel = np.sqrt((passa_alta(x, 180, 2) ** 2).mean())
            ganho = audivel / (np.sqrt((camada ** 2).mean()) + 1e-9) * 0.18
            x = x[:k] + camada[:k] * ganho
    finally:
        TRANSP[0] = 0
    return normalizar(x, rms_alvo=0.075 if clima in AMBIENTES else 0.1)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Compõe a trilha sonora da mesa (MP3 em ferramentas/trilha/<clima>/)")
    p.add_argument("climas", nargs="*", help="só estes climas (padrão: todos)")
    p.add_argument("--faixas", type=int, default=4)
    p.add_argument("--segundos", type=float, default=150)
    p.add_argument("--refazer", action="store_true", help="compõe de novo (outras melodias) por cima das compostas")
    p.add_argument("--apagar", action="store_true", help="apaga só as faixas compostas por este script")
    a = p.parse_args()
    climas = a.climas or [c for c in sistema.CLIMAS if c in CLIMAS]
    for c in climas:
        if c not in CLIMAS:
            sys.exit(f"Clima desconhecido: {c}. Climas: {', '.join(CLIMAS)}")
    if a.apagar:
        for c in climas:
            for arq in (PASTA / c).glob(PREFIXO + "*.mp3"):
                arq.unlink()
                print(f"apagada: {arq.relative_to(AQUI)}")
        return
    for c in climas:
        (PASTA / c).mkdir(parents=True, exist_ok=True)
        for v in range(a.faixas):
            arq = PASTA / c / f"{PREFIXO}{c}-{v + 1}.mp3"
            if arq.exists() and not a.refazer:
                print(f"já existe: {arq.relative_to(AQUI)}")
                continue
            ini = time.time()
            semente = random.randrange(10 ** 9) if a.refazer else (hash(c) % 10 ** 6) * 10 + v
            x = compor(c, v, a.segundos, semente)
            tmp = arq.with_suffix(".tmp.mp3")
            sf.write(str(tmp), x, SR, format="MP3", subtype="MPEG_LAYER_III", compression_level=0.6)
            tmp.replace(arq)
            print(f"composta: {arq.relative_to(AQUI)}  ({a.segundos:.0f} s, {arq.stat().st_size // 1024} KB, "
                  f"{time.time() - ini:.0f} s para compor)")


if __name__ == "__main__":
    main()
