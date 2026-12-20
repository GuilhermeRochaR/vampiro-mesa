#!/usr/bin/env python3
"""
Painel de combate da mesa: ordem de iniciativa, de quem é a vez e como cada um está.

A interface mostra o painel enquanto campanha/combate.json existir (a vitalidade dos personagens dos jogadores
vem das fichas; a dos NPCs é a nota que o Narrador escreve). No livro, a iniciativa é rolada de novo a cada turno
(p. 207): por isso o comando principal é `turno`, com a ordem já rolada.

Uso:
  py -3.12 ferramentas/combate.py turno "Bia=14" "Capanga=11 (Machucado)" "Caio=9"
        começa o combate (turno 1) ou passa para o próximo turno, com a nova ordem; a vez fica com o primeiro
  py -3.12 ferramentas/combate.py vez "Caio"            a vez passa para Caio
  py -3.12 ferramentas/combate.py proximo               a vez passa para o seguinte na ordem
  py -3.12 ferramentas/combate.py nota "Capanga" "Ferido gravemente"   como o NPC está (vazio apaga a nota)
  py -3.12 ferramentas/combate.py sai "Capanga"         tira da ordem (fugiu, caiu, saiu da cena)
  py -3.12 ferramentas/combate.py fim                   encerra o combate (o painel some)
  py -3.12 ferramentas/combate.py                       mostra o combate atual
"""
import json
import os
import pathlib
import re
import sys

AQUI = pathlib.Path(__file__).resolve().parent
RAIZ = pathlib.Path(os.environ.get("MESA_DADOS") or AQUI.parent)   # dados da mesa (MESA_DADOS: perfil do menu)
ARQUIVO = RAIZ / "campanha" / "combate.json"
sys.path.insert(0, str(AQUI))
import seguro  # noqa: E402  gravação à prova de queda de energia


def ler():
    try:
        d = json.loads(ARQUIVO.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def gravar(d):
    seguro.gravar(ARQUIVO, json.dumps(d, ensure_ascii=False, indent=1))


def igual(a, b):
    return a.strip().lower() == b.strip().lower()


def achar(d, nome):
    for c in d.get("ordem", []):
        if igual(c["nome"], nome):
            return c
    primeiros = [c for c in d.get("ordem", []) if c["nome"].lower().split(" ")[0] == nome.strip().lower().split(" ")[0]]
    return primeiros[0] if len(primeiros) == 1 else None


def ler_entrada(txt):
    """"Bia=14", "Capanga = 11 (Machucado)" ou "Bia 14" -> {nome, ini, nota}."""
    m = re.match(r"^\s*(.+?)\s*(?:=|:|\s)\s*(-?\d+)\s*(?:\((.*)\))?\s*$", txt)
    if not m:
        raise ValueError(f"Não entendi \"{txt}\": use \"Nome=iniciativa\", ex.: \"Bia=14\".")
    return {"nome": m.group(1).strip()[:40], "ini": int(m.group(2)), "nota": (m.group(3) or "").strip()[:60]}


def texto(d):
    if not d:
        return "Nenhum combate em andamento."
    linhas = [f"COMBATE · turno {d.get('turno', 1)}"]
    for c in d.get("ordem", []):
        seta = "▶" if d.get("vez") and igual(c["nome"], d["vez"]) else " "
        linhas.append(f" {seta} {c['nome']} ({c['ini']})" + (f" · {c['nota']}" if c.get("nota") else ""))
    return "\n".join(linhas)


def turno(entradas):
    d = ler()
    notas = {c["nome"].lower(): c.get("nota", "") for c in (d or {}).get("ordem", [])}
    ordem = []
    for e in entradas:
        c = ler_entrada(e)
        if not c["nota"]:
            c["nota"] = notas.get(c["nome"].lower(), "")     # a nota do NPC continua de um turno para o outro
        ordem = [x for x in ordem if not igual(x["nome"], c["nome"])] + [c]
    if not ordem:
        raise ValueError("Diga a ordem: turno \"Nome=iniciativa\" ...")
    ordem.sort(key=lambda c: -c["ini"])                      # estável: no empate, fica a ordem em que vieram
    d = {"turno": (d or {}).get("turno", 0) + 1, "ordem": ordem, "vez": ordem[0]["nome"]}
    gravar(d)
    return d


def main(args):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if not args:
        print(texto(ler()))
        return 0
    acao, resto = args[0].lower(), args[1:]
    try:
        if acao == "turno":
            print(texto(turno(resto)))
            return 0
        if acao == "fim":
            ARQUIVO.unlink(missing_ok=True)
            print("Combate encerrado.")
            return 0
        d = ler()
        if not d:
            print("Nenhum combate em andamento: comece com  combate.py turno \"Nome=iniciativa\" ...")
            return 1
        if acao in ("vez", "nota", "sai"):
            if not resto:
                raise ValueError(f"Diga o nome: combate.py {acao} \"Nome\"")
            c = achar(d, resto[0])
            if not c:
                raise ValueError(f"{resto[0]} não está no combate (veja: combate.py).")
            if acao == "vez":
                d["vez"] = c["nome"]
            elif acao == "nota":
                c["nota"] = " ".join(resto[1:]).strip()[:60]
            else:
                d["ordem"] = [x for x in d["ordem"] if x is not c]
                if d.get("vez") and igual(d["vez"], c["nome"]):
                    d["vez"] = ""
        elif acao == "proximo":
            nomes = [c["nome"] for c in d["ordem"]]
            atual = next((i for i, n in enumerate(nomes) if igual(n, d.get("vez") or "")), -1)
            d["vez"] = nomes[atual + 1] if atual + 1 < len(nomes) else ""
            if not d["vez"]:
                print("Todos já agiram neste turno: role a iniciativa e use  combate.py turno ...")
        else:
            raise ValueError(f"Não conheço \"{acao}\". Use: turno, vez, proximo, nota, sai, fim.")
        gravar(d)
        print(texto(d))
        return 0
    except ValueError as e:
        print(e)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
