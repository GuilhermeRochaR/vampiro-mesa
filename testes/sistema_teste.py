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


def _ficha_upar(cla, disc, xp, tabela, aparencia=2):
    if tabela:
        at = ("## Atributos (7/5/3)\n| Físicos | | Sociais | | Mentais | |\n|---|---|---|---|---|---|\n| Força | 2 | Carisma | 3 | Percepção | 1 |\n"
              f"| Destreza | 5 | Manipulação | 2 | Inteligência | 4 |\n| Vigor | 1 | Aparência | {aparencia} | Raciocínio | 3 |\n\n"
              "## Habilidades\n| Talentos | | Perícias | | Conhecimentos | |\n|---|---|---|---|---|---|\n"
              "| Briga | 2 | Furtividade | 0 | Ocultismo | 1 |\n| Lábia | 5 | Armas de Fogo | 4 (Pistolas) | Ciência | 0 |\n\n"
              "Especializações (Características 4+): Destreza (Mãos rápidas)\n\n")
    else:
        at = ("## Atributos\n- Físicos (3): Força 1 · Destreza 2 · Vigor 3\n- Sociais (5): Carisma 5 · Manipulação 2 · Aparência "
              f"{aparencia}\n- Mentais (7): Percepção 4 · Inteligência 2 · Raciocínio 4\n\n## Habilidades\n- Talentos (13): Prontidão 3 · Esquiva 4\n"
              "- Perícias (9): nenhuma\n- Conhecimentos (5): Acadêmicos 2\n\nEspecializações: Esquiva (Pular 4 metros)\n\n")
    return (f"# Ficha — Teste Longo\n\n- Jogador: Bia\n- Clã: {cla}  - Geração: 12ª\n\n{at}## Vantagens\n- Disciplinas{disc}\n"
            "- Antecedentes (5): Recursos 2 · Aliados 3\n- Virtudes (7; 1 grátis em cada): Consciência 2 · Autocontrole 4 · Coragem 5\n\n"
            "## Traços derivados\n- Humanidade: 6\n- Força de Vontade permanente: 5   atual: 2\n- Pontos de Sangue: atual 9 / máx. 11   gasto por turno: 1\n\n"
            f"## Experiência\n- Total ganho: {xp + 7}   Disponível: {xp}\n- Sessão 1: +2 (Disponível: 2 na hora)\n- Histórico de gastos:\n\n"
            "## Notas\nForça 1, Destreza 2 e Disponível: 99 citados aqui não são a ficha.\n")


# fichas inventadas (as duas formas que existem: tabela e lista) e o que o Narrador liberou aprender
FICHAS_UPAR = [
    (_ficha_upar("Tzimisce", ": Auspícios 1 · Vicissitude 2", 60, False), ["animalismo", "Dominação", "Briga", "Ocultismo"]),
    (_ficha_upar("Nosferatu", " (3; do clã: Animalismo, Ofuscação, Potência): Ofuscação 3 (Manto das Sombras, Presença Invisível, Máscara das Mil Faces) · Animalismo 1 (Sussurros Selvagens)", 45, True, 0),
     ["Potência", "Taumaturgia"]),
    (_ficha_upar("Caitiff", ": Rapidez 1, Potência 4", 90, True), []),
    (_ficha_upar("Brujah", ": nenhuma", 12, False), ["Presença", "Furtividade"]),
    (_ficha_upar("Ventrue", ":", 200, True), ["Dominação", "Fortitude", "Presença", "Furtividade", "Ciência"])]


# o pedido que os testes da mesa mandam de verdade, e o que tem de aparecer na ficha
PEDIDO_UPAR = {"md": _ficha_upar("Tzimisce", ": Auspícios 1 · Vicissitude 2", 60, False).replace("Teste Longo", "Teste Upar").replace("Jogador: Bia", "Jogador:"),
               "mestres": [("Teste", "Dominação")], "pedido": {"escolhas": [{"k": "d|Auspícios"}, {"k": "d|Dominação"}], "extras": {}},
               "espera": ["Auspícios 2 · Vicissitude 2 · Dominação 1", "Disponível: 45", "- Gasto ("]}


def dar_recurso(md, rnd):
    import re
    return re.sub(r"(Total ganho: \d+   Disponível: )(\d+)", lambda m: m.group(1) + str(int(m.group(2)) + rnd.randint(3, 25)), md, count=1)


def conferir_upado(md, sistema):
    """Depois de cada passo, a ficha continua dentro das regras."""
    f, p = sistema.ler_ficha(md), []
    if any(not 0 <= i["valor"] <= 5 for k in ("atributos", "habilidades") for g in f[k] for i in g["itens"]):
        p.append("Característica fora de 0-5")
    if f["xp"]["disp"] < 0 or not 1 <= f["humanidade"] <= 10 or not 1 <= f["fdv"]["perm"] <= 10 or f["fdv"]["atual"] != 2:
        p.append(f"traços {f['xp']} {f['humanidade']} {f['fdv']}")
    if "Força 1, Destreza 2 e Disponível: 99 citados" not in md or "Recursos 2 · Aliados 3" not in md or "Total ganho" not in md:
        p.append("mexeu no texto solto")
    return p


def conferir_upar(sistema, dados, check):
    """Os números do livro (p. 141-143), um por um."""
    md, _ = FICHAS_UPAR[0]

    def fazer(k, md=md, mestres=(), feitos=None):
        try:
            novo, resumo, _ = sistema.evoluir(md, [{"k": k}], {}, {"mestres": list(mestres), "feitos": feitos or {}, "dados": dados})
            return 60 - sistema.ler_ficha(novo)["xp"]["disp"], novo
        except ValueError as e:
            return str(e), md
    casos = {"d|Auspícios": 5, "d|Vicissitude": 10, "a|Vigor": 12, "a|Força": 4, "h|Prontidão": 6, "h|Esquiva": 8, "v|Consciência": 4, "t|Humanidade": 12, "t|Força de Vontade": 5}
    r = {k: fazer(k)[0] for k in casos}
    check(r == casos, "cada compra custa o que o livro manda", {k: (r[k], casos[k]) for k in casos if r[k] != casos[k]})
    check(fazer("d|Dominação", mestres=["Dominacao"])[0] == 10 and fazer("h|Briga", mestres=["briga"])[0] == 3, "novidade com professor: Disciplina 10, Habilidade 3")
    check("ensine" in str(fazer("d|Dominação")[0]) and "ensine" in str(fazer("h|Briga")[0]), "novidade sem professor: recusada")
    check("história" in str(fazer("a|Força", feitos={"a|Força": 1})[0]), "um ponto por história em cada Característica")
    check("máximo" in str(fazer("a|Carisma")[0]) and "máximo" in str(fazer("v|Coragem")[0]), "ninguém passa de 5")
    check("não sobe" in str(fazer("a|Aparência", FICHAS_UPAR[1][0])[0]), "Nosferatu não compra Aparência (p. 74)")
    check("Animalismo 2 (Sussurros Selvagens, O Chamado)" in fazer("d|Animalismo", FICHAS_UPAR[1][0])[1], "o poder novo aparece ao lado da Disciplina")
    check("- Perícias (9): Furtividade 1" in fazer("h|Furtividade", mestres=["Furtividade"])[1], "Habilidade nova entra na lista do grupo certo")
    check("- Disciplinas: Presença 1" in fazer("d|Presença", FICHAS_UPAR[3][0], ["Presença"])[1], "a primeira Disciplina troca o \"nenhuma\"")
    pobre = md.replace("Disponível: 60", "Disponível: 3")
    check("Falta experiência" in str(fazer("d|Auspícios", pobre)[0]), "sem experiência, nada feito")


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
    check("faltam 1." in a[3]["requisito"] and "ensine" in a[3]["requisito"], "Disciplina nova: 10 e um professor", a[3])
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
