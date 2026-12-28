#!/usr/bin/env python3
"""
Narrador FALSO para os testes automáticos: faz o papel do comando `claude` sem gastar nada do seu plano.

Escreve a mesma saída do Claude Code (`-p --output-format stream-json`): uma narração com um trecho
[privado: Bia], uma rolagem de jogador (rolar.py --jogador "Bia") e o painel de combate (combate.py).
O comportamento muda com arquivos na pasta de controle (variável FAKE_DIR):
  erro.txt     o "Claude" falha: escreve o conteúdo em stderr e sai com código 1
  lento.flag   demora 30 s antes de responder (para simular queda de energia no meio da narração)
  tokens.txt   o tamanho da conversa que o "Claude" informa (para a mesa renovar a conversa longa)
  extra.txt    acrescenta o conteúdo no fim da narração (ex.: uma marca [ilustração: ...])
Na criação de personagem conversando (prompt "CRIAÇÃO DE PERSONAGEM"), repete a mensagem do jogador e, com
"APROVO nome=...; jogador=...; arquivo=...", escreve a ficha em personagens/ e responde [ficha pronta: arquivo].
Cada pedido recebido vai para FAKE_DIR/pedidos.log.
"""
import json
import os
import pathlib
import subprocess
import sys
import time

CONTROLE = pathlib.Path(os.environ["FAKE_DIR"])
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import sistema_teste  # noqa: E402  a rolagem de jogador do sistema de jogo


def sair(ev):
    sys.stdout.write(json.dumps(ev, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    time.sleep(0.03)


def ferramenta(ident, comando):
    """Roda o comando de verdade (como o Claude faria pela ferramenta Bash) e devolve o resultado."""
    sair({"type": "assistant", "message": {"id": "m-" + ident, "content": [
        {"type": "tool_use", "id": ident, "name": "Bash", "input": {"command": comando}}]}})
    r = subprocess.run(comando, shell=True, capture_output=True, text=True, encoding="utf-8",
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    sair({"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": ident, "content": r.stdout}]}})


def criacao(pedido):
    """Criação de personagem conversando (janela própria da interface). Responde repetindo a mensagem;
    com "APROVO nome=...; jogador=...; arquivo=..." escreve a ficha em personagens/ e avisa [ficha pronta: ...]."""
    texto = f"Vamos criar o seu personagem. Você disse: {pedido.strip()}\nQual é o conceito?"
    if pedido.startswith("APROVO"):
        campos = dict(c.strip().split("=", 1) for c in pedido[len("APROVO"):].split(";") if "=" in c)
        arq = pathlib.Path("personagens") / campos["arquivo"]
        arq.write_text(sistema_teste.ficha(campos["nome"], campos.get("jogador", "")), encoding="utf-8")
        texto = f"Ficha conferida e salva.\n[ficha pronta: {arq.name}]"
    sair({"type": "assistant", "message": {"id": "c1", "content": [{"type": "text", "text": texto}]}})
    sair({"type": "result", "subtype": "success", "is_error": False, "session_id": "sessao-criacao-falsa"})


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    pedido = sys.stdin.buffer.read().decode("utf-8")
    if "--append-system-prompt-file" in sys.argv:        # as instruções vieram num arquivo (claude.cmd no Windows)
        i = sys.argv.index("--append-system-prompt-file")
        sys.argv[i:i + 2] = ["--append-system-prompt", pathlib.Path(sys.argv[i + 1]).read_text(encoding="utf-8")]
    with (CONTROLE / "pedidos.log").open("a", encoding="utf-8") as f:
        f.write("=== PEDIDO " + " ".join(sys.argv[1:]) + "\n" + pedido + "\n")
    erro = CONTROLE / "erro.txt"
    if erro.exists():
        sys.stderr.write(erro.read_text(encoding="utf-8"))
        sys.exit(1)
    if (CONTROLE / "lento.flag").exists():
        time.sleep(30)
    py = f'"{sys.executable}"'
    sair({"type": "system", "subtype": "init", "session_id": "sessao-falsa"})
    if "CRIAÇÃO DE PERSONAGEM" in " ".join(sys.argv[1:]):
        criacao(pedido)
        return
    sair({"type": "stream_event", "event": {"type": "message_start", "message": {"id": "m1"}}})
    sair({"type": "stream_event", "event": {"type": "content_block_start", "content_block": {"type": "text"}}})
    # o trecho privado chega partido em pedaços, como no Claude de verdade
    for pedaco in ["A chuva cai sobre o Recife. ", "Todos ouvem o sino.\n\n[priv",
                   "ado: Bia]\nSEGREDO-DA-BIA: você vê olhos na sombra.\n[/pri",
                   "vado]\nDe volta ao público: alguém bate à porta."]:
        sair({"type": "stream_event", "event": {"type": "content_block_delta",
                                                "delta": {"type": "text_delta", "text": pedaco}}})
    extra = CONTROLE / "extra.txt"
    if extra.exists():
        sair({"type": "stream_event", "event": {"type": "content_block_delta",
                                                "delta": {"type": "text_delta", "text": "\n\n" + extra.read_text(encoding="utf-8")}}})
    if "[MODO GRUPO" in pedido:
        ferramenta("toolu_dado1", f'{py} {sistema_teste.ROLAGEM_DO_JOGADOR}')
        if "COMBATE" in pedido:
            ferramenta("toolu_comb1", f'{py} ferramentas/combate.py turno "Bia=14" "Capanga=11 (Machucado)" "Caio=9"')
    tokens = CONTROLE / "tokens.txt"
    uso = {"input_tokens": 10, "cache_read_input_tokens": int(tokens.read_text()) if tokens.exists() else 0,
           "cache_creation_input_tokens": 0, "output_tokens": 50}
    sair({"type": "assistant", "message": {"id": "m3", "usage": uso, "content": [{"type": "text", "text": "O que vocês fazem?"}]}})
    sair({"type": "result", "subtype": "success", "is_error": False, "session_id": "sessao-falsa", "usage": uso,
          "total_cost_usd": 0.01})


if __name__ == "__main__":
    main()
