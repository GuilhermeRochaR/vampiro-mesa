#!/usr/bin/env python3
"""
Anotações da mesa: o bloco de notas da lateral direita da interface (aba "Notas").

O Narrador anota o que os jogadores vão querer lembrar depois (nomes, endereços, pistas, dívidas, promessas);
os jogadores também anotam e apagam pela interface. Tudo fica em campanha/anotacoes.json e vai junto quando a
campanha é guardada.

Uso (Narrador):
  py -3.12 ferramentas/anotar.py "Seu Raimundo, da Pensão Aurora (Rua da Palma), guarda um quarto sem janela"
  py -3.12 ferramentas/anotar.py "O lenço bordado tem letra hebraica" --para "Ana"   # modo grupo: só Ana vê
  py -3.12 ferramentas/anotar.py --listar
"""
import argparse
import json
import os
import pathlib
import secrets
import sys
import time

RAIZ = pathlib.Path(os.environ.get("MESA_DADOS") or pathlib.Path(__file__).resolve().parent.parent)   # dados da mesa (MESA_DADOS: perfil do menu)
ARQUIVO = RAIZ / "campanha" / "anotacoes.json"
MAX_TEXTO = 1500
MAX_NOTAS = 500


def ler():
    try:
        notas = json.loads(ARQUIVO.read_text(encoding="utf-8"))
        return notas if isinstance(notas, list) else []
    except (OSError, ValueError):
        return []


def gravar(notas):
    ARQUIVO.parent.mkdir(parents=True, exist_ok=True)
    tmp = ARQUIVO.with_suffix(".tmp")
    tmp.write_text(json.dumps(notas[-MAX_NOTAS:], ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, ARQUIVO)


def adicionar(texto, autor, para=""):
    texto = str(texto or "").strip()[:MAX_TEXTO]
    if not texto:
        return None
    nota = {"id": secrets.token_hex(4), "texto": texto, "autor": autor, "hora": time.strftime("%Y-%m-%d %H:%M")}
    if para:
        nota["para"] = para
    notas = ler()
    notas.append(nota)
    gravar(notas)
    return nota


def apagar(ident):
    notas = ler()
    resto = [n for n in notas if n.get("id") != ident]
    if len(resto) != len(notas):
        gravar(resto)
    return len(resto) != len(notas)


def editar(ident, texto):
    texto = str(texto or "").strip()[:MAX_TEXTO]
    notas = ler()
    for n in notas:
        if n.get("id") == ident and texto:
            n["texto"] = texto
            gravar(notas)
            return True
    return False


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Anotações da mesa (aba Notas da interface)")
    p.add_argument("texto", nargs="?", default="")
    p.add_argument("--para", default="", help="modo grupo: só este jogador vê a anotação")
    p.add_argument("--listar", action="store_true")
    a = p.parse_args()
    if a.listar or not a.texto:
        for n in ler():
            print(f"[{n.get('id')}] {n.get('autor')}{' → ' + n['para'] if n.get('para') else ''}: {n.get('texto')}")
        return
    nota = adicionar(a.texto, "Narrador", a.para.strip())
    print("Anotado" + (f" (só para {a.para})" if a.para else "") + ".")
    return nota


if __name__ == "__main__":
    main()
