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
