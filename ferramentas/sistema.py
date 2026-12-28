#!/usr/bin/env python3
"""
O que esta mesa tem de próprio do SISTEMA DE JOGO: Vampiro: A Máscara (3ª edição).

As mesas de Vampiro, Lobisomem e Chamado de Cthulhu usam o mesmo MOTOR (interface, modo grupo, voz, trilha,
notas, itens, combate, atualização, testes). Tudo o que muda de um jogo para outro fica em poucos arquivos:
  ferramentas/sistema.py      este: nomes, textos, leitura da ficha, climas da trilha, prompts de criação
  ferramentas/sistema.js      ficha no painel, resumo no celular e o desenho dos dados na interface
  ferramentas/sistema.css     cores e fontes da interface
  ferramentas/glossario.js    explicações ao passar o mouse
  ferramentas/rolar.py        os dados do sistema
  ferramentas/criar-ficha.html, personagens/ficha-modelo.md, regras/, modelos/, CLAUDE.md, testes/sistema_teste.py
O resto é igual nas três mesas (veja sincronizar_motor.py na pasta RPG).
"""
import pathlib
import re
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ficha_md  # noqa: E402  trocas exatas na ficha

ID = "vampiro"
NOME = "Vampiro: A Máscara"
NOME_COMPLETO = "Vampiro: A Máscara (3ª edição)"
MESA = "Mesa de Vampiro"
TITULO = "VAMPIRO"                       # topo da interface
REPO = "vampiro-mesa"                    # nome do repositório (User-Agent das consultas ao GitHub)
PORTA = 8765                             # porta da interface (cada sistema tem a sua: dá para abrir duas mesas)

# estado-atual.md: o campo de tempo da cena ("Noite no jogo") e como ele aparece no painel
CAMPO_TEMPO = "Noite no jogo"
ROTULO_TEMPO = "Noite"
CAMPOS_CENA = ("Sessão atual", CAMPO_TEMPO, "Local", "Voz", "Trilha sonora")

# o que aparece ao lado do nome do personagem nas listas de fichas
CAMPO_DESTAQUE = "Clã"

# um personagem por jogador em cada crônica: outro só depois que o atual sai de jogo de vez
FIM_PERSONAGEM = "Morte Final"
MORTE = re.compile(r"^[\s\-*]*Situa[çc][ãa]o\s*:\s*\**\s*(morto|morta|morte final|destru[íi]d[oa])", re.I | re.M)

# o que o jogador marca junto com a ação (caixinhas ⚡ e 🎯), escrito para o Narrador
OPCAO_1_SIM = "gasta 1 Força de Vontade"
OPCAO_1_NAO = "sem Força de Vontade"
OPCAO_2_SIM = "usa a especialização, se a ficha tiver uma que sirva"

# senha do modo grupo: duas palavras do clima do jogo + número
PALAVRAS_SENHA = ["noite", "sangue", "presa", "lua", "cripta", "corvo", "rosa", "vela", "sombra", "elisio",
                  "ponte", "neblina"]

# ilustrações
ESTILO_IMAGEM = ("black and white pen and ink illustration, 1990s gothic-punk horror roleplaying game book art, "
                 "heavy crosshatching, stark high contrast, grainy, dramatic shadows, monochrome, no text, no letters")
GENERO_DESENHO = "ilustração de livro de RPG gótico"
TOM_IMAGEM = "pb"   # ilustrações na tela: "pb" (preto e branco), "sepia" (gravura antiga) ou "cor" (como vieram)

# microfone (Whisper): termos do jogo para ele acertar a grafia
VOCABULARIO = ("Vampiro: A Máscara, Narrador, Nosferatu, Camarilla, Membros, Força de Vontade, "
               "Pontos de Sangue, Ofuscação, Animalismo, Sabá, Anarquistas, Príncipe, Senhor, Cria, Besta, Frenesi.")

# trilha sonora: climas (uma pasta cada em ferramentas/trilha/) e a reserva de quem estiver vazio
CLIMAS = ("calmo", "misterio", "tensao", "medo", "combate", "triste", "natureza", "cidade", "sagrado", "elisio",
          "cacada", "frenesi", "boate", "refugio")
RESERVA_TRILHA = {"combate": "medo", "medo": "tensao", "tensao": "misterio", "elisio": "misterio",
                  "sagrado": "triste", "cidade": "calmo", "natureza": "calmo", "cacada": "tensao",
                  "frenesi": "combate", "boate": "cidade", "refugio": "calmo"}
CLIMA_INICIAL = "misterio"

# criação de personagem conversando com o Narrador
ESTILOS_CRIACAO = {
    "rapido": ("RÁPIDO, por perguntas, como nos RPGs de computador antigos que montam o personagem a partir de dilemas "
               "(estilo dos primeiros Elder Scrolls): faça de 8 a 10 perguntas curtas e situacionais, UMA por vez, cada uma "
               "com 3 ou 4 respostas numeradas (e a opção de responder com as próprias palavras). Das respostas, deduza o "
               "conceito, o clã, a Natureza e o Comportamento e a distribuição dos pontos. No fim mostre a ficha proposta, "
               "explique em poucas linhas por que cada escolha saiu assim e pergunte se o jogador quer trocar algo "
               "(clã, Disciplinas, qualquer coisa) antes de salvar."),
    "detalhado": ("DETALHADO, passo a passo (p. 102-109): conceito; clã; Natureza e Comportamento; Atributos 7/5/3; "
                  "Habilidades 13/9/5 (máx. 3); Disciplinas 3, Antecedentes 5, Virtudes 7; Humanidade e Força de Vontade; "
                  "15 pontos de bônus. Em cada passo, ofereça várias opções com uma frase sobre cada uma, explique as "
                  "regras em palavras simples e deixe o jogador decidir. Um passo por mensagem."),
}
CRIACAO_REGRAS = ("a ficha de Vampiro: A Máscara 3ª edição, pelas regras de criação do livro (p. 102-109; resumo "
                  "em regras/resumo.md, regras em regras/livro.txt; Disciplinas de cada clã no capítulo dois)")
CRIACAO_CRONICA = "cidade, época, seita e tom"
CRIACAO_LIVRE = "QUALQUER clã, linhagem, seita, Natureza, Disciplina ou Antecedente"

# textos da página (interface.html: %%CHAVE%%)
TEXTOS = {
    "MESA": MESA,
    "TITULO": TITULO,
    "COR_TEMA": "#151213",
    "FONTES": "https://fonts.googleapis.com/css2?family=Cinzel:wght@500;700&family=EB+Garamond:ital,wght@0,400;0,600;1,400&display=swap",
    "OPC1_DICA": "Se a ação pedir um teste, você gasta 1 ponto de Força de Vontade: +1 sucesso garantido (p. 137). "
                 "Assim o Narrador não precisa perguntar.",
    "OPC1_ROTULO": "⚡ Gasto Força de Vontade",
    "OPC1_CURTO": "⚡ FdV",
    "OPC1_TITULO": "gasta Força de Vontade se rolar",
    "OPC1_ICONE": "⚡",
    "OPC2_DICA": "Se a ação pedir um teste e uma especialização da sua ficha servir, os 10 rolam de novo (p. 117).",
    "OPC2_ROTULO": "🎯 Minha especialização vale",
    "OPC2_CURTO": "🎯 especialização",
    "OPC2_TITULO": "especialização vale",
    "OPC2_ICONE": "🎯",
    "OPC2_LONGO": "aqui",
    "ESCOLHA_LIVRE": "qualquer clã ou seita",
    "ESCOLHA_LIVRE_LONGA": "qualquer clã, seita ou Natureza do livro vale",
    "ETAPAS_CRIACAO": "conceito, clã, Atributos, Habilidades, Disciplinas…",
    "EXEMPLO_IDEIA": "Ex.: uma enfermeira que foi Abraçada por um Ventrue; quero ser Brujah; um músico anarquista…",
    "ILUSTRA_CLIMA": "no clima dos livros de Vampiro dos anos 90",
    "DUVIDA_EXEMPLO": "o que faz uma Disciplina, quanto custa subir algo com experiência",
    "FIM_PERSONAGEM": FIM_PERSONAGEM,
}


# ================================================================ leitura da ficha (personagens/*.md)

def numero(txt):
    m = re.match(r"\s*(\d+)", txt or "")
    return int(m.group(1)) if m else None


def linhas_tabela(bloco):
    linhas = []
    for l in bloco.splitlines():
        l = l.strip()
        if not l.startswith("|"):
            continue
        celulas = [c.strip() for c in l.strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c) or c == "" for c in celulas):
            continue
        linhas.append(celulas)
    return linhas


def tabela_em_pares(bloco):
    """Tabela | nome | valor | nome | valor | ... -> grupos [{grupo, itens:[{nome, valor, nota}]}]."""
    linhas = linhas_tabela(bloco)
    if not linhas:
        return []
    cab = linhas[0]
    grupos = [{"grupo": cab[i], "itens": []} for i in range(0, len(cab), 2)]
    for l in linhas[1:]:
        for g, i in enumerate(range(0, len(l) - 1, 2)):
            if g < len(grupos) and l[i]:
                v = l[i + 1]
                nota = re.sub(r"^\s*\d+\s*", "", v).strip(" ()")
                grupos[g]["itens"].append({"nome": l[i], "valor": numero(v) or 0, "nota": nota})
    return grupos


GRUPOS_FICHA = {
    "Físicos": ["Força", "Destreza", "Vigor"],
    "Sociais": ["Carisma", "Manipulação", "Aparência"],
    "Mentais": ["Percepção", "Inteligência", "Raciocínio"],
    "Talentos": ["Prontidão", "Esportes", "Briga", "Esquiva", "Empatia", "Expressão", "Intimidação",
                 "Liderança", "Manha", "Lábia"],
    "Perícias": ["Empatia c/ Animais", "Ofícios", "Condução", "Etiqueta", "Armas de Fogo", "Armas Brancas",
                 "Performance", "Segurança", "Furtividade", "Sobrevivência"],
    "Conhecimentos": ["Acadêmicos", "Computador", "Finanças", "Investigação", "Direito", "Linguística",
                      "Medicina", "Ocultismo", "Política", "Ciência"],
}
VITALIDADE_PADRAO = [("Escoriado", "0"), ("Machucado", "-1"), ("Ferido", "-1"), ("Ferido gravemente", "-2"),
                     ("Espancado", "-2"), ("Aleijado", "-5"), ("Incapacitado", "—")]


def grupos_em_lista(bloco):
    """Formato do assistente de criação: "- Físicos (3): Força 1 · Destreza 2 · Vigor 3".
    Completa com zero as Características que a linha não cita (a lista só traz as que têm pontos)."""
    grupos = []
    for l in bloco.splitlines():
        m = re.match(r"\s*-\s*([^:(]+?)\s*(?:\([^)]*\))?\s*:\s*(.*)$", l)
        if not m:
            continue
        nome_g, itens = m.group(1).strip(), {}
        for parte in re.split(r"\s*[·;,]\s*", m.group(2)):
            mi = re.match(r"(.+?)\s+(\d+)\s*(?:\((.*)\))?$", parte.strip())
            if mi:
                itens[mi.group(1).strip()] = (int(mi.group(2)), (mi.group(3) or "").strip())
        ordem = GRUPOS_FICHA.get(nome_g, [])
        nomes = ordem + [n for n in itens if n not in ordem]
        grupos.append({"grupo": nome_g, "itens": [{"nome": n, "valor": itens.get(n, (0, ""))[0],
                                                   "nota": itens.get(n, (0, ""))[1]} for n in nomes]})
    return grupos


def ler_vitalidade(bloco):
    """Tabela | Nível | Penalidade | Dano | ou a linha "Escoriado [ ] · Machucado -1 [/] · ..."."""
    vit = []
    for l in linhas_tabela(bloco)[1:]:
        if len(l) >= 3:
            vit.append({"nivel": l[0], "pen": l[1], "dano": l[2].strip("[] ")})
    if vit:
        return vit
    for nivel, pen, marca in re.findall(r"([A-Za-zÀ-ú][A-Za-zÀ-ú ]*?)\s*(-\d+|—)?\s*\[([^\]]*)\]", bloco):
        padrao = dict(VITALIDADE_PADRAO).get(nivel.strip(), "0")
        vit.append({"nivel": nivel.strip(), "pen": pen or padrao, "dano": marca.strip()})
    return vit


def separar(md):
    """(topo, {título da seção: corpo}) de uma ficha em Markdown."""
    secoes = {}
    partes = re.split(r"^## +", md, flags=re.M)
    for p in partes[1:]:
        titulo, _, corpo = p.partition("\n")
        secoes[titulo.strip()] = corpo
    return partes[0], secoes


def cabecalho(topo):
    """As linhas "- Chave: valor   - Chave: valor" do topo da ficha, em pares [chave, valor]."""
    cab = []
    for l in topo.splitlines():
        if l.startswith("- "):
            for item in re.split(r"\s{2,}-\s+|\s+-\s+(?=[A-ZÀ-Ú][^:]{0,25}:)", l[2:]):
                k, _, v = item.partition(":")
                if k.strip():
                    cab.append([k.strip(), v.strip()])
    return cab


def ler_ficha(md, arquivo=""):
    """Ficha em Markdown -> dados para o painel (sistema.js desenha). Sempre com "nome" e "cabecalho"."""
    topo, secoes = separar(md)

    def secao(prefixo):
        for t, c in secoes.items():
            if t.lower().startswith(prefixo.lower()):
                return c
        return ""

    nome = re.search(r"^#\s*(?:Ficha\s*[—-]\s*)?(.+)$", topo, re.M)
    trac = secao("Traços")
    hum = re.search(r"Humanidade:\s*(\d+)", trac)
    fdv = re.search(r"Força de Vontade permanente:\s*(\d+)\s*atual:\s*(\d+)", trac)
    sang = re.search(r"Pontos de Sangue:\s*atual\s*(\d+|_+)\s*/\s*máx\.?\s*(\d+)", trac)
    turno = re.search(r"gasto por turno:\s*(\d+)", trac)

    vant = []
    for l in secao("Vantagens").splitlines():
        if l.startswith("- "):
            m = re.match(r"([^:(]+)(\([^)]*\))?\s*:\s*(.*)", l[2:])   # dois-pontos fora dos parênteses
            if m:
                vant.append([m.group(1).strip(), m.group(3).strip()])

    xp = secao("Experiência")
    total = re.search(r"Total ganho:\s*(\d+)", xp)
    disp = re.search(r"Disponível:\s*(\d+)", xp)

    hab = secao("Habilidades")
    esp = re.search(r"Especializações[^:]*:\s*(.*)", hab)

    extras = {}
    for t in ("Qualidades", "Fraqueza", "Perturbações", "Notas"):
        c = secao(t).strip()
        if c:
            extras[t.split(" (")[0]] = c

    return {
        "arquivo": arquivo,
        "nome": nome.group(1).strip() if nome else arquivo.rsplit(".", 1)[0],
        "cabecalho": cabecalho(topo),
        "atributos": tabela_em_pares(secao("Atributos")) or grupos_em_lista(secao("Atributos")),
        "habilidades": tabela_em_pares(hab) or grupos_em_lista(hab),
        "especializacoes": esp.group(1).strip() if esp else "",
        "vantagens": vant,
        "humanidade": int(hum.group(1)) if hum else None,
        "fdv": {"perm": int(fdv.group(1)), "atual": int(fdv.group(2))} if fdv else None,
        "sangue": {"atual": numero(sang.group(1)) or 0, "max": int(sang.group(2)),
                   "turno": int(turno.group(1)) if turno else 1} if sang else None,
        "vitalidade": ler_vitalidade(secao("Vitalidade")),
        "xp": {"total": int(total.group(1)) if total else 0, "disp": int(disp.group(1)) if disp else 0},
        "extras": extras,
    }


# ------------------------------------------------ upar pela árvore (evoluir.py): gastar experiência (p. 141-143)
# Regras: custo pelo nível atual; no máximo +1 por Característica por história; Disciplina ou Habilidade que o
# personagem não tem pede alguém que ensine ou estudo (o Narrador libera com evoluir.py mestre).

EVOLUIR_MODO = "livre"
EVOLUIR_SECOES = ("Atributos", "Habilidades", "Vantagens", "Traços", "Experiência")      # só elas mudam


def cla_de(nome, clas):
    n = ficha_md.norm(nome)
    n = n[:-1] if n.endswith("s") else n
    if not n:
        return ""
    if n.startswith("set") or "setita" in n:
        return "set"
    curto = {i: re.sub("s$", "", ficha_md.norm(c[0])) for i, c in clas.items()}
    return next((i for i, c in curto.items() if c == n), "") or next((i for i, c in curto.items() if n.startswith(c)), "")


def disciplinas_da_ficha(f, dados):
    """{Disciplina: (nome como está na ficha, nível)}"""
    linha = next((v for k, v in f["vantagens"] if k.startswith("Disciplinas")), "")
    tem = {}
    for nome, n in re.findall(r"([^\d,;·]+?)\s*(\d+)", re.sub(r"\([^)]*\)", "", linha)):
        d = next((d for d in dados["disciplinas"] if ficha_md.norm(d) == ficha_md.norm(nome)), "")
        if d:
            tem[d] = (nome.strip(), int(n))
    return tem


def evoluir(md, escolhas, extras, ctx):
    """Aplica as compras na ordem. Devolve (ficha nova, resumo, o que conta para o limite da história)."""
    dados, mestres = ctx["dados"], {ficha_md.norm(m) for m in ctx["mestres"]}
    feitos, resumo, hoje = dict(ctx["feitos"]), [], time.strftime("%d/%m/%Y")
    novos = []
    if not escolhas:
        raise ValueError("Nada foi escolhido.")
    for e in escolhas:
        chave = str(e.get("k") or "")
        tipo, _, nome = chave.partition("|")
        f = ler_ficha(md)
        cla = cla_de(dict(f["cabecalho"]).get("Clã", ""), dados["clas"])
        if feitos.get(chave):
            raise ValueError(f"{nome} já subiu nesta história: só um ponto por história em cada Característica (p. 141).")
        professor = False
        if tipo == "d":
            if nome not in dados["disciplinas"]:
                raise ValueError("Disciplina desconhecida.")
            tem = disciplinas_da_ficha(f, dados)
            na_ficha, de = tem.get(nome, (nome, 0))
            fator = 6 if cla == "cait" else 5 if cla and nome in dados["clas"][cla][1] else 7
            maximo, custo, professor = 5, de * fator if de else 10, not de
        elif tipo in ("a", "h"):
            grupos = f["atributos"] if tipo == "a" else f["habilidades"]
            achado = [(g["grupo"], i["valor"]) for g in grupos for i in g["itens"] if i["nome"] == nome]
            if len(achado) != 1:
                raise ValueError(f"Não achei {nome or 'isso'} na ficha.")
            grupo, de = achado[0]
            maximo, na_ficha = 5, nome
            custo, professor = (de * 4, False) if tipo == "a" else (de * 2 if de else 3, not de)
            if tipo == "a" and (nome == "Aparência" and cla == "nosf" or not de):
                raise ValueError(f"{nome} não sobe com experiência neste personagem.")
        elif tipo == "v":
            linha = next((v for k, v in f["vantagens"] if k.startswith("Virtudes")), "")
            m = re.search(rf"(?:^|[·;,])\s*{re.escape(nome)}\s+(\d+)", linha) if nome in VIRTUDES else None
            if not m:
                raise ValueError(f"Não achei {nome or 'isso'} na ficha.")
            de, maximo, na_ficha = int(m.group(1)), 5, nome
            custo = de * 2
        elif chave in ("t|Humanidade", "t|Força de Vontade"):
            de = f["humanidade"] if nome == "Humanidade" else (f["fdv"] or {}).get("perm")
            if not de:
                raise ValueError(f"Não achei {nome} na ficha.")
            maximo, custo = 10, de * (2 if nome == "Humanidade" else 1)
        else:
            raise ValueError("Escolha desconhecida.")
        if de >= maximo:
            raise ValueError(f"{nome} já está no máximo.")
        if professor and ficha_md.norm(nome) not in mestres:
            raise ValueError(f"{nome} é novidade para o personagem: precisa de quem ensine ou de estudo (p. 142). "
                             "Procure isso na história; o Narrador libera.")
        md = ficha_md.gastar(md, custo, f"{nome} {de} para {de + 1} (-{custo})", hoje)
        if tipo == "d":
            poder = (dados["disciplinas"][nome] + [""] * 5)[de]
            if de:
                md = ficha_md.subir_caracteristica(md, "Vantagens", na_ficha, de, de + 1)
                if poder:                       # "Ofuscação 3 (Manto das Sombras, ...)": o poder novo entra na lista
                    md = re.sub(rf"^(- Disciplinas.*[:·;,]\s*{re.escape(na_ficha)} {de + 1} \([^)\n]+)\)", lambda m: f"{m.group(1)}, {poder})",
                                md, count=1, flags=re.M)
            else:
                md = ficha_md.incluir_na_lista(md, "Vantagens", "Disciplinas", f"{nome} 1")
            frase = f"{nome} {de + 1}" + (f" ({poder})" if poder else "")
        elif tipo == "t":
            md = ficha_md.trocar(md, ficha_md.secao(md, "Traços"),
                                 r"Humanidade:[ \t]*(\d+)" if nome == "Humanidade" else r"Força de Vontade permanente:[ \t]*(\d+)",
                                 de + 1, nome)
            frase = f"{nome} {de + 1}"
        else:
            titulo = {"a": "Atributos", "h": "Habilidades", "v": "Vantagens"}[tipo]
            try:
                md = ficha_md.subir_caracteristica(md, titulo, nome, de, de + 1)
            except ValueError:
                if tipo != "h" or de:
                    raise
                md = ficha_md.incluir_na_lista(md, titulo, grupo, f"{nome} 1")      # a lista não mostra as zeradas
            frase = f"{nome} {de + 1}" + (" (nível 4: escolha uma Especialização com o Narrador)" if de == 3 and tipo in "ah" else "")
        feitos[chave] = 1
        novos.append(chave)
        resumo.append(f"{frase} por {custo} de experiência")
    return md, resumo, novos


VIRTUDES = ("Consciência", "Convicção", "Autocontrole", "Instinto", "Coragem")


def estado_ferimento(ficha):
    """Como o personagem está, em poucas palavras, para o painel de combate ("" se a ficha não diz)."""
    vit = (ficha or {}).get("vitalidade")
    if not vit:
        return ""
    marcados = [v for v in vit if (v.get("dano") or "").strip()]
    if not marcados:
        return "ileso"
    v = marcados[-1]
    pen = (v.get("pen") or "").strip()
    return v["nivel"] + (f" {pen}" if pen and pen not in ("0", "—") else "")
