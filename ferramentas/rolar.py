#!/usr/bin/env python3
"""
Rolador de dados para Vampiro: A Máscara 3ª edição (Revised).

Regras implementadas (páginas do livro, que batem com as páginas do PDF):
  - d10; cada dado >= dificuldade é um sucesso; dificuldade padrão 6, entre 2 e 10 (p. 191-192)
  - cada 1 cancela um sucesso; sem nenhum sucesso + algum 1 = FALHA CRÍTICA (p. 192)
  - especialização: cada 10 é sucesso e é rolado de novo, enquanto sair 10 (p. 117)
  - Força de Vontade: +1 sucesso automático, declarado ANTES, não pode ser cancelado (p. 136-137, 193)
  - testes de dano e de absorção: dificuldade 6, não têm falha crítica; dano nunca tem menos de 1 dado (p. 208-209)
  - iniciativa: 1d10 + Destreza + Raciocínio, menos a penalidade de ferimentos (p. 207)

Uso:
  python ferramentas/rolar.py teste PARADA [DIF] [--esp] [--fdv] [--motivo "texto"]
  python ferramentas/rolar.py dano PARADA [--motivo "texto"]
  python ferramentas/rolar.py absorcao PARADA [--motivo "texto"]
  python ferramentas/rolar.py iniciativa BONUS [--motivo "Nome"]
  python ferramentas/rolar.py d10 [QUANTIDADE]
  (todos aceitam --para "Nome": no modo grupo, só esse jogador vê a rolagem)
  (todos aceitam --jogador "Nome": a rolagem é do personagem desse jogador, e na interface é ele
   quem toca no botão para rolar; sem --jogador, é rolagem de NPC e os dados rolam sozinhos)

Exemplos:
  python ferramentas/rolar.py teste 6 7 --jogador "Lúcia" --motivo "Destreza+Furtividade de Lúcia"
  python ferramentas/rolar.py teste 8 6 --esp --fdv --motivo "Carisma+Lábia (esp. Mentiras)"
"""
import argparse
import datetime
import os
import pathlib
import secrets
import sys

RAIZ = pathlib.Path(os.environ.get("MESA_DADOS") or pathlib.Path(__file__).resolve().parent.parent)   # dados da mesa (MESA_DADOS: perfil do menu)
LOG = RAIZ / "campanha" / "rolagens.log"

_rng = secrets.SystemRandom()


def d10(n):
    return [_rng.randint(1, 10) for _ in range(n)]


def registrar(linha):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        carimbo = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with LOG.open("a", encoding="utf-8") as f:
            f.write(f"[{carimbo}] {linha}\n")
    except OSError:
        pass  # o log é conveniência; a rolagem continua valendo


def grau(sucessos):
    nomes = {1: "mínimo", 2: "moderado", 3: "total", 4: "excepcional"}
    return nomes.get(sucessos, "fenomenal") if sucessos > 0 else ""


def teste(parada, dif, especializacao=False, fdv=False):
    """Retorna (texto, resumo) de um teste comum."""
    if not 2 <= dif <= 10:
        raise SystemExit("Dificuldade precisa ficar entre 2 e 10.")
    if parada < 1 and not fdv:
        return ("Parada com 0 dados: a ação não pode ser tentada (sem sucessos).",
                "0 dados")

    dados = d10(max(parada, 0))
    sucessos = sum(1 for d in dados if d >= dif)
    uns = dados.count(1)

    extras = []
    if especializacao:
        pendentes = dados.count(10)
        while pendentes:
            nova = d10(pendentes)
            extras.extend(nova)
            pendentes = nova.count(10)
    sucessos_extras = sum(1 for d in extras if d >= dif)

    falha_critica = (sucessos == 0 and uns > 0 and not fdv)
    liquido = max(0, sucessos + sucessos_extras - uns)
    total = liquido + (1 if fdv else 0)

    partes = [f"Dados: {dados}"]
    if extras:
        partes.append(f"Re-rolagens da especialização (10s): {extras}")
    partes.append(f"Dificuldade {dif} | sucessos {sucessos + sucessos_extras} | uns {uns}"
                  + (" | +1 sucesso de Força de Vontade" if fdv else ""))

    if falha_critica:
        resultado = "FALHA CRÍTICA"
    elif total == 0:
        resultado = "FALHA"
    else:
        resultado = f"SUCESSO: {total} ({grau(total)})"
    partes.append(f"=> {resultado}")
    return "\n".join(partes), resultado


def sem_falha_critica(parada, rotulo, minimo_1=False):
    if minimo_1:
        parada = max(parada, 1)
    if parada < 1:
        return f"{rotulo}: 0 dados, nenhum sucesso.", "0"
    dados = d10(parada)
    sucessos = sum(1 for d in dados if d >= 6)
    txt = (f"Dados: {dados}\nDificuldade 6 (sem falha crítica)\n"
           f"=> {rotulo}: {sucessos} sucesso(s)")
    return txt, f"{rotulo}: {sucessos}"


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    p = argparse.ArgumentParser(description="Dados de Vampiro: A Máscara 3ª ed.")
    sub = p.add_subparsers(dest="modo", required=True)
    # --para "Nome": no modo grupo, a rolagem só aparece para esse jogador (a interface lê o argumento)
    comum = argparse.ArgumentParser(add_help=False)
    comum.add_argument("--para", default="", help="modo grupo: rolagem privada deste jogador")
    # --jogador "Nome": de quem é a rolagem (jogador ou personagem); a interface espera ele tocar para rolar
    comum.add_argument("--jogador", default="", help="rolagem do personagem deste jogador (não de NPC)")

    t = sub.add_parser("teste", help="teste comum", parents=[comum])
    t.add_argument("parada", type=int)
    t.add_argument("dif", type=int, nargs="?", default=6)
    t.add_argument("--esp", action="store_true", help="especialização se aplica (10s rolam de novo)")
    t.add_argument("--fdv", action="store_true", help="gastou 1 ponto de Força de Vontade")
    t.add_argument("--motivo", default="")

    for nome in ("dano", "absorcao"):
        s = sub.add_parser(nome, parents=[comum])
        s.add_argument("parada", type=int)
        s.add_argument("--motivo", default="")

    i = sub.add_parser("iniciativa", help="1d10 + Destreza + Raciocínio - penalidade de ferimentos", parents=[comum])
    i.add_argument("bonus", type=int)
    i.add_argument("--motivo", default="")

    r = sub.add_parser("d10", help="rolagem crua", parents=[comum])
    r.add_argument("quantidade", type=int, nargs="?", default=1)
    r.add_argument("--motivo", default="")

    a = p.parse_args()
    motivo = f" — {a.motivo}" if getattr(a, "motivo", "") else ""

    if a.modo == "teste":
        txt, res = teste(a.parada, a.dif, a.esp, a.fdv)
        cab = f"TESTE {a.parada} dados, dif {a.dif}" + (" +esp" if a.esp else "") + (" +FdV" if a.fdv else "")
    elif a.modo == "dano":
        txt, res = sem_falha_critica(a.parada, "Dano", minimo_1=True)
        cab = f"DANO {max(a.parada, 1)} dados"
    elif a.modo == "absorcao":
        txt, res = sem_falha_critica(a.parada, "Absorvido")
        cab = f"ABSORÇÃO {a.parada} dados"
    elif a.modo == "iniciativa":
        dado = d10(1)[0]
        res = f"Iniciativa {dado + a.bonus}"
        txt = f"1d10 = {dado} + {a.bonus}\n=> {res}"
        cab = "INICIATIVA"
    else:
        dados = d10(max(a.quantidade, 1))
        res = str(dados)
        txt = f"=> {dados}"
        cab = f"{len(dados)}d10"

    print(f"{cab}{motivo}\n{txt}")
    registrar(f"{cab}{motivo} | {res} | {txt.splitlines()[0]}")


if __name__ == "__main__":
    main()
