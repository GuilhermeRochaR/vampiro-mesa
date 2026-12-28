#!/usr/bin/env python3
"""
Mudanças pequenas e exatas numa ficha em Markdown (upar pela árvore: sistema.evoluir de cada jogo).

Cada função troca só o pedaço pedido e devolve a ficha inteira; o resto fica igual, letra por letra. Se o pedaço não
estiver na ficha do jeito esperado, levanta ValueError com uma frase para o jogador: melhor recusar do que estragar.
"""
import re
import unicodedata


def norm(s):
    s = unicodedata.normalize("NFD", str(s or "").lower())
    return re.sub(r"[^a-z0-9]+", " ", "".join(c for c in s if unicodedata.category(c) != "Mn")).strip()


def recusar(o_que):
    raise ValueError(f"Não achei {o_que} na ficha do jeito esperado: nada foi mudado. Peça ao Narrador para conferir a ficha.")


def secao(md, titulo):
    """(início, fim) do corpo da seção "## titulo..."."""
    m = re.search(r"^##[ \t]+" + re.escape(titulo) + r"[^\n]*\n", md, re.M | re.I)
    if not m:
        recusar(f"a seção {titulo}")
    f = re.search(r"^##[ \t]", md[m.end():], re.M)
    return m.end(), m.end() + f.start() if f else len(md)


def topo(md):
    f = re.search(r"^##[ \t]", md, re.M)
    return 0, f.start() if f else len(md)


def trocar(md, onde, padrao, novo, o_que):
    """Troca o grupo 1 de `padrao` (que tem de aparecer uma vez só) dentro do trecho `onde`."""
    a, b = onde
    achados = list(re.finditer(padrao, md[a:b], re.M | re.I))
    if len(achados) != 1:
        recusar(o_que)
    m = achados[0]
    return md[:a + m.start(1)] + str(novo) + md[a + m.end(1):]


def valor(md, onde, padrao, o_que):
    a, b = onde
    achados = re.findall(padrao, md[a:b], re.M | re.I)
    if len(achados) != 1:
        recusar(o_que)
    return achados[0]


def subir_caracteristica(md, titulo, nome, de, para):
    """Um valor em "| Força | 2 |" (tabela em pares) ou "- Físicos (3): Força 2 · Vigor 3" (lista). Na lista, o que está
    em zero não aparece: entra no fim da linha do grupo (`grupo` = achado por quem chama, em incluir_na_lista)."""
    a, b = secao(md, titulo)
    n = re.escape(nome)
    for padrao in (rf"\|\s*{n}\s*\|\s*({de})(?=\D)", rf"(?:[:·;,]\s*){n}\s+({de})(?=\D|$)"):
        achados = list(re.finditer(padrao, md[a:b], re.M))
        if len(achados) == 1:
            m = achados[0]
            return md[:a + m.start(1)] + str(para) + md[a + m.end(1):]
        if achados:
            break
    recusar(f"{nome} {de}")


def incluir_na_lista(md, titulo, comeco, item):
    """Acrescenta `item` à linha "- comeco...: a · b" da seção; "nenhuma"/vazio dá lugar a ele."""
    a, b = secao(md, titulo)
    achados = list(re.finditer(rf"^-[ \t]*{re.escape(comeco)}[^:(\n]*(?:\([^)\n]*\))?[ \t]*:[ \t]*([^\n]*)$", md[a:b], re.M | re.I))
    if len(achados) != 1:
        recusar(f"a linha {comeco}")
    m = achados[0]
    velho = m.group(1).strip()
    vazio = not velho or re.fullmatch(r"nenhum[a]?( ainda)?\.?|-|—|–", velho, re.I)
    if vazio:
        novo = item if m.group(1)[:1] or md[a + m.start(1) - 1] == " " else " " + item
    else:
        novo = velho + (", " if "·" not in velho and ";" not in velho and "," in velho else " · ") + item
    return md[:a + m.start(1)] + novo + md[a + m.end(1):]


def linha_na_secao(md, titulo, linha):
    """Uma linha nova no fim da seção (antes da linha em branco que a separa da próxima)."""
    a, b = secao(md, titulo)
    corpo = md[a:b]
    fim = len(corpo.rstrip())
    resto = corpo[fim:] if corpo[fim:].startswith("\n") else "\n" + corpo[fim:]
    return md[:a] + (corpo[:fim] + "\n" if fim else "") + linha + resto + md[b:]


def linha_na_tabela(md, titulo, celulas):
    """Uma linha nova no fim da tabela da seção."""
    a, b = secao(md, titulo)
    linhas = list(re.finditer(r"^\|.*\|[ \t]*$", md[a:b], re.M))
    if len(linhas) < 2 or linhas[0].group(0).count("|") != len(celulas) + 1:
        recusar(f"a tabela {titulo}")
    p = a + linhas[-1].end()
    return md[:p] + "\n| " + " | ".join(str(c).replace("|", "/").replace("\n", " ") for c in celulas) + " |" + md[p:]


def gastar(md, custo, motivo, hoje):
    """Tira `custo` da experiência disponível e anota no histórico de gastos (Vampiro e Lobisomem)."""
    onde = secao(md, "Experiência")
    padrao = r"^-[ \t]*Total ganho:[^\n]*?Dispon[íi]vel:[ \t]*(\d+)"
    disp = int(valor(md, onde, padrao, "a experiência disponível"))
    if custo < 0 or disp < custo:
        raise ValueError(f"Falta experiência: isso custa {custo} e você tem {disp}.")
    md = trocar(md, onde, padrao, disp - custo, "a experiência disponível")
    return linha_na_secao(md, "Experiência", f"- Gasto ({hoje}): {motivo}")
