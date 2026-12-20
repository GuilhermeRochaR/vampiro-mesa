#!/usr/bin/env python3
"""
Atualiza a cena (dia e hora, local, clima e luz...) em campanha/estado-atual.md, só nos campos dados.

É o que aparece no topo da interface, ao lado do nome do jogo. O Narrador roda sempre que o lugar ou a hora mudarem
na narração (viagem, outra sala, horas que passaram), sem esperar o fim da cena e sem reescrever o arquivo todo.

Uso:
  py -3.12 ferramentas/cena.py --local "Estação de Arkham" --tempo "sábado, 6 de setembro de 1924, ~15h"
  py -3.12 ferramentas/cena.py --luz "tarde de chuva fina"
  py -3.12 ferramentas/cena.py --campo "Fase da lua=Crescente"     (qualquer outro campo da cena)
  py -3.12 ferramentas/cena.py --mostrar
--tempo é o campo de tempo deste jogo (ex.: "Dia e hora no jogo", "Noite no jogo"); --luz é "Clima e luz".
"""
import argparse
import os
import pathlib
import re
import sys

AQUI = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import sistema  # noqa: E402

ARQUIVO = pathlib.Path(os.environ.get("MESA_DADOS") or AQUI.parent) / "campanha" / "estado-atual.md"


def atualizar(texto, campos):
    """Troca (ou acrescenta) as linhas "- Campo: valor". Devolve o texto novo."""
    linhas = texto.splitlines()
    for chave, valor in campos.items():
        valor = re.sub(r"\s+", " ", str(valor)).strip()[:200]
        padrao = re.compile(rf"^- {re.escape(chave)}:")
        i = next((n for n, l in enumerate(linhas) if padrao.match(l)), None)
        if i is not None:
            linhas[i] = f"- {chave}: {valor}"
            continue
        ultimo = next((n for n, l in enumerate(linhas) if l.startswith("- ")), None)   # no fim do 1º bloco de campos
        while ultimo is not None and ultimo + 1 < len(linhas) and linhas[ultimo + 1].startswith("- "):
            ultimo += 1
        if ultimo is None:
            if not linhas:
                linhas = ["# Estado atual", ""]
            linhas.append(f"- {chave}: {valor}")
        else:
            linhas.insert(ultimo + 1, f"- {chave}: {valor}")
    return "\n".join(linhas) + "\n"


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Atualiza a cena (topo da interface) em campanha/estado-atual.md")
    p.add_argument("--tempo", help=f'"{sistema.CAMPO_TEMPO}"')
    p.add_argument("--local", help='"Local"')
    p.add_argument("--luz", help='"Clima e luz"')
    p.add_argument("--campo", action="append", default=[], metavar="NOME=VALOR", help="outro campo da cena")
    p.add_argument("--mostrar", action="store_true", help="só mostra os campos da cena")
    a = p.parse_args()
    try:
        texto = ARQUIVO.read_text(encoding="utf-8")
    except OSError:
        texto = ""
    campos = {}
    if a.tempo:
        campos[sistema.CAMPO_TEMPO] = a.tempo
    if a.local:
        campos["Local"] = a.local
    if a.luz:
        campos["Clima e luz"] = a.luz
    for c in a.campo:
        nome, _, valor = c.partition("=")
        if not nome.strip() or not valor.strip():
            p.error(f'--campo precisa de NOME=VALOR (veio "{c}")')
        campos[nome.strip()] = valor
    if campos and not a.mostrar:
        ARQUIVO.parent.mkdir(parents=True, exist_ok=True)
        tmp = ARQUIVO.with_suffix(".tmp")
        tmp.write_text(atualizar(texto, campos), encoding="utf-8")
        os.replace(tmp, ARQUIVO)
        texto = ARQUIVO.read_text(encoding="utf-8")
    elif not a.mostrar:
        p.error("diga o que mudou: --tempo, --local, --luz ou --campo")
    for chave in sistema.CAMPOS_CENA:
        m = re.search(rf"^- {re.escape(chave)}:[ \t]*(.*)$", texto, re.M)
        if m and chave in (sistema.CAMPO_TEMPO, "Local", "Clima e luz", "Fase da lua", "Mundo") or (m and chave in campos):
            print(f"{chave}: {m.group(1).strip()}")


if __name__ == "__main__":
    main()
