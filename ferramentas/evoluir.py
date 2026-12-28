#!/usr/bin/env python3
"""
Upar pela árvore (aba EVOLUÇÃO): quando pode, o que já foi feito e a troca da ficha.

A mesa recusa sozinha no meio de um combate (campanha/combate.json) e enquanto o Narrador escreve. O resto é do Narrador:

Uso:
  py -3.12 ferramentas/evoluir.py                              mostra como está
  py -3.12 ferramentas/evoluir.py fechar "perseguição no cais" ninguém upa por enquanto (cena tensa); diga o motivo
  py -3.12 ferramentas/evoluir.py abrir                        pode de novo (nos jogos com fase de desenvolvimento: abre a fase)
  py -3.12 ferramentas/evoluir.py mestre "Bia" "Ofuscação"     a personagem achou quem ensine aquilo
  py -3.12 ferramentas/evoluir.py historia                     acabou uma história: os limites "por história" recomeçam

As regras de cada jogo (custo, requisitos, limites) ficam em sistema.py: sistema.evoluir(md, escolhas, extras, ctx).
"""
import hashlib
import json
import os
import pathlib
import re
import sys
import time
import unicodedata

AQUI = pathlib.Path(__file__).resolve().parent
RAIZ = pathlib.Path(os.environ.get("MESA_DADOS") or AQUI.parent)   # dados da mesa (MESA_DADOS: perfil do menu)
ARQUIVO = RAIZ / "campanha" / "evolucao.json"
ANTES = RAIZ / "campanha" / ".evolucao"      # a ficha como era antes de cada passo (as últimas 40)
sys.path.insert(0, str(AQUI))
import seguro   # noqa: E402  gravação à prova de queda de energia
import sistema  # noqa: E402  as regras do jogo

MODO = getattr(sistema, "EVOLUIR_MODO", "livre")     # "livre": a qualquer hora calma; "fase": só na fase de desenvolvimento
_dados = {}


def norm(s):
    s = unicodedata.normalize("NFD", str(s or "").lower())
    return re.sub(r"[^a-z0-9]+", " ", "".join(c for c in s if unicodedata.category(c) != "Mn")).strip()


def ler():
    try:
        d = json.loads(ARQUIVO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    for k, tipo in (("fechada", str), ("fase", bool), ("mestres", list), ("feitos", dict)):
        if not isinstance(d.get(k), tipo):
            d[k] = tipo()
    return d


def gravar(d):
    ARQUIVO.parent.mkdir(parents=True, exist_ok=True)
    seguro.gravar(ARQUIVO, json.dumps(d, ensure_ascii=False, indent=1))


def dados():
    """O que o evolucao.js da mesa e o servidor usam em comum: o bloco JSON entre /*DADOS*/ e /*FIM*/."""
    arq = AQUI / "evolucao.js"
    marca = arq.stat().st_mtime_ns
    if _dados.get("marca") != marca:
        m = re.search(r"/\*DADOS\*/(.*?)/\*FIM\*/", arq.read_text(encoding="utf-8"), re.S)
        _dados.update(marca=marca, d=json.loads(m.group(1)) if m else {})
    return _dados["d"]


def marca(md):
    return hashlib.sha256(md.encode("utf-8")).hexdigest()[:16]


def contexto(arquivo, nome):
    """O que o Narrador liberou para este personagem e o que ele já aumentou nesta história."""
    d, n = ler(), norm(nome)
    meus = [m.get("o_que", "") for m in d["mestres"] if isinstance(m, dict) and norm(m.get("quem"))
            and (norm(m.get("quem")) == n or norm(m.get("quem")) == n.split(" ")[0])]
    return {"mestres": meus, "feitos": dict(d["feitos"].get(arquivo) or {}), "dados": dados()}


def momento():
    """"" se a história permite upar agora; senão, o motivo (o combate e o Narrador escrevendo são vistos pela mesa)."""
    d = ler()
    if d["fechada"]:
        return f"Agora não dá para upar: {d['fechada']}."
    if MODO == "fase" and not d["fase"]:
        return getattr(sistema, "EVOLUIR_ESPERA", "Só na fase de desenvolvimento, que o Narrador abre.")
    return ""


def aplicar(arq, escolhas, extras, nome):
    """Confere tudo pelas regras do jogo e só então troca a ficha. Devolve (resumo, erro). Um erro nunca mexe na ficha."""
    md = arq.read_text(encoding="utf-8")
    if not isinstance(escolhas, list) or not all(isinstance(e, dict) for e in escolhas) or len(escolhas) > 30:
        return None, "Escolhas inválidas."
    extras = extras if isinstance(extras, dict) else {}
    ctx = contexto(arq.name, nome)
    try:
        novo, resumo, feitos = sistema.evoluir(md, escolhas, extras, ctx)
        antes, depois = sistema.ler_ficha(md, arq.name), sistema.ler_ficha(novo, arq.name)
    except ValueError as e:
        return None, str(e) or "Escolhas inválidas."
    except (KeyError, TypeError, IndexError, AttributeError):
        return None, "Não consegui aplicar nesta ficha: nada foi mudado. Peça ao Narrador para conferir a ficha."
    if novo == md or not resumo or not depois or depois.get("nome") != antes.get("nome"):
        return None, "Não consegui aplicar nesta ficha: nada foi mudado. Peça ao Narrador para conferir a ficha."
    guardar(arq.name, md)
    d = ler()                                   # os limites primeiro: se faltar luz aqui, ninguém upa em dobro
    if feitos:
        meu = d["feitos"].setdefault(arq.name, {})
        for f in feitos:
            meu[f] = meu.get(f, 0) + 1
        gravar(d)
    seguro.gravar(arq, novo)
    return resumo, ""


def guardar(nome, md):
    ANTES.mkdir(parents=True, exist_ok=True)
    seguro.gravar(ANTES / f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 10 ** 6:06d}-{nome}", md)
    for velho in sorted(ANTES.glob("*.md"))[:-40]:
        seguro.apagar(velho)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    acao, resto = (sys.argv[1:2] or [""])[0].lower(), sys.argv[2:]
    d = ler()
    if acao == "fechar":
        d["fechada"] = " ".join(resto).strip().rstrip(".")[:120] or "a cena não permite"
        d["fase"] = False
    elif acao == "abrir":
        d["fechada"], d["fase"] = "", MODO == "fase"
        if MODO == "fase":
            d["feitos"] = {}                    # cada fase de desenvolvimento conta do zero
    elif acao == "mestre" and len(resto) >= 2 and norm(resto[0]) and norm(" ".join(resto[1:])):
        novo = {"quem": resto[0].strip()[:60], "o_que": " ".join(resto[1:]).strip()[:80]}
        if novo not in d["mestres"]:
            d["mestres"].append(novo)
    elif acao == "historia":
        d["feitos"] = {}
    elif acao:
        print('Use: abrir | fechar "motivo" | mestre "Personagem" "o que aprendeu" | historia')
        return 1
    if acao:
        gravar(d)
    print("Upar pela árvore:", momento() or "liberado (fora de combate)")
    for m in d["mestres"]:
        print(f"  mestre: {m.get('quem')} pode aprender {m.get('o_que')}")
    for arq, f in d["feitos"].items():
        print(f"  já nesta história, {arq}: {', '.join(f)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
