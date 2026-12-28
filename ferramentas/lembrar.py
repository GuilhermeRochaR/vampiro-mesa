#!/usr/bin/env python3
"""
O que já aconteceu nesta campanha, ao pé da letra: procura no diário, nos resumos de sessão e em todas as conversas
guardadas (inclusive as das sessões passadas). O Narrador usa antes de citar algo que não está na conversa de agora.

Uso:
  py -3.12 ferramentas/lembrar.py "Hesta aperto de mão"        os trechos que mais combinam, do mais certo ao menos
  py -3.12 ferramentas/lembrar.py "Hesta" --trechos 12         mais trechos (até 20)
"""
import argparse
import json
import os
import pathlib
import re
import sys
import unicodedata

RAIZ = pathlib.Path(os.environ.get("MESA_DADOS") or pathlib.Path(__file__).resolve().parent.parent)
CAMPANHA = RAIZ / "campanha"
VAZIAS = set("que com para por uma uns umas dos das nos nas ele ela eles elas seu sua seus suas foi era tem mais como quando onde "
             "quem isso esse essa este esta sobre qual aos the pelo pela mas nao sim".split())
LARGURA = 700


def norm(s):
    """Sem acento e minúsculo, com o MESMO tamanho do original (as posições continuam valendo)."""
    return "".join((unicodedata.normalize("NFD", c)[0].lower() or c)[:1] for c in s)


def fala(m):
    """(quem, texto) de uma linha do chat; o que foi em segredo continua marcado."""
    if m.get("segmentos"):
        partes = []
        for s in m["segmentos"]:
            para = s.get("para")
            nomes = ", ".join(para) if isinstance(para, list) else para
            partes.append(f"[em segredo, só para {nomes}: {s.get('texto', '')}]" if para else s.get("texto", ""))
        texto = "".join(partes)
    elif m.get("acoes"):
        texto = "\n".join(f"{a.get('personagem') or a.get('nome')}{' (em segredo)' if a.get('privado') else ''}: {a.get('texto', '')}"
                          for a in m["acoes"] if isinstance(a, dict) and a.get("texto"))
    else:
        texto = m.get("texto") or ""
    texto = re.sub(r"\[desenho\].*?\[/desenho\]|⟦[^⟧]*⟧", "", str(texto), flags=re.S | re.I)
    return {"narrador": "Narrador", "jogador": "Jogador", "rodada": "Jogadores"}.get(m.get("quem"), ""), texto.strip()


def trechos():
    """Tudo o que se pode lembrar: (ordem no tempo, de onde veio, texto)."""
    n = 0
    for arq in sorted((CAMPANHA / "sessoes").glob("*.md")) + [CAMPANHA / "diario.md"]:
        try:
            blocos = re.split(r"\n\s*\n|\n(?=- |#)", arq.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
        for b in blocos:
            if b.strip():
                n += 1
                yield n, arq.stem, b.strip()
    chats = list(CAMPANHA.glob("chat*.jsonl"))
    chats.sort(key=lambda p: (p.name in ("chat.jsonl", "chat-grupo.jsonl"), p.name))     # a conversa de agora por último
    for arq in chats:
        try:
            linhas = arq.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for l in linhas:
            try:
                m = json.loads(l)
            except ValueError:
                continue
            quem, texto = fala(m) if isinstance(m, dict) else ("", "")
            if quem and texto:
                n += 1
                yield n, f"{quem}, {m.get('hora') or 'sem hora'}", texto


def procurar(pedido, quantos=8):
    palavras = list(dict.fromkeys(p for p in re.findall(r"\w+", norm(pedido)) if len(p) > 2 and p not in VAZIAS))
    if not palavras:
        return []
    raizes = [re.compile(r"\b" + re.escape(p[:max(4, len(p) - 2)] if len(p) > 5 else p)) for p in palavras]
    tudo = [(n, de, t, norm(t)) for n, de, t in trechos()]
    peso = [1 / (1 + sum(bool(r.search(x[3])) for x in tudo)) ** 0.5 for r in raizes]       # palavra rara vale mais
    achados = []
    for n, de, t, plano in tudo:
        onde = [r.search(plano) for r in raizes]
        if any(onde):
            achados.append((sum(p for p, o in zip(peso, onde) if o) + sum(map(bool, onde)) * .05, n, de, t, plano))
    achados.sort(key=lambda a: (-a[0], -a[1]))
    vistos = set()                                 # a mesma fala mandada duas vezes conta uma
    achados = [a for a in achados if not (a[4][-200:] in vistos or vistos.add(a[4][-200:]))][:quantos]
    saida = []
    for _, n, de, t, plano in sorted(achados, key=lambda a: a[1]):
        if len(t) > LARGURA:                       # a janela do texto com mais palavras do pedido
            pos = sorted(m.start() for r in raizes for m in r.finditer(plano))
            ini = max((max(0, p - 120) for p in pos), key=lambda i: (len({r.pattern for r in raizes if r.search(plano[i:i + LARGURA])}), -i))
            t = ("…" if ini else "") + t[ini:ini + LARGURA].strip() + ("…" if ini + LARGURA < len(t) else "")
        saida.append((de, t))
    return saida


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Procura no que já aconteceu nesta campanha.")
    ap.add_argument("palavras", nargs="+")
    ap.add_argument("--trechos", type=int, default=8)
    a = ap.parse_args()
    achados = procurar(" ".join(a.palavras), max(1, min(a.trechos, 20)))
    if not achados:
        print("Nada disso aparece no que foi jogado. Tente outras palavras (nomes, lugares); se continuar sem nada, NÃO "
              "afirme que aconteceu: pergunte ao jogador ou siga sem citar.")
        return 0
    print(f"{len(achados)} trecho(s) do que já foi jogado, do mais antigo ao mais novo:\n")
    for de, t in achados:
        print(f"[{de}]\n{t}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
