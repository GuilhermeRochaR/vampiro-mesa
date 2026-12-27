#!/usr/bin/env python3
"""
Gravação à prova de queda de energia.

- gravar(caminho, conteudo): escreve numa cópia ao lado, força a ida para o disco e só então troca pelo arquivo
  verdadeiro. Se a luz cair no meio, fica o arquivo antigo inteiro (nunca um arquivo pela metade).
- apagar(caminho): apaga um arquivo que talvez não exista; se outro programa o estiver lendo, espera e tenta de novo.
- anexar_linha(caminho, linha): acrescenta uma linha a um .jsonl; se a última linha ficou cortada por uma queda,
  começa numa linha nova (a cortada é ignorada na leitura, e a nova não gruda nela).
- copia_de_seguranca(): guarda campanha/*.md, *.json e personagens/*.md em campanha/.seguranca/ (o Narrador edita
  esses arquivos direto, então a mesa guarda a última versão boa de cada um depois de cada resposta).
- reparar(): ao abrir a mesa, um arquivo que ficou vazio ou com bytes zerados (sinal de queda de energia no meio
  da gravação) volta da cópia de segurança.
"""
import os
import pathlib
import shutil
import time

AQUI = pathlib.Path(__file__).resolve().parent
RAIZ = pathlib.Path(os.environ.get("MESA_DADOS") or AQUI.parent)   # dados da mesa (MESA_DADOS: perfil do menu)
CAMPANHA = RAIZ / "campanha"
PERSONAGENS = RAIZ / "personagens"
PASTA_SEGURANCA = ".seguranca"
EXTENSOES = {".md", ".json"}


def gravar(caminho, conteudo):
    """Grava texto (UTF-8) ou bytes sem nunca deixar o arquivo pela metade."""
    caminho = pathlib.Path(caminho)
    dados = conteudo.encode("utf-8") if isinstance(conteudo, str) else conteudo
    tmp = caminho.with_name(caminho.name + ".gravando")
    with open(tmp, "wb") as f:
        f.write(dados)
        f.flush()
        try:
            os.fsync(f.fileno())
        except OSError:
            pass
    for tentativa in range(40):
        try:
            os.replace(tmp, caminho)
            return
        except PermissionError:
            # Windows: outro programa (a interface, o antivírus) está lendo o arquivo neste instante
            if tentativa == 39:
                raise
            time.sleep(0.05)


def apagar(caminho):
    """Apaga o arquivo, se existir. No Windows, um arquivo que está sendo lido (a cópia de segurança, o antivírus)
    não pode ser apagado naquele instante: tenta de novo por até 2 segundos."""
    for tentativa in range(40):
        try:
            pathlib.Path(caminho).unlink(missing_ok=True)
            return
        except PermissionError:
            if tentativa == 39:
                raise
            time.sleep(0.05)


def anexar_linha(caminho, linha):
    caminho = pathlib.Path(caminho)
    prefixo = ""
    try:
        with open(caminho, "rb") as f:
            f.seek(0, os.SEEK_END)
            if f.tell():
                f.seek(-1, os.SEEK_END)
                if f.read(1) != b"\n":
                    prefixo = "\n"          # a última linha foi cortada: não gruda nela
    except OSError:
        pass
    with open(caminho, "a", encoding="utf-8") as f:
        f.write(prefixo + linha.rstrip("\n") + "\n")
        f.flush()
        try:
            os.fsync(f.fileno())
        except OSError:
            pass


def _estragado(arq):
    """Vazio, ou com um bloco de bytes zerados: o que o Windows deixa quando a luz cai no meio da gravação."""
    try:
        dados = arq.read_bytes()
    except OSError:
        return False
    return not dados.strip() or b"\x00\x00\x00\x00" in dados


def _vigiados():
    for pasta, rel in ((CAMPANHA, ""), (PERSONAGENS, "personagens")):
        if not pasta.is_dir():
            continue
        for arq in pasta.iterdir():
            if arq.is_file() and arq.suffix.lower() in EXTENSOES and not arq.name.endswith(".gravando"):
                yield arq, (pathlib.Path(rel) / arq.name if rel else pathlib.Path(arq.name))


def copia_de_seguranca():
    """Guarda a versão atual de cada arquivo da campanha e das fichas, se ela estiver boa."""
    destino = CAMPANHA / PASTA_SEGURANCA
    for arq, rel in _vigiados():
        if _estragado(arq):
            continue
        alvo = destino / rel
        try:
            if alvo.exists() and alvo.stat().st_size == arq.stat().st_size and alvo.read_bytes() == arq.read_bytes():
                continue
            alvo.parent.mkdir(parents=True, exist_ok=True)
            gravar(alvo, arq.read_bytes())
        except OSError:
            pass


def reparar():
    """Devolve da cópia de segurança os arquivos estragados. Devolve a lista do que foi reparado."""
    origem = CAMPANHA / PASTA_SEGURANCA
    reparados = []
    for arq, rel in _vigiados():
        boa = origem / rel
        if _estragado(arq) and boa.is_file() and not _estragado(boa):
            try:
                shutil.copyfile(boa, arq)
                reparados.append(str(rel))
            except OSError:
                pass
    for sobra in list(CAMPANHA.glob("*.gravando")) + list(PERSONAGENS.glob("*.gravando")):
        try:
            sobra.unlink()                  # gravação que a queda interrompeu: o arquivo verdadeiro está intacto
        except OSError:
            pass
    return reparados


if __name__ == "__main__":
    print("Reparados:", reparar() or "nada")
