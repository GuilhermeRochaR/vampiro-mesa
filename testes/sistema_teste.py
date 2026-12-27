#!/usr/bin/env python3
"""
A parte dos testes automáticos que é própria do SISTEMA DE JOGO (Vampiro: A Máscara 3ª ed.):
a ficha inventada dos jogadores de teste, as regras dos dados e as rolagens que o Narrador falso faz.
O resto (testes/rodar_testes.py e testes/narrador_falso.py) é igual nas três mesas.
"""

FICHA = """# Ficha — {nome}

- Jogador: {jogador}            - Crônica: Teste
- Natureza: Sobrevivente           - Comportamento: Diretor        - Conceito: teste
- Clã: Brujah                - Geração: 12ª              - Senhor (Sire): ninguém

## Atributos (7/5/3; 1 grátis em cada)
| Físicos | | Sociais | | Mentais | |
|---|---|---|---|---|---|
| Força | 2 | Carisma | 2 | Percepção | 3 |
| Destreza | 3 | Manipulação | 2 | Inteligência | 2 |
| Vigor | 2 | Aparência | 2 | Raciocínio | 3 |

## Habilidades (13/9/5; máx. 3 na criação)
| Talentos | | Perícias | | Conhecimentos | |
|---|---|---|---|---|---|
| Prontidão | 2 | Furtividade | 3 | Investigação | 1 |

Especializações (Características 4+):

## Vantagens
- Disciplinas (3): Rapidez 1, Potência 1, Presença 1
- Antecedentes (5): Recursos 2, Contatos 3
- Virtudes (7; 1 grátis em cada): Consciência 3 · Autocontrole 3 · Coragem 4

## Traços derivados
- Humanidade: 6
- Força de Vontade permanente: 4   atual: 4
- Pontos de Sangue: atual 10 / máx. 11   gasto por turno: 1

## Vitalidade (/ contusão ou letal, X agravado)
| Nível | Penalidade | Dano |
|---|---|---|
| Escoriado | 0 | [{d1}] |
| Machucado | -1 | [{d2}] |
| Ferido | -1 | [ ] |
| Ferido gravemente | -2 | [ ] |
| Espancado | -2 | [ ] |
| Aleijado | -5 | [ ] |
| Incapacitado | — | [ ] |

## Experiência
- Total ganho: 0   Disponível: 0
"""

# como o painel de combate mostra um personagem com a ficha "ferida" (ficha(..., ferida=True))
FERIDA_NO_COMBATE = "Machucado -1"

# rolagem de jogador que o Narrador falso faz no modo grupo (comando depois de "python ")
ROLAGEM_DO_JOGADOR = 'ferramentas/rolar.py teste 5 6 --jogador "Bia" --motivo "Percepção+Prontidão"'

# rolagens de exemplo: cada uma tem de virar um cartão de dados na interface (sistema.js: lerRolagens)
ROLAGENS_EXEMPLO = [
    ["teste", "4", "6", "--jogador", "Bia", "--motivo", "teste"],
    ["teste", "6", "7", "--esp", "--fdv"],
    ["dano", "3"],
    ["absorcao", "2"],
    ["iniciativa", "6"],
    ["d10", "3"],
]
# o que a primeira rolagem de exemplo escreve (confere que o rolar.py funciona)
SAIDA_ROLAGEM = "TESTE 4 dados"


def ficha(nome, jogador="", ferida=False):
    return FICHA.format(nome=nome, jogador=jogador, d1="/" if ferida else " ", d2="/" if ferida else " ")


def testes_dados(rolar, check, secao):
    """As regras dos dados, com dados combinados (sem sorte)."""
    secao("Dados (regras da p. 191-193, 117, 208)")

    def com_dados(sequencias, f):
        """Roda f() com dados combinados: cada chamada de d10 devolve a próxima sequência da lista."""
        filas = [list(s) for s in sequencias]
        original = rolar.d10
        rolar.d10 = lambda n: filas.pop(0)
        try:
            return f()
        finally:
            rolar.d10 = original
    r = com_dados([[10, 8, 6, 9, 1]], lambda: rolar.teste(5, 6)[1])
    check(r == "SUCESSO: 3 (total)", "cada 1 cancela um sucesso", r)
    r = com_dados([[1, 3, 4]], lambda: rolar.teste(3, 6)[1])
    check(r == "FALHA CRÍTICA", "nenhum sucesso + um 1 = falha crítica", r)
    r = com_dados([[7, 1, 2]], lambda: rolar.teste(3, 6)[1])
    check(r == "FALHA", "sucessos cancelados pelos 1 = falha simples, não crítica", r)
    r = com_dados([[1, 3, 4]], lambda: rolar.teste(3, 6, fdv=True)[1])
    check(r.startswith("SUCESSO: 1"), "Força de Vontade: 1 sucesso que o 1 não cancela, sem falha crítica", r)
    r = com_dados([[10, 2], [10], [7]], lambda: rolar.teste(2, 6, especializacao=True)[1])
    check(r == "SUCESSO: 3 (total)", "especialização: cada 10 rola de novo, enquanto sair 10", r)
    r = com_dados([[5]], lambda: rolar.sem_falha_critica(0, "Dano", minimo_1=True)[0])
    check("Dados: [5]" in r, "dano nunca tem menos de 1 dado", r)
    check(rolar.teste(0, 6)[1] == "0 dados", "parada zero: a ação não pode ser tentada")
    try:
        rolar.teste(3, 11)
        check(False, "dificuldade acima de 10 é recusada")
    except SystemExit:
        check(True, "dificuldade acima de 10 é recusada")
    contagem = sum(1 for _ in range(4000) if rolar.d10(1)[0] == 10)
    check(250 < contagem < 560, f"dado honesto: ~10% de 10 em 4000 rolagens ({contagem})")


# "- Situação: ..." que o Narrador escreve na ficha: as primeiras encerram o personagem, as outras não
SITUACOES_FIM = ["Morte Final (sessão 3, ao sol)", "destruído (sessão 5, estaca e fogo)"]
SITUACOES_VIVO = ["em torpor (sessão 4)", "ferido, escondido no refúgio"]


def testes_ficha(sistema, check):
    """A mesa lê da ficha os valores certos (é o que aparece no painel e no combate)."""
    f = sistema.ler_ficha(ficha("Teste Bia", "Bia", ferida=True), "teste-bia.md")
    cab = dict(f["cabecalho"])
    check(f["nome"] == "Teste Bia" and cab.get("Clã") == "Brujah" and cab.get("Jogador") == "Bia",
          "nome, jogador e clã vêm do cabeçalho", cab)
    at = {i["nome"]: i["valor"] for g in f["atributos"] for i in g["itens"]}
    check(len(at) == 9 and at["Destreza"] == 3 and at["Raciocínio"] == 3, "os 9 Atributos com os valores", at)
    hab = {i["nome"]: i["valor"] for g in f["habilidades"] for i in g["itens"]}
    check(hab.get("Furtividade") == 3 and hab.get("Prontidão") == 2, "as Habilidades com os valores", hab)
    check(f["humanidade"] == 6 and f["fdv"] == {"perm": 4, "atual": 4}, "Humanidade e Força de Vontade",
          (f["humanidade"], f["fdv"]))
    check(f["sangue"] == {"atual": 10, "max": 11, "turno": 1}, "Pontos de Sangue: atual, máximo e por turno", f["sangue"])
    check(len(f["vitalidade"]) == 7 and [v["dano"] for v in f["vitalidade"][:3]] == ["/", "/", ""],
          "os 7 níveis de Vitalidade com o dano marcado", f["vitalidade"])
    check(sistema.estado_ferimento(f) == FERIDA_NO_COMBATE, "o pior ferimento vai para o painel de combate",
          sistema.estado_ferimento(f))
    check(sistema.estado_ferimento(sistema.ler_ficha(ficha("Teste"), "t.md")) == "ileso", "sem dano: ileso")
    lista = ("# Ficha — Lista\n\n- Clã: Toreador\n\n## Atributos\n- Físicos (3): Força 1 · Destreza 2 · Vigor 3\n"
             "- Sociais (7): Carisma 4 · Manipulação 3 · Aparência 3\n- Mentais (5): Percepção 2 · Inteligência 2 · "
             "Raciocínio 3\n\n## Vitalidade\nEscoriado [/] · Machucado -1 [X] · Ferido -1 [ ] · Ferido gravemente -2 [ ]"
             " · Espancado -2 [ ] · Aleijado -5 [ ] · Incapacitado [ ]\n")
    g = sistema.ler_ficha(lista, "lista.md")
    at = {i["nome"]: i["valor"] for gr in g["atributos"] for i in gr["itens"]}
    check(at.get("Vigor") == 3 and at.get("Carisma") == 4 and sistema.estado_ferimento(g) == "Machucado -1",
          "o formato do assistente (Atributos em lista, Vitalidade numa linha) também é lido",
          (at, sistema.estado_ferimento(g)))


def conferir_ficha_criada(f):
    """Uma ficha sorteada no criar-ficha.html: devolve a lista do que está fora das regras de criação (p. 102-109)."""
    p = []
    at = [i for g in f["atributos"] for i in g["itens"]]
    cab = dict(f["cabecalho"])
    nosferatu = cab.get("Clã", "").startswith("Nosferatu")
    if len(at) != 9 or any(not (0 if nosferatu and i["nome"] == "Aparência" else 1) <= i["valor"] <= 5 for i in at):
        p.append(f"Atributos {[(i['nome'], i['valor']) for i in at]}")
    hab = [i for g in f["habilidades"] for i in g["itens"]]
    if not hab or any(not 0 <= i["valor"] <= 5 for i in hab):
        p.append("Habilidades fora de 0-5")
    if not cab.get("Clã"):
        p.append("sem clã")
    if not 1 <= (f["humanidade"] or 0) <= 10:
        p.append(f"Humanidade {f['humanidade']}")
    if not 1 <= (f["fdv"]["perm"] or 0) <= 10 or f["fdv"]["atual"] != f["fdv"]["perm"]:
        p.append(f"Força de Vontade {f['fdv']}")
    if not f["sangue"].get("max") or not 0 <= (f["sangue"].get("atual") or 0) <= f["sangue"]["max"]:
        p.append(f"Pontos de Sangue {f['sangue']}")
    if len(f["vitalidade"]) != 7 or any(v["dano"] for v in f["vitalidade"]):
        p.append("Vitalidade: 7 níveis, sem dano")
    return p


# ---- evolução (evolucao.js): personagens inventados
def _evolucao(cla, disciplinas, xp):
    return (f"# Ficha — Teste\n\n- Clã: {cla}  - Geração: 12ª\n\n## Vantagens\n- Disciplinas: {disciplinas}\n\n"
            f"## Experiência\n- Total ganho: {xp}   Disponível: {xp}\n")


FICHAS_EVOLUCAO = [_evolucao("Tzimisce", "Auspícios 1 · Vicissitude 2", 9), _evolucao("Caitiff", "Quietus 1 (Silêncio Mortal)", 10),
                   _evolucao("Malkaviano", "Demência 2 · Potência 1", 7),
                   _evolucao("Brujah", "Rapidez 1, Potência 2 (forte, sempre), Presença 1", 0)]


def conferir_evolucao(fichas, check):
    def no(i, disciplina, nivel):
        for g in fichas[i]["ramos"]:
            for r in g["ramos"]:
                if r["nome"] == disciplina:
                    return r["nos"][nivel - 1]
        return {}
    a = no(0, "Auspícios", 1), no(0, "Auspícios", 2), no(0, "Vicissitude", 3), no(0, "Animalismo", 1), no(0, "Auspícios", 4)
    check([x.get("estado") for x in a] == ["tem", "pode", "falta", "falta", "falta"], "o que já tem, o que pode e o que falta", a)
    check(a[1]["custo"] == "5 XP" and "faltam 1." in a[2]["requisito"], "Disciplina do clã: nível atual × 5, com o que falta", a[2])
    check("faltam 1." in a[3]["requisito"] and "professor" in a[3]["requisito"], "Disciplina nova: 10 e um professor", a[3])
    check("soma" not in a[4]["requisito"] and "30" in a[4]["requisito"], "o total até um nível distante (5 + 10 + 15)", a[4])
    check(no(1, "Quietus", 2).get("custo") == "6 XP" and no(1, "Quietus", 2).get("estado") == "pode", "Caitiff: nível atual × 6", no(1, "Quietus", 2))
    check(fichas[2]["eu"]["item"] == "malk" and no(2, "Potência", 2).get("custo") == "7 XP", "Disciplina de fora do clã: nível atual × 7")
    check(fichas[3]["eu"]["tem"] == {"Rapidez": 1, "Potência": 2, "Presença": 1}, "Disciplinas separadas por vírgula também são lidas", fichas[3]["eu"])
    import json
    import pathlib
    import re
    ferr = pathlib.Path(__file__).resolve().parent.parent / "ferramentas"
    criar = {m[0]: (m[1], re.findall(r"'([^']+)'", m[2])) for m in re.findall(
        r"\{id:'(\w+)',n:'([^']+)'.*?,d:\[([^\]]*)\]", (ferr / "criar-ficha.html").read_text(encoding="utf-8"))}
    evo = {m[0]: (m[1], json.loads(m[2])) for m in re.findall(
        r'\{ id: "(\w+)", nome: "([^"]+)".*?trilhas: (\[[^\]]*\])', (ferr / "evolucao.js").read_text(encoding="utf-8"))}
    check(len(criar) == 14 and criar == evo, "os clãs do catálogo são os mesmos da criação de ficha", set(criar) ^ set(evo))
