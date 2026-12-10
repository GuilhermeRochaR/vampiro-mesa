#!/usr/bin/env python3
"""
Itens da mesa: o inventário de cada personagem (aba Notas → Itens, na interface).

Cada item tem um dono: o nome de um personagem de jogador ou de um NPC. Os jogadores veem só os próprios itens;
o Narrador vê todos. Tudo fica em campanha/itens.json e vai junto quando a campanha é guardada.

Uso (Narrador):
  py -3.12 ferramentas/itens.py dar "Marcus" "Faca de caça" --desc "lâmina serrilhada, 2 dados de dano letal"
  py -3.12 ferramentas/itens.py dar "Marcus" "Bolsa de sangue" --qtd 2
  py -3.12 ferramentas/itens.py tirar "Marcus" "Bolsa de sangue"            # tira 1 (ou --qtd N; --tudo)
  py -3.12 ferramentas/itens.py mover "Marcus" "Seu Raimundo" "Faca de caça"  # de um dono para outro (NPC também)
  py -3.12 ferramentas/itens.py --listar                                    # todos
  py -3.12 ferramentas/itens.py --listar --de "Marcus"
O nome do item pode ser trocado pelo id que aparece em --listar.
"""
import argparse
import json
import os
import pathlib
import re
import secrets
import sys
import time
import unicodedata

RAIZ = pathlib.Path(__file__).resolve().parent.parent
ARQUIVO = RAIZ / "campanha" / "itens.json"
MAX_ITENS = 800


def normalizar(s):
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).strip().lower()


def ler():
    try:
        itens = json.loads(ARQUIVO.read_text(encoding="utf-8"))
        return itens if isinstance(itens, list) else []
    except (OSError, ValueError):
        return []


def gravar(itens):
    ARQUIVO.parent.mkdir(parents=True, exist_ok=True)
    tmp = ARQUIVO.with_suffix(".tmp")
    tmp.write_text(json.dumps(itens[-MAX_ITENS:], ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, ARQUIVO)


def mesmo_dono(dono, alvo):
    """"Marcus" casa com "Marcus Vale" (primeiro nome) e vice-versa."""
    a, b = normalizar(dono), normalizar(alvo)
    return bool(a and b) and (a == b or a.split(" ")[0] == b or b.split(" ")[0] == a)


def achar(itens, dono, item):
    alvo = normalizar(item)
    for it in itens:
        if it.get("id") == item and (not dono or mesmo_dono(it.get("dono"), dono)):
            return it
    for it in itens:
        if normalizar(it.get("nome")) == alvo and (not dono or mesmo_dono(it.get("dono"), dono)):
            return it
    return None


def dar(dono, nome, desc="", qtd=1, por="Narrador"):
    dono, nome = str(dono or "").strip()[:60], str(nome or "").strip()[:80]
    if not dono or not nome:
        return None
    qtd = max(1, min(999, int(qtd or 1)))
    itens = ler()
    it = next((i for i in itens if mesmo_dono(i.get("dono"), dono) and normalizar(i.get("nome")) == normalizar(nome)), None)
    if it:
        it["qtd"] = int(it.get("qtd", 1)) + qtd
        if desc:
            it["desc"] = str(desc).strip()[:400]
    else:
        it = {"id": secrets.token_hex(4), "nome": nome, "desc": str(desc or "").strip()[:400], "qtd": qtd,
              "dono": dono, "por": por, "hora": time.strftime("%Y-%m-%d %H:%M")}
        itens.append(it)
    gravar(itens)
    return it


def tirar(dono, item, qtd=1, tudo=False):
    """Tira `qtd` (ou tudo) do item. Devolve o item como estava, ou None."""
    itens = ler()
    it = achar(itens, dono, item)
    if not it:
        return None
    if tudo or int(it.get("qtd", 1)) <= qtd:
        itens.remove(it)
    else:
        it["qtd"] = int(it.get("qtd", 1)) - qtd
    gravar(itens)
    return it


def mover(de, para, item, qtd=None):
    """Passa o item (ou só `qtd` unidades) de um dono para outro."""
    para = str(para or "").strip()[:60]
    if not para:
        return None
    itens = ler()
    it = achar(itens, de, item)
    if not it:
        return None
    total = int(it.get("qtd", 1))
    if qtd is None or qtd >= total:
        it["dono"] = para
        it["hora"] = time.strftime("%Y-%m-%d %H:%M")
        gravar(itens)
        return it
    it["qtd"] = total - qtd
    gravar(itens)
    return dar(para, it["nome"], it.get("desc", ""), qtd, it.get("por", "Narrador"))


def editar(ident, nome=None, desc=None, qtd=None):
    itens = ler()
    for it in itens:
        if it.get("id") == ident:
            if nome is not None and str(nome).strip():
                it["nome"] = str(nome).strip()[:80]
            if desc is not None:
                it["desc"] = str(desc).strip()[:400]
            if qtd is not None:
                it["qtd"] = max(1, min(999, int(qtd)))
            gravar(itens)
            return it
    return None


def texto_item(it):
    q = int(it.get("qtd", 1))
    return f"{it['nome']}{f' ×{q}' if q > 1 else ''}"


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Itens dos personagens (aba Notas → Itens da interface)")
    p.add_argument("acao", nargs="?", choices=["dar", "tirar", "mover"])
    p.add_argument("args", nargs="*")
    p.add_argument("--desc", default="")
    p.add_argument("--qtd", type=int, default=None)
    p.add_argument("--tudo", action="store_true")
    p.add_argument("--listar", action="store_true")
    p.add_argument("--de", default="")
    a = p.parse_args()
    if a.listar or not a.acao:
        for it in ler():
            if a.de and not mesmo_dono(it.get("dono"), a.de):
                continue
            print(f"[{it.get('id')}] {it.get('dono')}: {texto_item(it)}" + (f" — {it['desc']}" if it.get("desc") else ""))
        return
    if a.acao == "dar":
        if len(a.args) < 2:
            sys.exit('Uso: itens.py dar "Dono" "Item" [--desc ...] [--qtd N]')
        it = dar(a.args[0], a.args[1], a.desc, a.qtd or 1)
        print(f"{a.args[0]} recebeu {a.args[1]}" + (f" ×{a.qtd}" if a.qtd and a.qtd > 1 else "") + f" (agora: {texto_item(it)}).")
    elif a.acao == "tirar":
        if len(a.args) < 2:
            sys.exit('Uso: itens.py tirar "Dono" "Item" [--qtd N | --tudo]')
        it = tirar(a.args[0], a.args[1], a.qtd or 1, a.tudo)
        print(f"Tirado de {a.args[0]}: {a.args[1]}." if it else f"{a.args[0]} não tem '{a.args[1]}' (veja --listar).")
        return 0 if it else 1
    elif a.acao == "mover":
        if len(a.args) < 3:
            sys.exit('Uso: itens.py mover "De" "Para" "Item" [--qtd N]')
        it = mover(a.args[0], a.args[1], a.args[2], a.qtd)
        print(f"{a.args[2]} passou de {a.args[0]} para {a.args[1]}." if it
              else f"{a.args[0]} não tem '{a.args[2]}' (veja --listar).")
        return 0 if it else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
