#!/usr/bin/env python3
"""
Testes automáticos da mesa. Rode antes de uma sessão ou depois de mexer no código:

    py -3.12 testes/rodar_testes.py          (ou dê dois cliques em Testar.bat)

Não gasta nada do plano do Claude e não toca na sua campanha:
  - monta uma mesa descartável numa pasta temporária, com uma campanha e fichas inventadas;
  - no lugar do comando `claude`, usa o Narrador falso (testes/narrador_falso.py);
  - abre a interface dessa cópia numa porta própria, joga rodadas com três jogadores simulados
    (Ana, a anfitriã; Bia; Caio) e confere privacidade, permissões, dados, combate, falhas e queda de energia;
  - no fim, fecha tudo e apaga a pasta temporária.
Sai com código 0 se tudo passou, 1 se algo falhou.
"""
import json
import os
import pathlib
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request

RAIZ = pathlib.Path(__file__).resolve().parent.parent
TESTES = pathlib.Path(__file__).resolve().parent
SENHA = "senha-de-teste-42"
CHAVE = "CHAVE_DE_TESTE_DO_ANFITRIAO_123"

OK, FALHAS = [], []


def check(cond, nome, extra=""):
    (OK if cond else FALHAS).append(nome)
    print(("  ok     " if cond else "  FALHA  ") + nome + (f"   [{str(extra)[:300]}]" if extra and not cond else ""))
    return cond


def secao(titulo):
    print(f"\n== {titulo}")


# ---------------------------------------------------------------- a mesa descartável

sys.path.insert(0, str(TESTES))
import sistema_teste  # noqa: E402  o que é próprio do jogo: ficha inventada, regras dos dados, rolagens
sys.path.insert(0, str(RAIZ / "ferramentas"))
import sistema  # noqa: E402  textos do jogo (o que vai para o Narrador)
ficha = sistema_teste.ficha


def montar_mesa():
    """Cópia mínima do programa da mesa + campanha inventada. Devolve a pasta."""
    pasta = pathlib.Path(tempfile.mkdtemp(prefix=f"{sistema.ID}-teste-"))
    (pasta / "ferramentas").mkdir()
    for f in (RAIZ / "ferramentas").iterdir():
        if f.is_file() and f.suffix in (".py", ".html", ".js", ".css") or f.name == "vozes.json":
            shutil.copy2(f, pasta / "ferramentas" / f.name)
    shutil.copytree(RAIZ / "modelos", pasta / "modelos")
    shutil.copy2(RAIZ / "CLAUDE.md", pasta / "CLAUDE.md")
    (pasta / ".claude").mkdir()
    shutil.copy2(RAIZ / ".claude" / "settings.json", pasta / ".claude" / "settings.json")
    (pasta / "personagens").mkdir()
    shutil.copy2(RAIZ / "personagens" / "ficha-modelo.md", pasta / "personagens" / "ficha-modelo.md")
    camp = pasta / "campanha"
    (camp / "sessoes").mkdir(parents=True)
    (camp / "cronica.md").write_text("# Crônica de teste\n\nRecife, 2026. Campanha inventada para os testes.\n",
                                     encoding="utf-8")
    (camp / "estado-atual.md").write_text(
        "# Estado atual\n\n- Sessão atual: 1\n- Voz: DESLIGADA\n- Trilha sonora: DESLIGADA\n"
        f"- {sistema.CAMPO_TEMPO}: sexta, 1/1/2027, 22h\n- Local: Cais do Apolo\n- Quem está em cena: todos\n",
        encoding="utf-8")
    for nome in ("npcs.md", "locais.md", "pontas-soltas.md"):
        (camp / nome).write_text(f"# {nome}\n", encoding="utf-8")
    (camp / ".trilha-clima").write_text("desligada", encoding="utf-8")     # sem música durante os testes
    for s in (".sessao-grupo", ".sessao-interface"):
        (camp / s).write_text("NOVA", encoding="utf-8")                   # nunca retoma uma conversa de verdade
    config = {"provedor": "claude", "modelo_claude": "sonnet", "esforco": "medium", "senha_grupo": SENHA,
              "chave_anfitriao": CHAVE, "voz_narrador": False, "microfone": False, "ilustracoes": False,
              "trilha_no_pc": False, "nova_conversa_ao_iniciar": False, "prazo_rodada": 0}
    (pasta / "ferramentas" / "config-interface.json").write_text(json.dumps(config), encoding="utf-8")
    return pasta


def preparar_narrador_falso(pasta):
    """Pasta bin/ com um `claude` que chama o Narrador falso. Devolve (ambiente, pasta de controle)."""
    controle = pasta / "_controle"
    bino = pasta / "_bin"
    controle.mkdir()
    bino.mkdir()
    falso = TESTES / "narrador_falso.py"
    if os.name == "nt":
        (bino / "claude.cmd").write_text(f'@echo off\r\n"{sys.executable}" "{falso}" %*\r\n', encoding="utf-8")
    else:
        sh = bino / "claude"
        sh.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{falso}" "$@"\n', encoding="utf-8")
        sh.chmod(0o755)
    env = dict(os.environ, PATH=str(bino) + os.pathsep + os.environ.get("PATH", ""), FAKE_DIR=str(controle),
               PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    achado = shutil.which("claude", path=env["PATH"])
    if not achado or pathlib.Path(achado).parent.resolve() != bino.resolve():
        raise SystemExit(f"PARANDO: o `claude` encontrado seria {achado}, não o Narrador falso. "
                         "Nada foi testado para não gastar o seu plano.")
    return env, controle


def porta_livre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Servidor:
    def __init__(self, pasta, env, grupo):
        self.pasta, self.env, self.grupo = pasta, dict(env), grupo
        self.porta = porta_livre()
        self.env["MESA_PORTA"] = str(self.porta)
        self.base = f"http://127.0.0.1:{self.porta}"
        self.proc = None

    def abrir(self):
        args = [sys.executable, str(self.pasta / "ferramentas" / "interface.py"), "--sem-navegador"]
        if self.grupo:
            args += ["--grupo", "--sem-tunel"]
        self.log = open(self.pasta / f"servidor-{time.time_ns()}.log", "w", encoding="utf-8")
        self.proc = subprocess.Popen(args, cwd=str(self.pasta), env=self.env, stdout=self.log, stderr=subprocess.STDOUT,
                                     creationflags=0x08000000 if os.name == "nt" else 0)
        for _ in range(60):
            try:
                urllib.request.urlopen(self.base + "/api/modo", timeout=2)
                return self
            except OSError:
                if self.proc.poll() is not None:
                    break
                time.sleep(0.25)
        raise RuntimeError("a interface da mesa de teste não abriu (veja o log na pasta temporária)")

    def derrubar(self):
        """Fecha à força, como numa queda de energia."""
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(10)
        if getattr(self, "log", None):
            self.log.close()

    def req(self, metodo, caminho, corpo=None, token=None, headers=None, bruto=None, timeout=40):
        h = {"Content-Type": "application/json"}
        if token:
            h["X-Token"] = token
        h.update(headers or {})
        data = bruto if bruto is not None else (json.dumps(corpo).encode() if corpo is not None else None)
        r = urllib.request.Request(self.base + caminho, data=data, method=metodo, headers=h)
        try:
            with urllib.request.urlopen(r, timeout=timeout) as resp:
                raw, st = resp.read().decode("utf-8"), resp.status
        except urllib.error.HTTPError as e:
            raw, st = e.read().decode("utf-8"), e.code
        try:
            return st, json.loads(raw)
        except ValueError:
            return st, raw


def txt(x):
    return json.dumps(x, ensure_ascii=False)


def esperar(cond, segundos=20, passo=0.2):
    fim = time.time() + segundos
    while time.time() < fim:
        if cond():
            return True
        time.sleep(passo)
    return bool(cond())

def criar_conversando(srv, texto, token=None, headers=None, estilo=""):
    """Uma mensagem na criação de personagem conversando com o Narrador. Devolve (status, eventos do fluxo)."""
    h = {"Content-Type": "application/json", **(headers or {})}
    if token:
        h["X-Token"] = token
    r = urllib.request.Request(srv.base + "/api/criacao", data=json.dumps({"texto": texto, "estilo": estilo}).encode(),
                               method="POST", headers=h)
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            return resp.status, [json.loads(l) for l in resp.read().decode("utf-8").splitlines() if l.strip()]
    except urllib.error.HTTPError as e:
        return e.code, [json.loads(e.read().decode("utf-8") or "{}")]


def ultimo_pedido(controle):
    return (controle / "pedidos.log").read_text(encoding="utf-8").split("=== PEDIDO")[-1]



# ---------------------------------------------------------------- testes sem servidor

def testes_de_unidade(pasta, env):
    ferr = pasta / "ferramentas"
    sys.path.insert(0, str(ferr))
    import rolar

    sistema_teste.testes_dados(rolar, check, secao)

    secao("Ferramentas do Narrador (na mesa de teste)")

    def rodar(*args):
        r = subprocess.run([sys.executable, *args], cwd=str(pasta), env=env, capture_output=True, text=True,
                           encoding="utf-8")
        return r.returncode, r.stdout + r.stderr
    rc, out = rodar("ferramentas/rolar.py", *sistema_teste.ROLAGENS_EXEMPLO[0])
    check(rc == 0 and sistema_teste.SAIDA_ROLAGEM in out, "rolar.py funciona", out)
    for args in sistema_teste.ROLAGENS_EXEMPLO[1:]:
        rc, out = rodar("ferramentas/rolar.py", *args)
        check(rc == 0 and "=>" in out, "rolar.py " + " ".join(args[:2]), out)
    rc, out = rodar("ferramentas/itens.py", "dar", "Bia", "Faca de caça", "--desc", "serrilhada")
    check(rc == 0, "itens.py dar", out)
    rc, out = rodar("ferramentas/itens.py", "mover", "Bia", "Caio", "Faca de caça")
    check(rc == 0 and "passou" in out, "itens.py mover (furto/troca)", out)
    rc, out = rodar("ferramentas/itens.py", "tirar", "Bia", "Coisa que não existe")
    check(rc == 1, "itens.py avisa com erro quando o item não existe", (rc, out))
    rc, out = rodar("ferramentas/anotar.py", "Pista: Rua da Palma", "--para", "Bia")
    check(rc == 0 and "Bia" in out, "anotar.py nota privada", out)
    rc, out = rodar("ferramentas/combate.py", "turno", "Bia=14", "Capanga=11 (Machucado)", "Caio=9")
    check(rc == 0 and "turno 1" in out and out.index("Bia") < out.index("Capanga") < out.index("Caio"),
          "combate.py turno: ordem pela iniciativa", out)
    rc, out = rodar("ferramentas/combate.py", "proximo")
    check("▶ Capanga" in out, "combate.py proximo passa a vez", out)
    rc, out = rodar("ferramentas/combate.py", "turno", "Caio=12", "Capanga=5", "Bia=7")
    check("turno 2" in out and "Capanga (5) · Machucado" in out and "▶ Caio" in out,
          "combate.py novo turno: nova ordem, nota do NPC continua", out)
    rc, out = rodar("ferramentas/combate.py", "vez", "Ninguém")
    check(rc == 1, "combate.py recusa nome que não está no combate", out)
    rc, out = rodar("ferramentas/combate.py", "fim")
    check(rc == 0 and not (pasta / "campanha" / "combate.json").exists(), "combate.py fim apaga o painel", out)

    secao("Mensagens de erro do Narrador em português")
    import interface
    casos = {
        "Claude AI usage limit reached|1767225600": "limite de uso",
        "You've hit your limit · resets 7pm (America/Sao_Paulo)": "volta às 7pm",
        "API Error: 529 {\"type\":\"overloaded_error\"}": "sobrecarregados",
        "API Error: 429 rate_limit_error": "Pedidos demais",
        "Invalid API key · Please run /login": "saiu da conta",
        "Error: getaddrinfo ENOTFOUND api.anthropic.com": "internet",
        "API Error: 500 Internal server error": "instabilidade",
        "Prompt is too long": "longa demais",
    }
    for bruto, espera in casos.items():
        r = interface.erro_amigavel(bruto)
        check(espera in r, f"\"{bruto[:40]}\" → \"{espera}\"", r)
    r = interface.erro_amigavel("Processed 1500 tokens and then something odd happened")
    check("instabilidade" not in r, "número qualquer (1500) não vira \"erro 500\"", r)
    sessao = pasta / "_controle" / "sessao-teste"
    sessao.write_text("abc", encoding="utf-8")
    r = interface.erro_amigavel("No conversation found with session ID: abc", sessao)
    check("não foi encontrada" in r and sessao.read_text(encoding="utf-8") == "NOVA",
          "conversa perdida: a próxima tentativa começa uma nova", r)

    secao("Arquivos à prova de queda de energia")
    import seguro
    f = pasta / "personagens" / "teste-seguro.md"
    f.write_text(ficha("Teste Seguro"), encoding="utf-8")
    seguro.copia_de_seguranca()
    original = f.read_bytes()
    f.write_bytes(b"\0" * len(original))
    est = pasta / "campanha" / "estado-atual.md"
    est_original = est.read_bytes()
    est.write_bytes(b"")
    seguro.reparar()
    check(f.read_bytes() == original, "ficha zerada volta da cópia de segurança")
    check(est.read_bytes() == est_original, "estado-atual.md vazio volta da cópia de segurança")
    f.unlink()


# ---------------------------------------------------------------- mesa em grupo

class Ouvinte:
    """Fica escutando /api/eventos como um navegador aberto."""

    def __init__(self, srv, token):
        self.srv, self.token, self.eventos, self.parar = srv, token, [], threading.Event()
        threading.Thread(target=self.loop, daemon=True).start()

    def loop(self):
        desde = 0
        while not self.parar.is_set():
            try:
                st, r = self.srv.req("GET", f"/api/eventos?desde={desde}", token=self.token, timeout=35)
            except OSError:
                time.sleep(0.5)
                continue
            if st != 200 or not isinstance(r, dict):
                time.sleep(0.5)
                continue
            self.eventos.extend(r.get("eventos", []))
            desde = r.get("ultimo", desde)

    def texto(self):
        return txt(self.eventos)


def entrar(srv, nome, aparelhos, anfitriao=False):
    corpo = {"nome": nome, "aparelho": aparelhos.get(nome, "")}
    corpo.update({"chave": CHAVE} if anfitriao else {"senha": SENHA})
    st, r = srv.req("POST", "/api/entrar", corpo)
    if st == 200:
        aparelhos[nome] = r["aparelho"]
        return r["token"]
    raise RuntimeError(f"{nome} não conseguiu entrar: {r}")


def rodada(srv, T, quem="Ana"):
    st, h = srv.req("GET", "/api/historico", token=T[quem])
    return h.get("rodada", {}), h


def testes_grupo(pasta, env):
    controle = pathlib.Path(env["FAKE_DIR"])
    srv = Servidor(pasta, env, grupo=True).abrir()
    aparelhos = {}
    try:
        secao("Entrada na mesa em grupo")
        st, html = srv.req("GET", "/")
        check(st == 200 and "<html" in str(html).lower(), "a página abre")
        check(srv.req("GET", "/api/estado")[0] == 401, "sem entrar: nada é mostrado")
        check(srv.req("POST", "/api/entrar", {"nome": "Bia", "senha": "errada"})[0] == 403, "senha errada é recusada")
        T = {"Ana": entrar(srv, "Ana", aparelhos, anfitriao=True), "Bia": entrar(srv, "Bia", aparelhos),
             "Caio": entrar(srv, "Caio", aparelhos)}
        check(True, "anfitriã (pela chave) e dois jogadores (pela senha) entram")
        st, _ = srv.req("POST", "/api/entrar", {"nome": "Bia", "senha": SENHA, "aparelho": "x" * 30})
        check(st == 403, "ninguém entra com o nome da Bia de outro aparelho")
        st, _ = srv.req("POST", "/api/entrar", {"nome": "Ana", "senha": SENHA})
        check(st == 403, "convidado não usa o nome da anfitriã")

        secao("Permissões da anfitriã")
        check(srv.req("GET", "/api/convite", token=T["Bia"])[0] == 403, "convidado não vê o convite (com a senha)")
        check(srv.req("GET", "/api/convite", token=T["Ana"])[0] == 200, "anfitriã vê o convite")
        st, cfg = srv.req("GET", "/api/config", token=T["Bia"])
        check("senha_grupo" not in cfg and "chave_deepseek" not in cfg, "convidado não vê senha nem chaves", cfg)
        st, cfg = srv.req("GET", "/api/config", token=T["Ana"])
        check(CHAVE not in txt(cfg), "a chave da anfitriã nunca vai para a página")
        check(srv.req("POST", "/api/config", {"provedor": "deepseek"}, token=T["Bia"])[0] == 403,
              "convidado não muda as configurações")
        check(srv.req("POST", "/api/fechar-rodada", {}, token=T["Caio"])[0] == 403, "convidado não fecha a rodada")
        check(srv.req("POST", "/api/apagar-campanha", {"id": "x"}, token=T["Caio"])[0] == 403,
              "convidado não apaga campanha")

        secao("Arquivos protegidos")
        st, e = srv.req("GET", "/api/estado?ficha=../ferramentas/config-interface.json", token=T["Bia"])
        check(st == 200 and e.get("ficha") is None, "não dá para ler a configuração pelo endereço da ficha")
        st, _ = srv.req("POST", "/api/escolher-ficha", {"arquivo": "../campanha/cronica.md"}, token=T["Bia"])
        check(st == 400, "não dá para escolher um arquivo fora de personagens/")
        check(srv.req("POST", "/api/enviar-ficha", {"markdown": "lixo"}, token=T["Bia"])[0] == 400,
              "ficha inválida é recusada")

        secao("Fichas")
        for nome, pers, ferida in (("Ana", "Teste Ana", False), ("Bia", "Teste Bia", True), ("Caio", "Teste Caio", False)):
            st, r = srv.req("POST", "/api/enviar-ficha", {"markdown": ficha(pers, nome, ferida)}, token=T[nome])
            check(st == 200, f"{nome} envia a ficha e joga com ela", r)
        st, r = srv.req("POST", "/api/escolher-ficha", {"arquivo": "teste-bia.md"}, token=T["Caio"])
        check(st == 400, "Caio não pega a ficha da Bia")
        st, r = srv.req("POST", "/api/enviar-ficha", {"markdown": ficha("Outra Bia", "Bia")}, token=T["Bia"])
        check(st == 400, "um personagem por jogador: a Bia não cria outro com o dela vivo", r)
        st, e = srv.req("GET", "/api/estado", token=T["Bia"])
        check(e.get("ficha") and e["ficha"]["nome"] == "Teste Bia", "o painel mostra a ficha da Bia")

        ouv = {n: Ouvinte(srv, t) for n, t in T.items()}
        time.sleep(1)

        secao(f"Rodada com ação privada, {sistema.TEXTOS['OPC1_CURTO']} e {sistema.TEXTOS['OPC2_CURTO']}")
        srv.req("POST", "/api/declarar", {"texto": "Olho pela janela."}, token=T["Ana"])
        srv.req("POST", "/api/declarar", {"texto": "Ação pública da Bia.", "fdv": True}, token=T["Bia"])
        srv.req("POST", "/api/declarar", {"texto": "PRIVADO-DA-BIA: furto a carteira do Caio", "privado": True,
                                          "esp": True}, token=T["Bia"])
        r, _ = rodada(srv, T, "Caio")
        acao_bia = [a for a in r.get("acoes", []) if a["nome"] == "Bia" and not a["privado"]]
        check(acao_bia and acao_bia[0].get("fdv"), f"todos veem o {sistema.TEXTOS['OPC1_ICONE']} na ação pública da Bia", r.get("acoes"))
        check("PRIVADO-DA-BIA" not in txt(r), "a ação privada não aparece para o Caio")
        srv.req("POST", "/api/declarar", {"texto": "Caio acende um cigarro."}, token=T["Caio"])
        id_dado = None
        if esperar(lambda: any(e.get("tipo") == "dados" for e in ouv["Bia"].eventos), 30):
            id_dado = next(e["id"] for e in ouv["Bia"].eventos if e.get("tipo") == "dados")
        check(id_dado, "todos declararam: a rodada fechou sozinha e chegou a rolagem da Bia")
        if id_dado:
            check(srv.req("POST", "/api/rolar", {"id": id_dado}, token=T["Caio"])[0] == 400, "o Caio não rola pela Bia")
            check(srv.req("POST", "/api/rolar", {"id": id_dado}, token=T["Bia"])[0] == 200, "a Bia toca e rola")
        check(esperar(lambda: any(e.get("tipo") == "fim" for e in ouv["Ana"].eventos), 30), "a narração terminou")
        time.sleep(1)
        check("SEGREDO-DA-BIA" in ouv["Bia"].texto(), "a Bia recebe o trecho [privado: Bia]")
        check("SEGREDO-DA-BIA" not in ouv["Ana"].texto() + ouv["Caio"].texto(),
              "Ana e Caio NÃO recebem o trecho privado da Bia")
        check("PRIVADO-DA-BIA" not in ouv["Ana"].texto() + ouv["Caio"].texto(),
              "a ação privada da Bia não vaza para ninguém")
        check("alguém bate à porta" in ouv["Ana"].texto() and "Todos ouvem o sino" in ouv["Caio"].texto(),
              "o texto público chega a todos")
        check(any(e.get("tipo") == "rolou" for e in ouv["Caio"].eventos), "todos veem os dados da Bia caírem")
        for n in ("Ana", "Caio"):
            _, h = rodada(srv, T, n)
            check("SEGREDO-DA-BIA" not in txt(h["mensagens"]) and "PRIVADO-DA-BIA" not in txt(h["mensagens"]),
                  f"o histórico de {n} não tem os segredos da Bia")
        _, h = rodada(srv, T, "Bia")
        check("SEGREDO-DA-BIA" in txt(h["mensagens"]) and "PRIVADO-DA-BIA" in txt(h["mensagens"]),
              "o histórico da Bia tem os dela")
        pedido = (controle / "pedidos.log").read_text(encoding="utf-8").split("=== PEDIDO")[-1]
        check("[MODO GRUPO · Rodada" in pedido and "Teste Bia" in pedido, "o Narrador recebe a rodada e os personagens")
        nao1 = sistema.OPCAO_1_NAO + "; " if sistema.OPCAO_1_NAO else ""
        check(f"Ação pública da Bia. [se precisar rolar: {sistema.OPCAO_1_SIM}]" in pedido,
              f"o Narrador recebe a 1ª caixinha ({sistema.TEXTOS['OPC1_ICONE']}): rola sem perguntar", pedido)
        check(f"furto a carteira do Caio [se precisar rolar: {nao1}{sistema.OPCAO_2_SIM}" in pedido,
              f"o Narrador recebe a 2ª caixinha ({sistema.TEXTOS['OPC2_ICONE']}) da ação privada", pedido)
        sem = f"Caio acende um cigarro. [se precisar rolar: {sistema.OPCAO_1_NAO}]" if sistema.OPCAO_1_NAO \
            else "Caio acende um cigarro.\n"
        check(sem in pedido, "sem caixinha marcada: o Narrador recebe a ação como veio", pedido)

        secao("Nada a declarar")
        esperar(lambda: not rodada(srv, T)[0].get("narrando"), 20)
        n0 = rodada(srv, T)[0]["numero"]
        srv.req("POST", "/api/declarar", {"texto": "ACAO-ANA-SOZINHA"}, token=T["Ana"])
        srv.req("POST", "/api/declarar", {"nada": True}, token=T["Bia"])
        r0 = rodada(srv, T)[0]
        check(not r0.get("narrando") and any(p["nome"] == "Bia" and p["declarou"] for p in r0["jogadores"]),
              "quem toca em 'Nada a declarar' já conta como quem declarou", r0)
        srv.req("POST", "/api/declarar", {"nada": True}, token=T["Caio"])
        check(esperar(lambda: rodada(srv, T)[0].get("narrando") or rodada(srv, T)[0]["numero"] != n0, 20),
              "com os outros passando a vez, a rodada fecha sozinha (sem o anfitrião)")
        esperar(lambda: not rodada(srv, T)[0].get("narrando"), 20)
        pedido = ultimo_pedido(controle)
        check("ACAO-ANA-SOZINHA" in pedido and pedido.count("nada a declarar nesta rodada") == 2
              and "Não declararam" not in pedido, "o Narrador sabe quem passou a vez", pedido)

        secao("Painel de combate")
        srv.req("POST", "/api/declarar", {"texto": "COMBATE! Ataco o capanga."}, token=T["Ana"])
        srv.req("POST", "/api/declarar", {"texto": "Eu também."}, token=T["Bia"])
        srv.req("POST", "/api/declarar", {"texto": "Eu também."}, token=T["Caio"])
        check(esperar(lambda: (pasta / "campanha" / "combate.json").exists(), 30), "o Narrador abriu o combate")
        esperar(lambda: not rodada(srv, T)[0].get("narrando"), 20)
        st, e = srv.req("GET", "/api/estado", token=T["Caio"])
        c = e.get("combate") or {}
        nomes = [x["nome"] for x in c.get("ordem", [])]
        check(nomes == ["Bia", "Capanga", "Caio"] and c.get("vez") == "Bia", "todos veem a ordem e de quem é a vez", c)
        bia = next((x for x in c.get("ordem", []) if x["nome"] == "Bia"), {})
        check(bia.get("pj") and bia.get("vit") == sistema_teste.FERIDA_NO_COMBATE, "a vitalidade da Bia vem da ficha dela", bia)
        cap = next((x for x in c.get("ordem", []) if x["nome"] == "Capanga"), {})
        check(cap.get("nota") == "Machucado" and not cap.get("pj"), "o NPC mostra a nota do Narrador", cap)
        check("atualizou o combate" not in ouv["Ana"].texto(), "o comando do combate não polui o chat")
        subprocess.run([sys.executable, "ferramentas/combate.py", "fim"], cwd=str(pasta), env=env, capture_output=True)
        st, e = srv.req("GET", "/api/estado", token=T["Caio"])
        check(e.get("combate") is None, "fim do combate: o painel some")

        secao("O Narrador falha (Claude sobrecarregado, internet, limite de uso)")
        (controle / "erro.txt").write_text("API Error: 529 Overloaded", encoding="utf-8")
        num = rodada(srv, T)[0]["numero"]
        srv.req("POST", "/api/declarar", {"texto": "ACAO-FALHA-Bia-privada", "privado": True}, token=T["Bia"])
        for n in T:
            srv.req("POST", "/api/declarar", {"texto": f"ACAO-FALHA-{n}"}, token=T[n])
        check(esperar(lambda: any(e.get("tipo") == "erro" for e in ouv["Ana"].eventos), 30), "o erro aparece na mesa")
        erro = next((e["texto"] for e in ouv["Ana"].eventos if e.get("tipo") == "erro"), "")
        check("sobrecarregados" in erro, "o erro vem em português claro", erro)
        esperar(lambda: not rodada(srv, T)[0].get("narrando"), 10)
        r, h = rodada(srv, T, "Bia")
        check(r["numero"] == num and len(r["acoes"]) == 4, "as 4 ações continuam na mesma rodada", r)
        check("tentar de novo" in r.get("espera", ""), "a faixa da rodada diz como tentar de novo", r.get("espera"))
        msgs = h["mensagens"]
        check(not any(m.get("quem") == "rodada" and m.get("numero") == num for m in msgs),
              "a rodada que falhou sai do chat (não fica duplicada)")
        check(any(m.get("quem") == "aviso" and "sobrecarregados" in m.get("texto", "") for m in msgs),
              "fica um aviso no chat com o motivo")
        _, hc = rodada(srv, T, "Caio")
        check("ACAO-FALHA-Bia-privada" not in txt(hc), "a ação privada da Bia continua escondida do Caio")
        time.sleep(5)
        check(rodada(srv, T)[0]["numero"] == num and not rodada(srv, T)[0]["narrando"],
              "não tenta de novo sozinha (sem laço de erros)")
        (controle / "erro.txt").unlink()
        st, r = srv.req("POST", "/api/fechar-rodada", {}, token=T["Ana"])
        check(st == 200, "a anfitriã fecha a rodada de novo", r)
        check(esperar(lambda: rodada(srv, T)[0]["numero"] == num + 1 and not rodada(srv, T)[0]["narrando"], 30),
              "a segunda tentativa narra e a rodada avança")
        _, h = rodada(srv, T)
        check(sum(1 for m in h["mensagens"] if m.get("quem") == "rodada" and m.get("numero") == num) == 1,
              "a rodada aparece uma vez só no chat")
        pedido = (controle / "pedidos.log").read_text(encoding="utf-8").split("=== PEDIDO")[-1]
        check("ACAO-FALHA-Caio" in pedido and "ACAO-FALHA-Bia-privada" in pedido,
              "o Narrador recebe as mesmas ações na segunda tentativa")

        secao("Prazo da rodada")
        cfgf = pasta / "ferramentas" / "config-interface.json"
        cfg = json.loads(cfgf.read_text(encoding="utf-8"))
        cfg["prazo_rodada"] = 3
        cfgf.write_text(json.dumps(cfg), encoding="utf-8")
        num = rodada(srv, T)[0]["numero"]
        srv.req("POST", "/api/declarar", {"texto": "Só a Bia agiu."}, token=T["Bia"])
        r = rodada(srv, T)[0]
        check(r.get("prazo", 0) > 0, "a faixa da rodada mostra o prazo correndo", r)
        check(esperar(lambda: rodada(srv, T)[0]["numero"] == num + 1, 25),
              "o prazo acabou: a rodada fechou sem esperar Ana e Caio")
        pedido = (controle / "pedidos.log").read_text(encoding="utf-8").split("=== PEDIDO")[-1]
        check("Não declararam nada nesta rodada: Ana, Caio." in pedido,
              "o Narrador sabe quem não declarou (fica parado na cena)")
        cfg["prazo_rodada"] = 0
        cfgf.write_text(json.dumps(cfg), encoding="utf-8")
        esperar(lambda: not rodada(srv, T)[0]["narrando"], 15)

        secao("Cochichos, notas e itens")
        st, r = srv.req("POST", "/api/cochichar", {"para": "Caio", "texto": "COCHICHO-SECRETO", "narrador": False},
                        token=T["Bia"])
        check(st == 200, "a Bia cochicha para o Caio", r)
        check(esperar(lambda: "COCHICHO-SECRETO" in ouv["Caio"].texto(), 5), "o Caio recebe o cochicho")
        check("COCHICHO-SECRETO" not in ouv["Ana"].texto(), "nem a anfitriã lê o cochicho dos outros")
        srv.req("POST", "/api/notas", {"acao": "adicionar", "texto": "NOTA-PRIV-BIA", "privada": True}, token=T["Bia"])
        check("NOTA-PRIV-BIA" not in txt(srv.req("GET", "/api/estado", token=T["Ana"])[1]),
              "a nota privada da Bia não aparece para a Ana")
        st, r = srv.req("POST", "/api/itens", {"acao": "adicionar", "nome": "Canivete"}, token=T["Caio"])
        check(st == 200 and "Canivete" in txt(srv.req("GET", "/api/estado", token=T["Caio"])[1]),
              "o Caio anota um item e ele aparece no inventário")

        secao("Robustez")
        check(srv.req("POST", "/api/declarar", {"texto": "x" * 50000}, token=T["Bia"])[0] == 200,
              "ação gigante não derruba a mesa")
        check(srv.req("POST", "/api/declarar", bruto=b"{nao e json", token=T["Bia"])[0] in (200, 400),
              "pedido com defeito não derruba a mesa")
        srv.req("POST", "/api/declarar", {"texto": ""}, token=T["Bia"])

        secao("🎤 transcrito no PC do anfitrião (Whisper)")
        h = {"Content-Type": "audio/webm"}
        check(srv.req("POST", "/api/transcrever", bruto=b"x" * 100, headers=h)[0] == 401,
              "sem entrar na mesa, ninguém manda áudio para o PC")
        st, r = srv.req("POST", "/api/transcritor", {}, token=T["Bia"])
        check(st == 200 and "disponivel" in r, "o jogador pergunta se o PC transcreve", r)
        st, r = srv.req("POST", "/api/transcrever", bruto=b"nao e audio", headers=h, token=T["Bia"])
        check(st == 200 and r.get("erro"), "áudio com defeito: aviso, sem derrubar a mesa", r)
        check(srv.req("POST", "/api/transcrever", bruto=b"", headers=h, token=T["Bia"])[0] == 400,
              "gravação vazia é recusada")

        secao("Queda de energia no meio da narração")
        (controle / "lento.flag").write_text("1", encoding="utf-8")
        num = rodada(srv, T)[0]["numero"]
        for n in T:
            srv.req("POST", "/api/declarar", {"texto": f"ACAO-QUEDA-{n}"}, token=T[n])
        check(esperar(lambda: rodada(srv, T)[0].get("narrando"), 15), "a narração começou")
        for o in ouv.values():
            o.parar.set()
        srv.derrubar()
        (controle / "lento.flag").unlink()
        srv.abrir()
        T = {"Ana": entrar(srv, "Ana", aparelhos, anfitriao=True), "Bia": entrar(srv, "Bia", aparelhos),
             "Caio": entrar(srv, "Caio", aparelhos)}
        r = rodada(srv, T)[0]
        check(r["numero"] == num and sum(1 for a in r["acoes"] if "ACAO-QUEDA" in a["texto"]) == 3,
              "ao reabrir, a rodada interrompida volta inteira", r)
        st, e = srv.req("GET", "/api/estado", token=T["Bia"])
        check((e.get("ficha") or {}).get("nome") == "Teste Bia", "cada um continua com a sua ficha")

        secao(f"Fim do personagem ({sistema.FIM_PERSONAGEM}) e troca de ficha")
        arq = pasta / "personagens" / "teste-bia.md"
        md = arq.read_text(encoding="utf-8")
        st, r = srv.req("POST", "/api/enviar-ficha", {"markdown": ficha("Nova Bia", "Bia")}, token=T["Bia"])
        check(st == 400, "com o personagem vivo, a Bia não cria outro", r)
        arq.write_text(md.replace("\n\n", f"\n\n- Situação: {sistema_teste.SITUACOES_FIM[0]}\n", 1), encoding="utf-8")
        st, r = srv.req("POST", "/api/enviar-ficha", {"markdown": ficha("Nova Bia", "Bia")}, token=T["Bia"])
        check(st == 200, "depois que o Narrador escreve a Situação na ficha, a Bia cria outro personagem", r)
        st, e = srv.req("GET", "/api/estado", token=T["Bia"])
        check((e.get("ficha") or {}).get("nome") == "Nova Bia", "e passa a jogar com a ficha nova", e.get("ficha"))

        secao("Criar personagem conversando com o Narrador (grupo)")
        st, evs = criar_conversando(srv, "Quero outro personagem", token=T["Caio"])
        check(st == 400, "com o personagem vivo, o Caio não abre a criação de outro", evs)
        dani = entrar(srv, "Dani", aparelhos)
        st, evs = criar_conversando(srv, "Quero um caçador DANI-SEGREDO-CRIACAO", token=dani, estilo="rapido")
        check(st == 200 and "DANI-SEGREDO-CRIACAO" in txt(evs) and evs[-1].get("tipo") == "fim",
              "a Dani, sem ficha, conversa com o Narrador e a resposta chega em fluxo", evs)
        pedido = ultimo_pedido(controle)
        check("CRIAÇÃO DE PERSONAGEM" in pedido and "o jogador Dani" in pedido and "Jogador: Dani" in pedido,
              "o Narrador recebe as instruções da criação, com o nome da jogadora")
        check("--disallowedTools Bash" in pedido and "Write" in pedido,
              "na criação, o Narrador escreve a ficha mas não roda comandos nem rola dados")
        st, h = srv.req("GET", "/api/criacao", token=dani)
        check(len(h.get("mensagens", [])) == 2, "a conversa da criação fica guardada (para continuar depois)", h)
        for quem in ("Ana", "Caio"):
            st, h = srv.req("GET", "/api/criacao", token=T[quem])
            check(st == 200 and "mensagens" in h and "DANI-SEGREDO-CRIACAO" not in txt(h), f"{'nem a anfitriã' if quem == 'Ana' else 'o Caio não'} lê a "
                  "criação da Dani")
        st, h = srv.req("GET", "/api/historico", token=T["Ana"])
        check(st == 200 and "DANI-SEGREDO-CRIACAO" not in txt(h), "a criação não aparece na cena")
        st, evs = criar_conversando(srv, "APROVO nome=Criada Dani; jogador=Dani; arquivo=criada-dani.md", token=dani)
        pronta = next((e for e in evs if e.get("tipo") == "ficha_pronta"), {})
        check(pronta.get("arquivo") == "criada-dani.md", "quando o Narrador salva a ficha, a mesa avisa que está pronta",
              evs)
        st, e = srv.req("GET", "/api/estado", token=dani)
        check((e.get("ficha") or {}).get("nome") == "Criada Dani", "e a Dani já joga com ela", e.get("ficha"))
        st, _ = srv.req("POST", "/api/escolher-ficha", {"arquivo": "criada-dani.md"}, token=T["Caio"])
        check(st == 400, "a ficha criada é da Dani: o Caio não pega")
        st, r = srv.req("POST", "/api/criacao-recomecar", {}, token=dani)
        check(st == 200 and not srv.req("GET", "/api/criacao", token=dani)[1].get("mensagens"),
              "recomeçar apaga a conversa da criação")

        secao("Proteção contra chute de senha (por último: bloqueia a entrada por 1 minuto)")
        for i in range(11):
            srv.req("POST", "/api/entrar", {"nome": f"Intruso{i}", "senha": "chute"})
        st, r = srv.req("POST", "/api/entrar", {"nome": "Dani", "senha": SENHA})
        check(st == 403 and "Espere" in txt(r), "depois de 10 senhas erradas, a mesa trava a entrada por 1 minuto", r)
    finally:
        srv.derrubar()


# ---------------------------------------------------------------- mesa solo

def testes_solo(pasta, env):
    controle = pathlib.Path(env["FAKE_DIR"])
    srv = Servidor(pasta, env, grupo=False).abrir()
    try:
        secao("Mesa solo")
        M = {"X-Mesa": "1"}
        st, e = srv.req("GET", "/api/estado")
        check(st == 200 and "versao" in e, "o painel carrega")
        check(srv.req("POST", "/api/notas", {"acao": "adicionar", "texto": "x"})[0] == 403,
              "outro site aberto no navegador não manda ordens à mesa")
        check(srv.req("GET", "/api/estado", headers={"Cf-Ray": "teste"})[0] == 401,
              "pelo link da internet, só com a chave do anfitrião")

        h = {"Content-Type": "audio/wav"}
        check(srv.req("POST", "/api/transcrever", bruto=b"x" * 100, headers=h)[0] == 403,
              "outro site aberto no navegador não manda áudio para transcrever")
        check(srv.req("POST", "/api/transcrever", bruto=b"x" * 100, headers=dict(h, **{"Cf-Ray": "t"}))[0] == 401,
              "pelo link da internet, áudio só com a chave do anfitrião")
        st, r = srv.req("POST", "/api/transcritor", {}, headers=M)
        if st == 200 and r.get("disponivel"):
            import io
            import wave
            buf = io.BytesIO()
            with wave.open(buf, "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b"\0\0" * 16000)
            st, r = srv.req("POST", "/api/transcrever", bruto=buf.getvalue(), headers=dict(M, **h))
            check(st == 200 and r == {"texto": ""}, "gravação só com silêncio: nada escrito", r)
        else:
            check(st == 200 and r.get("disponivel") is False, "sem o Whisper, o 🎤 usa o reconhecimento do navegador", r)

        def enviar(texto):
            r = urllib.request.Request(srv.base + "/api/enviar", data=json.dumps({"texto": texto}).encode(),
                                       method="POST", headers=dict(M, **{"Content-Type": "application/json"}))
            with urllib.request.urlopen(r, timeout=60) as resp:
                return [json.loads(l) for l in resp.read().decode("utf-8").splitlines() if l.strip()]
        evs = enviar("Entro no bar.")
        check("A chuva cai" in txt(evs) and evs[-1].get("tipo") == "fim", "o Narrador responde em fluxo")
        evs = enviar("Ataco com a faca.\n(Se precisar rolar: opção-marcada.)")
        pedido = (controle / "pedidos.log").read_text(encoding="utf-8").split("=== PEDIDO")[-1]
        check("(Se precisar rolar: opção-marcada.)" in pedido, "no solo, as caixinhas vão junto da mensagem")
        check("PowerShell(py -3.12 ferramentas/rolar.py *)" in pedido and "Bash(py -3.12 ferramentas/rolar.py:*)" in pedido,
              "o Narrador recebe as permissões pela linha de comando (vale mesmo em pasta não confirmada; Bash e PowerShell)")
        (controle / "erro.txt").write_text("Error: getaddrinfo ENOTFOUND api.anthropic.com", encoding="utf-8")
        evs = enviar("Corro.")
        (controle / "erro.txt").unlink()
        erro = next((e["texto"] for e in evs if e.get("tipo") == "erro"), "")
        check("internet" in erro, "sem internet: aviso em português", erro)

        secao("Criar personagem conversando com o Narrador (solo)")
        st, evs = criar_conversando(srv, "Quero outro", headers=M)
        check(st == 400, "com o personagem vivo, a criação de outro é recusada", evs)
        arq = pasta / "personagens" / "teste-solo.md"
        arq.write_text(arq.read_text(encoding="utf-8").replace(
            "\n\n", f"\n\n- Situação: {sistema_teste.SITUACOES_FIM[0]}\n", 1), encoding="utf-8")
        st, evs = criar_conversando(srv, "Quero uma investigadora SOLO-CRIACAO", headers=M, estilo="detalhado")
        check(st == 200 and "SOLO-CRIACAO" in txt(evs) and evs[-1].get("tipo") == "fim",
              "depois da morte do personagem, o jogador conversa com o Narrador para criar outro", evs)
        check("CRIAÇÃO DE PERSONAGEM" in ultimo_pedido(controle), "o Narrador recebe as instruções da criação")
        check(srv.req("POST", "/api/criacao", {"texto": "x"})[0] == 403,
              "outro site aberto no navegador não conversa pela mesa")
        st, h = srv.req("GET", "/api/criacao")
        check(len(h.get("mensagens", [])) == 2, "a conversa da criação fica guardada", h)
        st, evs = criar_conversando(srv, "APROVO nome=Criada Solo; arquivo=criada-solo.md", headers=M)
        check(any(e.get("tipo") == "ficha_pronta" and e.get("arquivo") == "criada-solo.md" for e in evs),
              "quando o Narrador salva a ficha, a mesa avisa que está pronta", evs)
        marca = (pasta / "campanha" / ".personagem").read_text(encoding="utf-8").strip()
        st, e = srv.req("GET", "/api/estado")
        check(marca == "criada-solo.md" and (e.get("ficha") or {}).get("nome") == "Criada Solo",
              "e o painel passa a mostrar o personagem novo", (marca, e.get("ficha")))
        check(srv.req("POST", "/api/criacao-recomecar", {}, headers=M)[0] == 200
              and not srv.req("GET", "/api/criacao")[1].get("mensagens"), "recomeçar apaga a conversa da criação")
    finally:
        srv.derrubar()


# ---------------------------------------------------------------- voz do Narrador pela internet

class ApiVozFalsa:
    """Imita a OpenAI (/audio/speech) e a ElevenLabs (/voices, /text-to-speech): devolve um "MP3" com a voz no nome."""
    VOZES = [{"voice_id": "eleM1", "name": "Rafael", "labels": {"gender": "male"}},
             {"voice_id": "eleF1", "name": "Luiza", "labels": {"gender": "female"}},
             {"voice_id": "eleM2", "name": "Otávio", "labels": {"gender": "male"}}]

    def __init__(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        api = self
        self.pedidos = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def responder(self, codigo, corpo, tipo="application/json"):
                self.send_response(codigo)
                self.send_header("Content-Type", tipo)
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

            def do_GET(self):
                if self.path.endswith("/voices") and self.headers.get("xi-api-key") == "xi-teste":
                    self.responder(200, json.dumps({"voices": api.VOZES}).encode())
                else:
                    self.responder(401, b'{"detail":"invalid api key"}')

            def do_POST(self):
                corpo = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                chave = self.headers.get("Authorization", "").replace("Bearer ", "") or self.headers.get("xi-api-key", "")
                api.pedidos.append({"caminho": self.path, "corpo": corpo, "chave": chave})
                if chave not in ("sk-teste", "xi-teste"):
                    self.responder(401, b'{"error":{"message":"Incorrect API key"}}')
                    return
                voz = corpo.get("voice") or self.path.split("/text-to-speech/")[-1].split("?")[0]
                self.responder(200, b"ID3FALSO-" + voz.encode(), "audio/mpeg")

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/v1"


def testes_voz(pasta, env):
    api = ApiVozFalsa()
    env = dict(env, MESA_OPENAI_URL=api.url, MESA_ELEVENLABS_URL=api.url)
    (pasta / "ferramentas" / "vozes.json").write_text(json.dumps({
        "_motor": "kokoro", "narrador": {"voz": "pm_alex"}, "padrao_npc": {"voz": "pm_santa"},
        "padrao_npc_feminina": {"voz": "pf_dora"}, "Irmã Celeste": {"voz": "pf_dora"}}), encoding="utf-8")
    (pasta / "campanha" / "fala.txt").write_text(
        "[narrador|tenso] A porta range. (pausa) Lá dentro, só o cheiro de cobre.\n"
        "[Irmã Celeste|sussurro] \"Não acenda a luz.\"\n[Vargas|frio] \"Você chegou tarde.\"\n", encoding="utf-8")
    srv = Servidor(pasta, env, grupo=True).abrir()
    aparelhos = {}

    def falar(*args):
        return subprocess.run([sys.executable, str(pasta / "ferramentas" / "falar.py"), *args], cwd=str(pasta),
                              env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)

    def fala(quem="Bia"):
        return (srv.req("GET", "/api/estado", token=T[quem])[1] or {}).get("fala")

    try:
        T = {"Ana": entrar(srv, "Ana", aparelhos, anfitriao=True), "Bia": entrar(srv, "Bia", aparelhos)}
        secao("Voz do Narrador pela internet (OpenAI e ElevenLabs falsas)")
        st, r = srv.req("POST", "/api/config", {"voz_narrador": True, "voz_provedor": "openai",
                                                "chave_openai": "sk-teste", "voz_openai_narrador": "onyx"}, token=T["Ana"])
        check(st == 200, "a anfitriã liga a voz pela OpenAI e cola a chave", r)
        st, cfg = srv.req("GET", "/api/config", token=T["Ana"])
        check("sk-teste" not in txt(cfg) and cfg.get("tem_chave_openai") is True and cfg.get("voz_provedor") == "openai",
              "a chave nunca vai para a página (só o aviso de que existe)", cfg)
        check("sk-teste" not in txt(srv.req("GET", "/api/config", token=T["Bia"])[1]), "convidado também não vê a chave")
        check(srv.req("POST", "/api/config", {"voz_provedor": "local"}, token=T["Bia"])[0] == 403,
              "convidado não troca o motor da voz")
        st, v = srv.req("GET", "/api/vozes-nuvem?provedor=openai", token=T["Ana"])
        check(st == 200 and any(x["id"] == "onyx" for x in v.get("vozes", [])), "a anfitriã vê as vozes da OpenAI", v)
        check(srv.req("GET", "/api/vozes-nuvem?provedor=openai", token=T["Bia"])[0] == 403,
              "convidado não lista as vozes")

        r = falar()
        check(r.returncode == 0 and "internet" in r.stdout, "falar.py manda a fala para a internet, sem esperar", r.stdout + r.stderr)
        check(esperar(lambda: (fala() or {}).get("completa"), 30), "a fala fica pronta", fala())
        f = fala()
        check(len(f.get("partes", [])) == 3 and not f.get("erro"), "cada trecho vira uma parte que os aparelhos tocam em ordem", f)
        fa = fala("Ana")
        check(fa and fa["id"] == f["id"], "a anfitriã e a convidada recebem a mesma fala")
        pedidos = [p for p in api.pedidos if p["caminho"].endswith("/audio/speech")]
        por_texto = {p["corpo"]["input"]: p["corpo"] for p in pedidos}
        narr = next((c for i, c in por_texto.items() if i.startswith("A porta")), {})
        cel = next((c for i, c in por_texto.items() if "acenda" in i), {})
        var = next((c for i, c in por_texto.items() if "tarde" in i), {})
        check(narr.get("voice") == "onyx" and "(pausa)" not in narr.get("input", "") and "…" in narr.get("input", ""),
              "o Narrador fala com a voz escolhida; (pausa) vira reticências e não é lida", narr)
        check("português do Brasil" in narr.get("instructions", "") and "tenso" in narr.get("instructions", ""),
              "a emoção do trecho vai como instrução de interpretação", narr.get("instructions"))
        check(cel.get("voice") in ("coral", "nova", "shimmer", "sage", "alloy") and "sussurr" in cel.get("instructions", ""),
              "NPC feminina ganha voz feminina, sussurrando", cel)
        check(var.get("voice") in ("ash", "echo", "verse", "ballad", "fable"), "NPC sem voz definida ganha uma masculina, diferente da do Narrador", var)
        st, audio = 0, b""
        try:
            with urllib.request.urlopen(srv.base + f["partes"][0], timeout=10) as resp:
                st, audio = resp.status, resp.read()
        except OSError as e:
            audio = str(e).encode()
        check(st == 200 and audio.startswith(b"ID3FALSO"), "o áudio é servido aos aparelhos", audio[:60])
        check(srv.req("GET", "/fala/..%2f..%2fferramentas%2fconfig-interface.json")[0] in (401, 404)
              and srv.req("GET", "/fala/" + "0" * 24 + ".mp3")[0] == 404, "só os áudios da fala são servidos")

        r = falar()
        esperar(lambda: (fala() or {}).get("completa"), 30)
        g = fala()
        check(g["id"] != f["id"], "uma fala nova substitui a anterior em todos os aparelhos")
        falar("--parar")
        h = fala()
        check(h and h["id"] != g["id"] and not h["partes"], "falar.py --parar cala a voz nos aparelhos", h)

        secao("Voz pela ElevenLabs")
        srv.req("POST", "/api/config", {"voz_provedor": "elevenlabs", "chave_elevenlabs": "xi-teste",
                                        "modelo_eleven": "eleven_v3"}, token=T["Ana"])
        st, v = srv.req("GET", "/api/vozes-nuvem?provedor=elevenlabs", token=T["Ana"])
        check([x["id"] for x in v.get("vozes", [])] == ["eleM1", "eleF1", "eleM2"], "a anfitriã vê as vozes da conta dela", v)
        antes = len(api.pedidos)
        r = falar()
        check(esperar(lambda: (fala() or {}).get("completa") and len(fala()["partes"]) == 3, 30), "a fala fica pronta",
              [fala(), r.stdout, r.stderr[-1500:], api.pedidos[antes:]])
        el = {p["corpo"]["text"]: p for p in api.pedidos[antes:] if "/text-to-speech/" in p["caminho"]}
        cel = next((p for i, p in el.items() if "acenda" in i), {})
        narr = next((p for i, p in el.items() if "porta" in i), {})
        check(narr and "/text-to-speech/eleM1" in narr["caminho"] and narr["chave"] == "xi-teste"
              and narr["corpo"]["model_id"] == "eleven_v3",
              "sem voz escolhida, o Narrador usa a primeira masculina da conta, no modelo escolhido", narr)
        check(cel and "/text-to-speech/eleF1" in cel["caminho"] and cel["corpo"]["text"].startswith("[whispers]"),
              "NPC feminina usa a voz feminina; no v3, o sussurro vira marca de emoção", cel)

        secao("Erros da voz")
        srv.req("POST", "/api/config", {"voz_provedor": "openai", "chave_openai": "chave-ruim"}, token=T["Ana"])
        falar()
        check(esperar(lambda: "chave" in ((fala() or {}).get("erro") or ""), 30),
              "chave recusada: os aparelhos recebem o aviso em português", fala())
        srv.req("POST", "/api/config", {"voz_narrador": False}, token=T["Ana"])
        check(fala() is None, "voz desligada: nada toca nos aparelhos")
        r = falar()
        check("DESLIGADA" in r.stdout, "e falar.py avisa o Narrador para não escrever mais fala.txt", r.stdout)
    finally:
        srv.derrubar()
        api.srv.shutdown()
        # os próximos testes do grupo começam com a mesa como nova: ninguém entrou, voz desligada
        for f in (pasta / "ferramentas" / "jogadores-grupo.json", pasta / "campanha" / "fala-nuvem.json"):
            f.unlink(missing_ok=True)


# ---------------------------------------------------------------- página

def testes_pagina():
    secao("Páginas (sintaxe do JavaScript)")
    node = shutil.which("node")
    if not node:
        print("  (pulado: Node.js não instalado)")
        return
    import re
    ferr = RAIZ / "ferramentas"
    for arq in [ferr / "interface.html"] + sorted(ferr.glob("criar-ficha*.html")):
        t = arq.read_text(encoding="utf-8")
        blocos = re.findall(r"<script(?![^>]*src)[^>]*>(.*?)</script>", t, re.S)
        for i, b in enumerate(blocos):
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
                f.write(b)
            r = subprocess.run([node, "--check", f.name], capture_output=True, text=True)
            os.unlink(f.name)
            check(r.returncode == 0, f"{arq.name}: script {i + 1} sem erro de sintaxe", r.stderr)
    for nome in ("glossario.js", "sistema.js"):
        r = subprocess.run([node, "--check", str(ferr / nome)], capture_output=True, text=True)
        check(r.returncode == 0, f"{nome} sem erro de sintaxe", r.stderr)
    # no navegador, os scripts da página dividem o mesmo escopo global: um nome declarado em dois deles
    # (no sistema.js e na interface, por exemplo) quebra a página inteira. Roda-os na ordem, num só escopo.
    escopo = r"""
const fs=require('fs'),vm=require('vm'),path=require('path');
const ferr=process.argv[2],html=fs.readFileSync(path.join(ferr,'interface.html'),'utf8');
const re=/<script([^>]*)>([\s\S]*?)<\/script>/g;let m,erros=[];
while((m=re.exec(html))){const src=(m[1].match(/src="\/?([^"]+)"/)||[])[1];
 const cod=src?(!/^https?:/.test(src)&&fs.existsSync(path.join(ferr,src))?fs.readFileSync(path.join(ferr,src),'utf8'):null):m[2];
 if(cod===null)continue;
 try{vm.runInThisContext(cod,{filename:src||'interface.html'})}catch(e){if(e instanceof SyntaxError)erros.push((src||'interface.html')+': '+e.message)}}
console.log(erros.join('\n'));
"""
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
        f.write(escopo)
    r = subprocess.run([node, f.name, str(ferr)], capture_output=True, text=True, encoding="utf-8")
    os.unlink(f.name)
    check(r.returncode == 0 and not r.stdout.strip(), "glossario.js, sistema.js e a página não repetem nomes globais",
          r.stdout + r.stderr)
    html = (ferr / "interface.html").read_text(encoding="utf-8")
    faltam = sorted(set(re.findall(r"%%([A-Z0-9_]+)%%", html)) - set(sistema.TEXTOS))
    check(not faltam, "todos os textos da página existem no sistema.py", faltam)

    secao("Ficha e dados desenhados como na interface (sistema.js)")
    # os ajudantes da ficha do motor (pontos, caixas, D, grupoHtml, etiquetas) + o sistema.js do jogo
    ini = html.index("/* ---------------- ficha ---------------- */")
    ajudantes = html[ini:html.index("function render(f, cena)", ini)]
    fichas = [sistema.ler_ficha(ficha("Teste Ferido", "Bia", True), "teste.md"),
              sistema.ler_ficha(ficha("Teste Ileso", "Caio"), "teste2.md")]
    saidas = []
    with tempfile.TemporaryDirectory() as tmp:      # uma cópia do rolar.py: o log das rolagens não vai para a sua campanha
        (pathlib.Path(tmp) / "ferramentas").mkdir()
        rolar_tmp = shutil.copy2(ferr / "rolar.py", pathlib.Path(tmp) / "ferramentas" / "rolar.py")
        for args in sistema_teste.ROLAGENS_EXEMPLO:
            r = subprocess.run([sys.executable, str(rolar_tmp), *args], capture_output=True, text=True,
                               encoding="utf-8", env=dict(os.environ, PYTHONIOENCODING="utf-8"))
            saidas.append(r.stdout)
    roteiro = "\n".join([
        (ferr / "glossario.js").read_text(encoding="utf-8"),
        'if (typeof GLOSSARIO === "undefined") globalThis.GLOSSARIO = {};',
        'if (typeof DISCIPLINAS === "undefined") globalThis.DISCIPLINAS = {};',
        'if (typeof dicaDisciplina === "undefined") globalThis.dicaDisciplina = () => "";',
        (ferr / "sistema.js").read_text(encoding="utf-8"),
        'function esc(s) { return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }',
        "let ocultarZeros = true;",
        ajudantes,
        "const FICHAS = " + json.dumps(fichas, ensure_ascii=False) + ";",
        "const SAIDAS = " + json.dumps(saidas, ensure_ascii=False) + ";",
        "const CENA = " + json.dumps({sistema.CAMPO_TEMPO: "sexta, 22h", "Local": "Cais"}, ensure_ascii=False) + ";",
        """const out = { fichas: [], huds: [], topo: cenaTopo(CENA), rolagens: [] };
for (const f of FICHAS) { out.fichas.push(fichaHtml(f, CENA)); out.huds.push(hudPartes(f).filter(Boolean).map(p => p[1])); }
for (const t of SAIDAS) for (const r of lerRolagens(t)) {
  const pecas = pecasRolagem(r);
  out.rolagens.push({ tipo: r.tipo, nome: NOMES_ROL[r.tipo] || r.tipo, info: infoRolagem(r).filter(Boolean),
    faces: pecas.filter(p => p.sep == null && !p.quebra).map(p => [String(rotuloFace(r, p.v, p.extra)), classeDado(r, p.v, p.extra), String(faceAleatoria(r, p.v, p.extra))]),
    res: resultadoRolagem(r) });
}
console.log(JSON.stringify(out));""",
    ])
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
        f.write(roteiro)
    r = subprocess.run([node, f.name], capture_output=True, text=True, encoding="utf-8")
    os.unlink(f.name)
    if not check(r.returncode == 0, "sistema.js desenha a ficha e os dados sem erro", r.stderr):
        return
    out = json.loads(r.stdout)
    check(all("Teste" in h and "undefined" not in h and "NaN" not in h for h in out["fichas"]),
          "a ficha aparece com o nome e sem 'undefined'/'NaN'", [h[:300] for h in out["fichas"]])
    check(all(out["huds"]) and not any("undefined" in x for h in out["huds"] for x in h),
          "o resumo do celular (vitais) aparece", out["huds"])
    check("Cais" in out["topo"], "a cena aparece no topo", out["topo"])
    check(len(out["rolagens"]) >= len(saidas), "cada rolagem do rolar.py vira um cartão de dados",
          [s[:80] for s in saidas])
    check(all(x["faces"] and x["res"].get("cls") for x in out["rolagens"]) and
          not any("undefined" in json.dumps(x, ensure_ascii=False) or "NaN" in json.dumps(x) for x in out["rolagens"]),
          "os dados e o resultado de cada rolagem aparecem certos", out["rolagens"])


CRIAR_FICHA_JS = r"""
// carrega o criar-ficha.html num DOM de mentira, sorteia N personagens inteiros e devolve o markdown de cada um
const fs=require('fs'),vm=require('vm');
const [,,arq,n]=process.argv;
function oco(){const f=function(){return oco()};return new Proxy(f,{get(t,k){
  if(k===Symbol.toPrimitive)return()=>'';if(k===Symbol.iterator)return function*(){};if(k==='length')return 0;
  if(k==='value'||k==='textContent'||k==='innerHTML'||k==='className')return '';if(k==='checked')return false;
  if(k==='then')return undefined;return oco()},set(){return true},apply(){return oco()},construct(){return oco()}})}
const guardado={},pagina={document:oco(),window:globalThis,navigator:{clipboard:oco(),userAgent:''},
  location:{search:'',hash:'',href:'http://x/',origin:'http://x'},fetch:()=>new Promise(()=>{}),
  localStorage:{getItem:k=>guardado[k]??null,setItem:(k,v)=>{guardado[k]=String(v)},removeItem:k=>{delete guardado[k]}},
  alert(){},confirm:()=>true,addEventListener(){},matchMedia:()=>({matches:false,addEventListener(){}}),
  requestAnimationFrame:()=>0,scrollTo(){},getComputedStyle:()=>oco()};
for(const k in pagina)Object.defineProperty(globalThis,k,{value:pagina[k],writable:true,configurable:true});
const html=fs.readFileSync(arq,'utf8'),re=/<script([^>]*)>([\s\S]*?)<\/script>/g;let m;
while((m=re.exec(html)))if(!/src=/.test(m[1]))vm.runInThisContext(m[2],{filename:arq});
const saida=[];
for(let i=0;i<+n;i++){vm.runInThisContext('aleatTudo()');saida.push(vm.runInThisContext('markdown()'));}
console.log(JSON.stringify(saida));
"""


def testes_ficha():
    secao("Leitura da ficha (sistema.py)")
    sistema_teste.testes_ficha(sistema, check)
    modelo = (RAIZ / "personagens" / "ficha-modelo.md").read_text(encoding="utf-8")
    f = sistema.ler_ficha(modelo, "ficha-modelo.md")
    check(f and f.get("nome"), "a ficha-modelo (a que o Narrador copia) é lida", f)
    try:
        sistema.estado_ferimento(f)
        check(True, "a ficha-modelo em branco não quebra o painel de combate")
    except Exception as e:
        check(False, "a ficha-modelo em branco não quebra o painel de combate", e)
    viva = ficha("Teste Viva", "Bia")
    check(not sistema.MORTE.search(viva), "uma ficha sem Situação é de personagem vivo")
    for s in sistema_teste.SITUACOES_FIM:
        check(sistema.MORTE.search(viva.replace("\n\n", f"\n\n- Situação: {s}\n", 1)),
              f"'Situação: {s}' encerra o personagem")
    for s in sistema_teste.SITUACOES_VIVO:
        check(not sistema.MORTE.search(viva.replace("\n\n", f"\n\n- Situação: {s}\n", 1)),
              f"'Situação: {s}' não encerra o personagem")

    secao("Assistente de criação (criar-ficha.html): personagens sorteados entram na mesa")
    node = shutil.which("node")
    if not node:
        print("  (pulado: Node.js não instalado)")
        return
    n = 30
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as js:
        js.write(CRIAR_FICHA_JS)
    r = subprocess.run([node, js.name, str(RAIZ / "ferramentas" / "criar-ficha.html"), str(n)],
                       capture_output=True, text=True, encoding="utf-8")
    os.unlink(js.name)
    if not check(r.returncode == 0, f"o assistente sorteia {n} personagens inteiros sem erro", r.stderr[-600:]):
        return
    fichas = json.loads(r.stdout)
    ruins = [md for md in fichas if "undefined" in md or "NaN" in md or "[object" in md]
    check(not ruins, "nenhuma ficha sai com 'undefined', 'NaN' ou '[object'", [
        ln for md in ruins[:1] for ln in md.splitlines() if "undefined" in ln or "NaN" in ln or "[object" in ln])
    lidas = [sistema.ler_ficha(md, "sorteada.md") for md in fichas]
    check(all(f and f.get("nome") for f in lidas), "a mesa lê todas as fichas do assistente, com o nome")
    problemas = []
    for md, f in zip(fichas, lidas):
        if not f:
            continue
        try:
            sistema.estado_ferimento(f)
            p = sistema_teste.conferir_ficha_criada(f)
        except Exception as e:
            p = [f"erro: {e!r}"]
        if p:
            problemas.append((f.get("nome"), p))
    check(not problemas, "os valores de cada ficha sorteada seguem as regras de criação", problemas[:3])
    check(not any(sistema.MORTE.search(md) for md in fichas), "personagem recém-criado nunca nasce morto")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    inicio = time.time()
    print("Testes da mesa (Narrador falso: não gasta o seu plano; campanha inventada: não toca na sua)")
    secao("Código Python compila")
    for f in sorted((RAIZ / "ferramentas").glob("*.py")):
        r = subprocess.run([sys.executable, "-m", "py_compile", str(f)], capture_output=True, text=True)
        if r.returncode:
            check(False, f"{f.name} compila", r.stderr)
    check(not FALHAS, "todos os arquivos .py de ferramentas/ compilam")
    pasta = montar_mesa()
    try:
        env, _ = preparar_narrador_falso(pasta)
        for etapa in (lambda: testes_de_unidade(pasta, env), testes_pagina, testes_ficha,
                      lambda: testes_voz(pasta, env), lambda: testes_grupo(pasta, env),
                      lambda: testes_solo(montar_solo(pasta), env)):
            try:
                etapa()
            except Exception:
                check(False, "a etapa terminou sem erro inesperado", traceback.format_exc())
    finally:
        for _ in range(10):                  # no Windows, um arquivo pode ficar preso por um instante
            shutil.rmtree(pasta, ignore_errors=True)
            if not pasta.exists():
                break
            time.sleep(0.5)
    print(f"\nRESULTADO: {len(OK)} ok, {len(FALHAS)} falha(s)  ({time.time() - inicio:.0f} s)")
    for f in FALHAS:
        print("  - " + f)
    if not FALHAS:
        print("Tudo certo: a mesa está pronta para jogar.")
    return 1 if FALHAS else 0


def montar_solo(pasta):
    """Depois do grupo: a mesma cópia, com uma ficha para o modo solo."""
    (pasta / "personagens" / "teste-solo.md").write_text(ficha("Teste Solo"), encoding="utf-8")
    (pasta / "campanha" / ".personagem").write_text("teste-solo.md", encoding="utf-8")
    return pasta


if __name__ == "__main__":
    sys.exit(main())
