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


def ficha(nome, jogador="", ferida=False):
    return FICHA.format(nome=nome, jogador=jogador, d1="/" if ferida else " ", d2="/" if ferida else " ")


def montar_mesa():
    """Cópia mínima do programa da mesa + campanha inventada. Devolve a pasta."""
    pasta = pathlib.Path(tempfile.mkdtemp(prefix="vampiro-teste-"))
    (pasta / "ferramentas").mkdir()
    for f in (RAIZ / "ferramentas").iterdir():
        if f.is_file() and f.suffix in (".py", ".html", ".js") or f.name == "vozes.json":
            shutil.copy2(f, pasta / "ferramentas" / f.name)
    shutil.copytree(RAIZ / "modelos", pasta / "modelos")
    shutil.copy2(RAIZ / "CLAUDE.md", pasta / "CLAUDE.md")
    (pasta / "personagens").mkdir()
    shutil.copy2(RAIZ / "personagens" / "ficha-modelo.md", pasta / "personagens" / "ficha-modelo.md")
    camp = pasta / "campanha"
    (camp / "sessoes").mkdir(parents=True)
    (camp / "cronica.md").write_text("# Crônica de teste\n\nRecife, 2026. Campanha inventada para os testes.\n",
                                     encoding="utf-8")
    (camp / "estado-atual.md").write_text(
        "# Estado atual\n\n- Sessão atual: 1\n- Voz: DESLIGADA\n- Trilha sonora: DESLIGADA\n"
        "- Noite no jogo: sexta, 1/1/2027, 22h\n- Local: Cais do Apolo\n- Quem está em cena: todos\n",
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
        self.env["VAMPIRO_PORTA"] = str(self.porta)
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


# ---------------------------------------------------------------- testes sem servidor

def testes_de_unidade(pasta, env):
    ferr = pasta / "ferramentas"
    sys.path.insert(0, str(ferr))
    import rolar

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

    secao("Ferramentas do Narrador (na mesa de teste)")

    def rodar(*args):
        r = subprocess.run([sys.executable, *args], cwd=str(pasta), env=env, capture_output=True, text=True,
                           encoding="utf-8")
        return r.returncode, r.stdout + r.stderr
    rc, out = rodar("ferramentas/rolar.py", "teste", "4", "6", "--jogador", "Bia", "--motivo", "teste")
    check(rc == 0 and "TESTE 4 dados" in out, "rolar.py funciona", out)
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

        secao("Rodada com ação privada, ⚡ FdV e 🎯 especialização")
        srv.req("POST", "/api/declarar", {"texto": "Olho pela janela."}, token=T["Ana"])
        srv.req("POST", "/api/declarar", {"texto": "Ação pública da Bia.", "fdv": True}, token=T["Bia"])
        srv.req("POST", "/api/declarar", {"texto": "PRIVADO-DA-BIA: furto a carteira do Caio", "privado": True,
                                          "esp": True}, token=T["Bia"])
        r, _ = rodada(srv, T, "Caio")
        acao_bia = [a for a in r.get("acoes", []) if a["nome"] == "Bia" and not a["privado"]]
        check(acao_bia and acao_bia[0].get("fdv"), "todos veem o ⚡ na ação pública da Bia", r.get("acoes"))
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
        check("Ação pública da Bia. [se precisar rolar: gasta 1 Força de Vontade]" in pedido,
              "o Narrador recebe o ⚡: rola com FdV sem perguntar", pedido)
        check("furto a carteira do Caio [se precisar rolar: sem Força de Vontade; usa a especialização" in pedido,
              "o Narrador recebe o 🎯 da ação privada", pedido)
        check("Caio acende um cigarro. [se precisar rolar: sem Força de Vontade]" in pedido,
              "sem caixinha marcada: o Narrador sabe que não gasta FdV")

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
        check(bia.get("pj") and bia.get("vit") == "Machucado -1", "a vitalidade da Bia vem da ficha dela", bia)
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

        def enviar(texto):
            r = urllib.request.Request(srv.base + "/api/enviar", data=json.dumps({"texto": texto}).encode(),
                                       method="POST", headers=dict(M, **{"Content-Type": "application/json"}))
            with urllib.request.urlopen(r, timeout=60) as resp:
                return [json.loads(l) for l in resp.read().decode("utf-8").splitlines() if l.strip()]
        evs = enviar("Entro no bar.")
        check("A chuva cai" in txt(evs) and evs[-1].get("tipo") == "fim", "o Narrador responde em fluxo")
        evs = enviar("Ataco com a faca.\n(Se precisar rolar: gasto 1 Força de Vontade.)")
        pedido = (controle / "pedidos.log").read_text(encoding="utf-8").split("=== PEDIDO")[-1]
        check("(Se precisar rolar: gasto 1 Força de Vontade.)" in pedido, "no solo, o ⚡ vai junto da mensagem")
        (controle / "erro.txt").write_text("Error: getaddrinfo ENOTFOUND api.anthropic.com", encoding="utf-8")
        evs = enviar("Corro.")
        (controle / "erro.txt").unlink()
        erro = next((e["texto"] for e in evs if e.get("tipo") == "erro"), "")
        check("internet" in erro, "sem internet: aviso em português", erro)
    finally:
        srv.derrubar()


# ---------------------------------------------------------------- página

def testes_pagina():
    secao("Páginas (sintaxe do JavaScript)")
    node = shutil.which("node")
    if not node:
        print("  (pulado: Node.js não instalado)")
        return
    import re
    for nome in ("interface.html", "criar-ficha.html", "criar-ficha-lobisomem.html"):
        t = (RAIZ / "ferramentas" / nome).read_text(encoding="utf-8")
        blocos = re.findall(r"<script(?![^>]*src)[^>]*>(.*?)</script>", t, re.S)
        for i, b in enumerate(blocos):
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
                f.write(b)
            r = subprocess.run([node, "--check", f.name], capture_output=True, text=True)
            os.unlink(f.name)
            check(r.returncode == 0, f"{nome}: script {i + 1} sem erro de sintaxe", r.stderr)
    r = subprocess.run([node, "--check", str(RAIZ / "ferramentas" / "glossario.js")], capture_output=True, text=True)
    check(r.returncode == 0, "glossario.js sem erro de sintaxe", r.stderr)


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
        for etapa in (lambda: testes_de_unidade(pasta, env), testes_pagina,
                      lambda: testes_grupo(pasta, env), lambda: testes_solo(montar_solo(pasta), env)):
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
