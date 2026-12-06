#!/usr/bin/env python3
"""
Gera regras/livro.txt a partir de regras/livro.pdf, com um marcador "=== PÁGINA N ===" por página,
para o Narrador poder procurar regras com grep.

É uma RESERVA: o texto tirado direto do PDF sai com erros de OCR e tabelas desalinhadas.
O ideal é usar o livro.txt já corrigido de quem montou a mesa (é só copiar para regras/).

Uso:
  py -3.12 ferramentas/preparar_livro.py            # só gera se o livro.txt ainda não existir
  py -3.12 ferramentas/preparar_livro.py --forcar   # gera de novo por cima
"""
import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent
PDF = RAIZ / "regras" / "livro.pdf"
TXT = RAIZ / "regras" / "livro.txt"


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if TXT.exists() and "--forcar" not in sys.argv:
        print("regras/livro.txt já existe; nada a fazer.")
        return
    if not PDF.exists():
        print("Não achei regras/livro.pdf. Copie o seu PDF do Vampiro 3ª edição para lá com esse nome.")
        return
    from pypdf import PdfReader
    leitor = PdfReader(str(PDF))
    partes = []
    for i, pagina in enumerate(leitor.pages, 1):
        try:
            texto = pagina.extract_text() or ""
        except Exception:
            texto = ""
        partes.append(f"=== PÁGINA {i} ===\n{texto.strip()}\n")
    TXT.write_text("\n".join(partes), encoding="utf-8")
    print(f"regras/livro.txt gerado ({len(leitor.pages)} páginas).")


if __name__ == "__main__":
    main()
