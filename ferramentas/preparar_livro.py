#!/usr/bin/env python3
"""
Gera regras/livro.txt a partir de regras/livro.pdf, com um marcador "=== PÁGINA N ===" por página,
para o Narrador poder procurar regras com grep.

Com o PyMuPDF instalado (pymupdf), lê o PDF em blocos: põe as colunas na ordem de leitura, junta cada
parágrafo numa linha só (desfazendo as palavras partidas no fim da linha) e tira o que se repete em quase
todas as páginas (cabeçalhos, rodapés, marcas d'água). Sem ele, usa o pypdf (texto cru).

Num livro escaneado (OCR), o texto sai com erros e as tabelas desalinhadas: se houver um livro.txt já
corrigido por quem montou a mesa, prefira ele (é só copiar para regras/).

Uso:
  py -3.12 ferramentas/preparar_livro.py            # só gera se o livro.txt ainda não existir
  py -3.12 ferramentas/preparar_livro.py --forcar   # gera de novo por cima
"""
import collections
import pathlib
import re
import sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent
PDF = RAIZ / "regras" / "livro.pdf"
TXT = RAIZ / "regras" / "livro.txt"


def limpar(linha):
    return linha.replace("\x00", "").replace("­", "").strip()


def chave(linha):
    """Forma comparável de uma linha (sem números, espaços e caixa), para achar o que se repete."""
    return re.sub(r"[\d\s]+", "", linha.lower())


def juntar(linhas):
    """Linhas de um bloco -> um parágrafo, desfazendo a hifenização do fim da linha."""
    texto = ""
    for l in linhas:
        if not l:
            continue
        if texto.endswith("-") and l[:1].islower():
            texto = texto[:-1] + l
        elif texto:
            texto += " " + l
        else:
            texto = l
    return re.sub(r"\s{2,}", " ", texto).strip()


def com_pymupdf():
    import pymupdf
    doc = pymupdf.open(str(PDF))
    paginas = []
    for pag in doc:
        largura, altura = pag.rect.width, pag.rect.height
        blocos = []
        for b in pag.get_text("dict")["blocks"]:
            if b.get("type") != 0:
                continue
            linhas = [limpar("".join(s["text"] for s in l["spans"])) for l in b["lines"]]
            linhas = [l for l in linhas if l]
            if linhas:
                x0, y0, x1, y1 = b["bbox"]
                # número sozinho só é número de página no alto ou no pé da página; no meio, é célula de tabela
                margem = y1 < altura * 0.08 or y0 > altura * 0.9
                blocos.append({"x0": x0, "y0": y0, "larg": x1 - x0, "linhas": linhas, "margem": margem})
        paginas.append((largura, blocos))

    # o que aparece em mais de 30% das páginas é cabeçalho, rodapé ou marca d'água
    conta = collections.Counter()
    for _, blocos in paginas:
        conta.update({chave(l) for b in blocos for l in b["linhas"] if len(chave(l)) >= 4})
    repetidas = {k for k, n in conta.items() if n > max(8, len(paginas) * 0.3)}

    saida = []
    for num, (largura, blocos) in enumerate(paginas, 1):
        def coluna(b):
            if b["larg"] > largura * 0.6:          # bloco que atravessa a página (título, tabela larga)
                return 0
            return 0 if b["x0"] < largura * 0.45 else 1
        blocos.sort(key=lambda b: (coluna(b), round(b["y0"])))
        paragrafos = []
        for b in blocos:
            linhas = [l for l in b["linhas"] if chave(l) not in repetidas
                      and not (b["margem"] and re.fullmatch(r"\d{1,3}", l))]
            p = juntar(linhas)
            if not p:
                continue
            p = re.sub(r"^i (?=[A-ZÀ-Ú])", "• ", p)          # marcador de lista que o PDF guarda como "i"
            if paragrafos and re.search(r"[a-zà-ú]-$", paragrafos[-1]) and p[:1].islower():
                paragrafos[-1] = paragrafos[-1][:-1] + p        # palavra partida entre dois blocos
            elif paragrafos and re.search(r"[a-zà-ú,;]$", paragrafos[-1]) and re.match(r"[a-zà-ú]", p):
                paragrafos[-1] += " " + p                        # frase que continua no bloco seguinte
            else:
                paragrafos.append(p)
        saida.append(f"=== PÁGINA {num} ===\n" + "\n".join(paragrafos) + "\n")
    return saida


def com_pypdf():
    from pypdf import PdfReader
    leitor = PdfReader(str(PDF))
    partes = []
    for i, pagina in enumerate(leitor.pages, 1):
        try:
            texto = pagina.extract_text() or ""
        except Exception:
            texto = ""
        partes.append(f"=== PÁGINA {i} ===\n{texto.strip()}\n")
    return partes


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if TXT.exists() and "--forcar" not in sys.argv:
        print("regras/livro.txt já existe; nada a fazer.")
        return
    if not PDF.exists():
        print("Não achei regras/livro.pdf. Copie o PDF do livro de regras para lá com esse nome.")
        return
    try:
        partes = com_pymupdf()
    except ImportError:
        partes = com_pypdf()
    com_texto = sum(1 for p in partes if len(p.split("\n", 1)[-1].strip()) > 80)
    if com_texto < len(partes) * 0.2:
        # livro escaneado sem camada de texto: um livro.txt vazio faria o Narrador achar que a regra não existe
        print("Este PDF é só imagem (escaneado, sem texto): não dá para tirar o texto dele sem OCR.\n"
              "Se você tiver o livro.txt deste livro, copie para regras/. Sem ele, o Narrador consulta o PDF direto.")
        return
    TXT.write_text("\n".join(partes), encoding="utf-8")
    print(f"regras/livro.txt gerado ({len(partes)} páginas).")


if __name__ == "__main__":
    main()
