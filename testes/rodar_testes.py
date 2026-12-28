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
import re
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
        if f.is_file() and f.suffix in (".py", ".html", ".js", ".css"):
            shutil.copy2(f, pasta / "ferramentas" / f.name)
    shutil.copy2(RAIZ / "ferramentas" / "icone.ico", pasta / "ferramentas" / "icone.ico")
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
        "# Estado atual\n\n- Sessão atual: 1\n- Trilha sonora: DESLIGADA\n"
        f"- {sistema.CAMPO_TEMPO}: sexta, 1/1/2027, 22h\n- Local: Cais do Apolo\n- Quem está em cena: todos\n",
        encoding="utf-8")
    for nome in ("npcs.md", "locais.md", "pontas-soltas.md"):
        (camp / nome).write_text(f"# {nome}\n", encoding="utf-8")
    (camp / ".trilha-clima").write_text("desligada", encoding="utf-8")     # sem música durante os testes
    for s in (".sessao-grupo", ".sessao-interface"):
        (camp / s).write_text("NOVA", encoding="utf-8")                   # nunca retoma uma conversa de verdade
    config = {"provedor": "claude", "modelo_claude": "sonnet", "esforco": "medium", "senha_grupo": SENHA,
              "chave_anfitriao": CHAVE, "ilustracoes": False,
              "trilha_no_pc": False, "nova_conversa_ao_iniciar": False, "prazo_rodada": 0, "sugestoes": False}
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
               PYTHONIOENCODING="utf-8", PYTHONUTF8="1", MESA_SEM_IMAGENS_LOCAL="1",
               TRILHA_PORTA=str(porta_livre()),     # nunca mexe no tocador de uma mesa de verdade
               MESA_OFICINA=str(pasta / "_oficina"), MESA_OFICINA_OCIOSA="6", MESA_TESTE_OFICINA="0.6")
    for k in ("OPENAI_API_KEY", "DEEPSEEK_API_KEY"):
        env.pop(k, None)                  # nenhuma chave de verdade nos testes (nem para os serviços falsos)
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


def apagar(arq):
    """No Windows, um arquivo que a mesa está lendo naquele instante não se apaga: tenta de novo."""
    for _ in range(25):
        try:
            return arq.unlink(missing_ok=True)
        except PermissionError:
            time.sleep(0.2)
    arq.unlink(missing_ok=True)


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
    secao("Nomes parecidos nas ilustrações (quem vai como referência)")
    N = ["Lázaro da Cruz", "Dona Odete Sá Viana", "João Silva", "João Pereira", "Ana", "Ana Clara"]
    q = interface.quem_aparece
    check(q("Odete pours tea", N) == ["Dona Odete Sá Viana"], "um pedaço do nome que só um tem basta (sem o \"Dona\")")
    check(q("Joao stands at the door", N) == [], "\"João\" sozinho, com dois Joões, não manda a arte de nenhum")
    check(q("Joao Silva and Ana Clara talk", N) == ["João Silva", "Ana Clara"], "o nome inteiro desfaz a dúvida (e \"Ana Clara\" não puxa a \"Ana\")")
    check(q("Ana waves", N) == ["Ana"] and q("Anabela runs", N) == [], "\"Ana\" é a Ana; \"Anabela\" não é ninguém")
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
    preso = pasta / "campanha" / "preso-teste.json"
    preso.write_text("{}", encoding="utf-8")
    aberto = open(preso, "rb")                   # como a cópia de segurança lendo o arquivo neste instante
    threading.Timer(0.4, aberto.close).start()
    try:
        seguro.apagar(preso)
        seguro.apagar(preso)                     # já não existe: sem erro
        erro = None
    except OSError as e:
        erro = e
    check(erro is None and not preso.exists(), "apagar um arquivo que está sendo lido: espera e apaga", erro)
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


def testes_link_no_ar(pasta, env):
    secao("Link público só aparece quando o Cloudflare já o colocou no ar")
    codigo = r"""
import json, threading, time
import interface as I
I.publicar = lambda ev: None
dormir = time.sleep
I.time.sleep = lambda s: dormir(0.02)
class Proc:
    vivo = True
    def poll(self): return None if self.vivo else 1
r = {}
ok = threading.Event()
I.endereco_existe = lambda h: ok.is_set()
p = Proc(); I.tunel.update(url="", proc=p, erro="")
t = threading.Thread(target=I.esperar_no_ar, args=(p, "https://abc.trycloudflare.com")); t.start(); dormir(0.2)
c, v = I.info_celular(""), I.convite(False)
r["espera"] = [c["link"], c["no_ar_espera"], v["links"], v["no_ar_espera"]]
ok.set(); t.join(3)
r["depois"] = [I.info_celular("")["link"].split("?")[0], I.convite(False)["links"], I.tunel["no_ar_espera"]]
ok.clear(); I.tunel.update(url=""); p2 = Proc(); I.tunel["proc"] = p2
t = threading.Thread(target=I.esperar_no_ar, args=(p2, "https://velho.trycloudflare.com")); t.start(); dormir(0.1)
p2.vivo = False; t.join(3)
r["fechou"] = I.tunel["url"]
print("R=" + json.dumps(r))
"""
    res = subprocess.run([sys.executable, "-c", codigo], cwd=str(pasta / "ferramentas"), env=env, capture_output=True,
                         text=True, encoding="utf-8", timeout=120)
    linha = next((l for l in res.stdout.splitlines() if l.startswith("R=")), "")
    if not linha:
        check(False, "teste do link público rodou", (res.stdout + res.stderr)[-800:])
        return
    r = json.loads(linha[2:])
    check(r["espera"] == ["", True, [], True], "enquanto o endereço não existe: sem link no 📱 nem no Convidar, e avisa que está preparando",
          str(r["espera"]))
    check(r["depois"] == ["https://abc.trycloudflare.com/", ["https://abc.trycloudflare.com"], False],
          "quando o endereço passa a existir: o link aparece nos dois", str(r["depois"]))
    check(r["fechou"] == "", "túnel fechado durante a espera: nenhum link velho aparece", repr(r["fechou"]))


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
        st, v = srv.req("POST", "/api/visual", {"arquivo": "teste-ana.md", "acao": "salvar", "descricao": "careca"}, token=T["Bia"])
        check(st == 403, "a Bia não mexe no visual do personagem da Ana", v)
        st, v = srv.req("POST", "/api/visual", {"arquivo": "teste-bia.md", "acao": "salvar",
                                                "descricao": "Olhos verdes e jaqueta jeans."}, token=T["Bia"])
        check(st == 200 and v.get("pode_editar") and "jaqueta" in v.get("descricao", ""), "a Bia descreve a aparência do dela", v)
        st, v = srv.req("GET", "/api/visual?arquivo=teste-bia.md", token=T["Caio"])
        check(st == 200 and not v.get("pode_editar") and "jaqueta" in v.get("descricao", ""),
              "os outros veem o visual, mas não mexem")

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

        secao("Conversa: áudio, reações e \"digitando\"")
        ha = {"Content-Type": "audio/webm"}
        st, r = srv.req("POST", "/api/audio?para=Caio&dur=3", bruto=b"OGGFALSO" * 50, headers=ha, token=T["Bia"])
        check(st == 200, "a Bia manda um áudio só para o Caio", r)
        au = [m for m in rodada(srv, T, "Caio")[1]["mensagens"] if m.get("audio")]
        check(au and au[-1]["quem"] == "cochicho" and au[-1].get("dur") == 3, "o Caio vê o áudio na conversa", au)
        arqa = au[-1]["audio"] if au else "nada"
        st, corpo = srv.req("GET", "/api/audio/" + arqa, token=T["Caio"])
        check(st == 200 and "OGGFALSO" in txt(corpo), "o Caio ouve o áudio", st)
        check(srv.req("GET", "/api/audio/" + arqa, token=T["Ana"])[0] == 404, "nem a anfitriã ouve o áudio que não é para ela")
        check(srv.req("GET", "/api/audio/" + arqa)[0] == 401, "sem entrar na mesa, ninguém baixa o áudio")
        check(not [m for m in rodada(srv, T, "Ana")[1]["mensagens"] if m.get("audio") == arqa],
              "o áudio cochichado não aparece na conversa da Ana")
        check(srv.req("GET", "/api/audio/..%2Fchat-grupo.jsonl", token=T["Caio"])[0] == 404, "o endereço do áudio não abre outros arquivos")
        st, r = srv.req("POST", "/api/audio", bruto=b"x" * 10, headers={"Content-Type": "text/html"}, token=T["Bia"])
        check(st == 400, "arquivo que não é áudio é recusado", r)
        st, r = srv.req("POST", "/api/audio?dur=2", bruto=b"OGGPARATODOS" * 20, headers=ha, token=T["Caio"])
        check(st == 200 and esperar(lambda: "OGGPARATODOS" not in ouv["Ana"].texto() and
                                    any(e.get("msg", {}).get("audio") for e in ouv["Ana"].eventos if e.get("tipo") == "chat"), 5),
              "áudio para todos chega na conversa dos outros", r)
        narr = [m for m in rodada(srv, T, "Ana")[1]["mensagens"] if m.get("quem") == "narrador"]
        alvo = narr[-1]["id"] if narr else ""
        st, r = srv.req("POST", "/api/reagir", {"id": alvo, "emoji": "🔥"}, token=T["Caio"])
        check(st == 200 and esperar(lambda: any(e.get("tipo") == "reacao" and e.get("id") == alvo for e in ouv["Ana"].eventos), 5),
              "o Caio reage à narração e a Ana vê na hora", r)
        check(rodada(srv, T, "Bia")[1].get("reacoes", {}).get(alvo) == {"🔥": ["Caio"]}, "a reação fica guardada",
              rodada(srv, T, "Bia")[1].get("reacoes"))
        srv.req("POST", "/api/reagir", {"id": alvo, "emoji": "🔥"}, token=T["Caio"])
        check(alvo not in rodada(srv, T, "Bia")[1].get("reacoes", {}), "o mesmo emoji de novo tira a reação")
        rod = [m for m in rodada(srv, T, "Ana")[1]["mensagens"] if m.get("quem") == "rodada"]
        if rod:
            st, r = srv.req("POST", "/api/reagir", {"id": rod[-1]["id"] + ":0", "emoji": "😂"}, token=T["Ana"])
            check(st == 200, "dá para reagir a uma ação declarada", r)
        check(srv.req("POST", "/api/reagir", {"id": au[-1]["id"] if au else "x", "emoji": "👍"}, token=T["Ana"])[0] == 400,
              "ninguém reage a um cochicho que não leu")
        check(srv.req("POST", "/api/reagir", {"id": alvo, "emoji": "<b>"}, token=T["Caio"])[0] == 400, "só os emojis da lista")
        srv.req("POST", "/api/digitando", {"onde": "conversa", "estado": "gravando", "para": "Caio"}, token=T["Bia"])
        srv.req("POST", "/api/digitando", {"onde": "cena", "estado": "digitando"}, token=T["Caio"])
        dig = lambda n, quem, est: any(e.get("tipo") == "digitando" and e.get("nome") == quem and e.get("estado") == est
                                       for e in ouv[n].eventos)
        check(esperar(lambda: dig("Caio", "Bia", "gravando"), 5), "o Caio vê \"Bia está gravando áudio\" (para ele)")
        check(esperar(lambda: dig("Ana", "Caio", "digitando"), 5), "a Ana vê \"Caio está digitando\" na cena")
        time.sleep(0.5)
        check(not dig("Ana", "Bia", "gravando"), "o aviso de um cochicho não chega a quem não é o destinatário")

        check(srv.req("POST", "/api/narracao", {"curta": True}, token=T["Bia"])[0] == 403,
              "no grupo, só o anfitrião troca o tamanho da narração")

        secao("Conversa: responder a uma mensagem e reagir com qualquer emoji")
        srv.req("POST", "/api/mesa", {"texto": "MSG-ORIGINAL-BIA"}, token=T["Bia"])
        conv = lambda n: [m for m in rodada(srv, T, n)[1]["mensagens"] if m.get("quem") in ("mesa", "cochicho")]
        orig = next((m for m in reversed(conv("Caio")) if m.get("texto") == "MSG-ORIGINAL-BIA"), {})
        st, r = srv.req("POST", "/api/mesa", {"texto": "RESPOSTA-DO-CAIO", "resp": orig.get("id"), "cid": "abc12345xyz"}, token=T["Caio"])
        ev = lambda n, t: next((e["msg"] for e in ouv[n].eventos if e.get("tipo") == "chat" and e["msg"].get("texto") == t), None)
        check(st == 200 and esperar(lambda: ev("Caio", "RESPOSTA-DO-CAIO"), 5)
              and ev("Caio", "RESPOSTA-DO-CAIO").get("cid") == "abc12345xyz",
              "a mensagem volta na hora com o id do aparelho (a bolha \"enviando\" vira a de verdade)", r)
        guardada = next((m for m in conv("Ana") if m.get("texto") == "RESPOSTA-DO-CAIO"), {})
        check(guardada.get("resp") == orig.get("id") and orig.get("id") and "cid" not in guardada,
              "a resposta fica guardada apontando para a mensagem respondida", guardada)
        srv.req("POST", "/api/mesa", {"texto": "RESP-A-COCHICHO", "resp": au[-1]["id"] if au else "x", "cid": "<script>"}, token=T["Caio"])
        vaz = next((m for m in conv("Ana") if m.get("texto") == "RESP-A-COCHICHO"), {})
        check(vaz and "resp" not in vaz, "responder para todos a um cochicho não cita o cochicho (ninguém lê o que não viu)", vaz)
        check(esperar(lambda: ev("Ana", "RESP-A-COCHICHO"), 5) and "cid" not in ev("Ana", "RESP-A-COCHICHO"),
              "id de aparelho estranho é ignorado")
        st, r = srv.req("POST", "/api/cochichar", {"para": "Bia", "texto": "RESP-COCHICHO-OK", "narrador": False,
                                                   "resp": au[-1]["id"] if au else "x"}, token=T["Caio"])
        ok = next((m for m in conv("Bia") if m.get("texto") == "RESP-COCHICHO-OK"), {})
        check(st == 200 and au and ok.get("resp") == au[-1]["id"], "no cochicho entre os dois, dá para responder ao áudio cochichado", ok)
        st, r = srv.req("POST", "/api/audio?dur=1&resp=" + orig.get("id", "") + "&cid=aud12345", bruto=b"OGGRESP" * 20, headers=ha, token=T["Ana"])
        check(st == 200 and esperar(lambda: any(e.get("tipo") == "chat" and e["msg"].get("cid") == "aud12345"
                                                and e["msg"].get("resp") == orig.get("id") for e in ouv["Bia"].eventos), 5),
              "áudio também responde a uma mensagem", r)
        st, r = srv.req("POST", "/api/reagir", {"id": orig.get("id"), "emoji": "🦄"}, token=T["Caio"])
        check(st == 200 and rodada(srv, T, "Ana")[1].get("reacoes", {}).get(orig.get("id")) == {"🦄": ["Caio"]},
              "reage com um emoji que não está entre os seis de sempre", r)
        for e in ("👨‍👩‍👧", "🇧🇷", "❤️‍🔥", "#️⃣"):
            check(srv.req("POST", "/api/reagir", {"id": orig.get("id"), "emoji": e}, token=T["Bia"])[0] == 200,
                  f"emoji composto aceito: {e}")
        for e in ("a", "👍 x", "😀" * 9, "\u0000", "<b>😀</b>"):
            check(srv.req("POST", "/api/reagir", {"id": orig.get("id"), "emoji": e}, token=T["Bia"])[0] == 400,
                  f"texto que não é emoji é recusado: {e!r}")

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
        T = {"Ana": entrar(srv, "Ana", aparelhos, anfitriao=True)}
        _, h = rodada(srv, T)
        st, ant = srv.req("GET", "/api/historico-anterior", token=T["Ana"])
        juntos = txt(h.get("mensagens")) + txt(ant)
        check("Todos ouvem o sino" in juntos, "a anfitriã vê a cena das rodadas de antes (agora ou na sessão anterior)")
        check("SEGREDO-DA-BIA" not in juntos and "PRIVADO-DA-BIA" not in juntos,
              "mesa recém-aberta, Bia ainda fora: a anfitriã NÃO vê as partes privadas da Bia", juntos[:400])
        T.update(Bia=entrar(srv, "Bia", aparelhos), Caio=entrar(srv, "Caio", aparelhos))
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

        secao("Sessão encerrada: a próxima começa pelo resumo")
        antes = [m for m in rodada(srv, T)[1]["mensagens"] if m.get("quem") in ("narrador", "rodada")]
        (pasta / "campanha" / ".sessao-encerrada").write_text("ontem", encoding="utf-8")
        velho = time.time() - 5 * 3600
        os.utime(pasta / "campanha" / ".sessao-encerrada", (velho, velho))
        _, h = rodada(srv, T)
        check(antes and not [m for m in h["mensagens"] if m.get("quem") in ("narrador", "rodada")] and h.get("tem_anterior"),
              "horas depois do \"Encerrar sessão\", a cena recomeça vazia (o Narrador retoma com um resumo)", len(antes))
        st, ant = srv.req("GET", "/api/historico-anterior", token=T["Caio"])
        check(st == 200 and len(ant.get("mensagens", [])) >= 1 and "SEGREDO-DA-BIA" not in txt(ant),
              "a conversa da sessão anterior continua à vista (botão), sem os segredos dos outros", len(ant.get("mensagens", [])))
        check((pasta / "campanha" / ".sessao-grupo").read_text(encoding="utf-8").strip() == "NOVA",
              "e o Narrador começa uma conversa nova, relendo a campanha")
        st, s1 = srv.req("GET", "/api/sessao-anterior", token=T["Caio"])
        check(st == 200 and s1.get("arquivo", "").startswith("chat-grupo-") and s1.get("mensagens")
              and "SEGREDO-DA-BIA" not in txt(s1) and not [m for m in s1["mensagens"] if m.get("quem") in ("mesa", "cochicho")],
              "\"Mostrar mensagens anteriores\": a sessão encerrada volta (só a cena, sem os segredos dos outros)", s1.get("arquivo"))
        st, s2 = srv.req("GET", "/api/sessao-anterior?antes=" + s1.get("arquivo", ""), token=T["Caio"])
        check(st == 200 and s2.get("arquivo") != s1.get("arquivo") and bool(s1.get("mais")) == bool(s2.get("arquivo")),
              "tocar de novo traz a sessão de antes dela (ou nada, se não houver)", (s1.get("mais"), s2.get("arquivo")))
        check(srv.req("GET", "/api/sessao-anterior?antes=..%2Fconfig.json", token=T["Caio"])[1].get("mensagens") == [],
              "o pedido não abre outros arquivos")

        secao("Retomar sem todos os jogadores")
        (pasta / "personagens" / "teste-zeca.md").write_text(ficha("Teste Zeca", "Zeca"), encoding="utf-8")
        donos_arq = pasta / "campanha" / ".donos-fichas.json"
        donos = json.loads(donos_arq.read_text(encoding="utf-8")) if donos_arq.exists() else {}
        donos["teste-zeca.md"] = "Zeca"
        donos_arq.write_text(json.dumps(donos), encoding="utf-8")
        st, r = srv.req("POST", "/api/abrir-sessao", {}, token=T["Ana"])
        check(st == 200 and r.get("confirmar") and any(a.get("jogador") == "Zeca" for a in r.get("ausentes", [])),
              "falta o Zeca: a mesa pergunta antes de continuar", r)
        check(not rodada(srv, T)[0]["narrando"], "sem a confirmação, o Narrador não começa")
        st, r = srv.req("POST", "/api/abrir-sessao", {"sem_todos": True}, token=T["Ana"])
        check(st == 200 and r.get("ok"), "a anfitriã confirma e a crônica continua sem ele", r)
        check(esperar(lambda: "Ausentes nesta sessão" in ultimo_pedido(controle) and "Teste Zeca" in ultimo_pedido(controle), 15),
              "o Narrador fica sabendo quem faltou e cuida do personagem em segundo plano", ultimo_pedido(controle)[:400])
        esperar(lambda: not rodada(srv, T)[0]["narrando"], 20)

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
    api = ApiOpenAIFalsa()                                     # OpenAI falsa (imagens)
    env = dict(env, MESA_OPENAI_URL=api.url)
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

        secao("Mostrar mensagens anteriores (sessões encerradas)")
        camp = pasta / "campanha"
        linha = lambda q, t: json.dumps({"quem": q, "texto": t, "hora": "2020-01-01 10:00"}, ensure_ascii=False)
        (camp / "chat-20200101-100000.jsonl").write_text(linha("jogador", "SESSAO-UM") + "\n" + linha("narrador", "NARRA-UM"), encoding="utf-8")
        (camp / "chat-20200102-100000.jsonl").write_text(linha("jogador", "SESSAO-DOIS") + "\n" + linha("narrador", "NARRA-DOIS"), encoding="utf-8")
        (camp / "chat-20200103-100000.jsonl").write_text("lixo\n", encoding="utf-8")       # sessão vazia: pulada
        (camp / "chat-grupo-20200104-100000.jsonl").write_text(linha("narrador", "DO-GRUPO"), encoding="utf-8")
        check(srv.req("GET", "/api/historico", headers=M)[1].get("tem_anterior") is True, "a cena sabe que há sessões anteriores")
        st, a1 = srv.req("GET", "/api/sessao-anterior", headers=M)
        check(st == 200 and "NARRA-DOIS" in txt(a1) and "DO-GRUPO" not in txt(a1) and a1.get("data") == "02/01/2020" and a1.get("mais"),
              "o primeiro toque traz a última sessão inteira (pula a vazia; a do grupo não entra)", a1)
        st, a2 = srv.req("GET", "/api/sessao-anterior?antes=" + a1.get("arquivo", ""), headers=M)
        check("SESSAO-UM" in txt(a2) and not a2.get("mais"), "o seguinte traz a anterior a ela, até acabar", a2)
        check(srv.req("GET", "/api/sessao-anterior", headers={"Cf-Ray": "t"})[0] == 401, "pelo link da internet, só com a chave")
        for f in ("chat-20200101-100000", "chat-20200102-100000", "chat-20200103-100000", "chat-grupo-20200104-100000"):
            (camp / (f + ".jsonl")).unlink()

        secao("Lugar e hora no topo (marca [cena: ...])")
        check("LUGAR E HORA NO TOPO" in pedido and "[cena: QUANDO ; ONDE ; LUZ]" in pedido,
              "o Narrador sabe terminar a narração com a marca de lugar e hora")
        (controle / "extra.txt").write_text("[cena: domingo, ~10h ; Quarto de Obadiah {quarto} ; luz cinzenta]", encoding="utf-8")
        evs = enviar("Subo para o quarto.")
        (controle / "extra.txt").unlink()
        cena = lambda: srv.req("GET", "/api/estado", headers=M)[1].get("cena", {})
        tem_luz = "Clima e luz" in sistema.CAMPOS_CENA
        check(cena().get("Local") == "Quarto de Obadiah" and cena().get(sistema.CAMPO_TEMPO) == "domingo, ~10h"
              and (not tem_luz or cena().get("Clima e luz") == "luz cinzenta"),
              "a marca atualiza o lugar e a hora do topo (sem a marca {id} das ilustrações)", cena())
        check("[cena" not in txt(evs) and "Quarto de Obadiah" not in txt(evs), "os jogadores não veem a marca", txt(evs)[-300:])
        (controle / "extra.txt").write_text("[cena: — ; Corredor do segundo andar ; ]", encoding="utf-8")
        enviar("Saio do quarto.")
        (controle / "extra.txt").unlink()
        check(cena().get("Local") == "Corredor do segundo andar" and cena().get(sistema.CAMPO_TEMPO) == "domingo, ~10h",
              "campo vazio na marca não apaga o que já estava", cena())
        check("sem a marca [cena" not in ultimo_pedido(controle), "com a marca, nada de lembrete")
        enviar("Espero.")
        enviar("Continuo esperando.")
        check("sem a marca [cena" in ultimo_pedido(controle), "narração sem a marca: a mesa lembra o Narrador na próxima")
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
        check("Descrição visual" in ultimo_pedido(controle) or "aparência física" in
              (controle / "pedidos.log").read_text(encoding="utf-8"), "na criação, o Narrador oferece descrever a aparência")

        secao("🎨 Visual do personagem e ilustrações pela OpenAI (falsa)")
        cfg_arq = pasta / "ferramentas" / "config-interface.json"
        cfg = json.loads(cfg_arq.read_text(encoding="utf-8"))
        cfg.pop("chave_openai", None)                          # sem chave, para o teste a seguir
        cfg_arq.write_text(json.dumps(cfg), encoding="utf-8")
        arq = "criada-solo.md"
        nome_pers = (srv.req("GET", "/api/estado")[1].get("ficha") or {}).get("nome", "")
        st, v = srv.req("POST", "/api/visual", {"arquivo": arq, "acao": "retrato", "descricao": "cabelo ruivo"}, headers=M)
        check(st == 400 and "chave da OpenAI" in v.get("erro", ""), "sem a chave da OpenAI, o retrato não sai (e diz o porquê)", v)
        check(srv.req("POST", "/api/visual", {"arquivo": arq, "acao": "salvar"})[0] == 403,
              "outro site aberto no navegador não mexe no visual")
        st, r = srv.req("POST", "/api/config", {"ilustracoes": True, "gerador_imagens": "openai", "chave_openai_img": "sk-teste",
                                                "qualidade_imagens": "low"}, headers=M)
        check(st == 200 and r["config"].get("tem_chave_openai") and "sk-teste" not in txt(r), "a OpenAI vira o gerador de imagens", r)
        desc = "Mulher de 30 anos, cabelo ruivo curto, cicatriz no queixo, casaco de couro verde."
        st, v = srv.req("POST", "/api/visual", {"arquivo": arq, "acao": "retrato", "descricao": desc}, headers=M)
        check(st == 200 and v.get("gerando") == "retrato", "o jogador descreve a aparência e pede o retrato", v)
        check(f"## Descrição visual\n\n{desc}" in (pasta / "personagens" / arq).read_text(encoding="utf-8"),
              "a descrição entra na ficha (o Narrador lê)")
        vis = lambda: srv.req("GET", "/api/visual?arquivo=" + arq, headers=M)[1]
        check(esperar(lambda: vis().get("retrato") and not vis().get("gerando"), 20), "o retrato fica pronto", vis())
        prr = [x for x in api.pedidos if x["caminho"].endswith("/images/generations")][-1]["corpo"]["prompt"]
        check("Exactly one person" in prr and "faces the viewer from the front" in prr and "waist-up" in prr
              and "turnaround" not in prr.replace("no turnaround", ""),
              "uma imagem só do personagem, de frente (sem vários ângulos nem expressões)", prr[:300])
        ger = [x for x in api.pedidos if x["caminho"].endswith("/images/generations")]
        check(len(ger) >= 2 and ger[0]["corpo"]["model"] == "gpt-image-2.6-flare" and ger[-1]["corpo"]["model"] != "gpt-image-2.6-flare"
              and ger[-1]["corpo"]["size"] == "1024x1536" and desc in ger[-1]["corpo"]["prompt"]
              and ger[-1]["corpo"]["quality"] == "low",
              "sem acesso ao modelo mais novo, a mesa tenta o seguinte; retrato em pé, com a descrição", [g["corpo"] for g in ger])
        primeiro = vis()["retrato"]
        check(primeiro and not primeiro.startswith("/"), "o endereço da arte é relativo (funciona pelo menu principal)", primeiro)
        with urllib.request.urlopen(srv.base + "/" + primeiro.lstrip("/"), timeout=10) as resp:
            check(resp.read().startswith(b"\xff\xd8"), "o retrato é servido como imagem")
        srv.req("POST", "/api/visual", {"arquivo": arq, "acao": "retrato", "enquadramento": "corpo"}, headers=M)
        check(esperar(lambda: vis().get("retrato") not in ("", primeiro) and not vis().get("gerando"), 20)
              and "full-body framing" in [x for x in api.pedidos if x["caminho"].endswith("/images/generations")][-1]["corpo"]["prompt"]
              and vis().get("enquadramento") == "corpo", "o jogador escolhe o enquadramento (corpo inteiro)", vis())
        check(esperar(lambda: vis().get("retrato") not in ("", primeiro) and not vis().get("gerando"), 20)
              and srv.req("GET", "/" + primeiro.lstrip("/"))[0] == 404, "não gostou: gera outro (o anterior é apagado)", vis())
        srv.req("POST", "/api/visual", {"arquivo": arq, "acao": "conceito"}, headers=M)
        check(esperar(lambda: vis().get("conceito") and not vis().get("gerando"), 20), "confirmado: a arte do personagem fica pronta", vis())
        ed = [x for x in api.pedidos if x["caminho"].endswith("/images/edits")]
        corpo = ed[-1]["corpo"]["multipart"] if ed else b""
        check(b'name="image[]"' in corpo and b"JPEGFALSO" in corpo and b"turnaround" in corpo and b'name="quality"\r\n\r\nhigh' in corpo,
              "a arte do personagem parte do retrato confirmado (vários ângulos e expressões)", corpo[:400])
        (controle / "extra.txt").write_text(f"[ilustração: {nome_pers} stands under a broken streetlamp in the rain]", encoding="utf-8")
        evs = enviar("Olho em volta.")
        (controle / "extra.txt").unlink()
        check("arte de referência" in ultimo_pedido(controle), "o Narrador sabe usar o nome dos personagens nas ilustrações")
        m = re.search(r"⟦img:([0-9a-f]{12})⟧", txt(evs))
        est = lambda: srv.req("GET", f"/imagens/{m.group(1)}.estado")[1] if m else {}
        check(m and esperar(lambda: est().get("pronta"), 20) and est().get("tipo") == "jpg",
              "a ilustração da cena sai pela OpenAI", (est(), txt(evs)[-300:]))
        pag = srv.req("GET", "/")[1]
        check(f'class="tom-{sistema.TOM_IMAGEM}"' in pag and "%%TOM" not in pag,
              f"as ilustrações aparecem no tom da mesa ({sistema.TOM_IMAGEM})")
        ed = [x for x in api.pedidos if x["caminho"].endswith("/images/edits")]
        corpo = ed[-1]["corpo"]["multipart"] if ed else b""
        check(f"image 1 is {nome_pers}".encode() in corpo and b"streetlamp" in corpo,
              "o personagem que aparece na cena vai com a arte dele como referência", corpo[:600])
        secao("🎨 Retrato pela ficha e cartão minimizável")
        resumo = srv.req("GET", "/api/visual?arquivo=" + arq, headers=M)[1]
        check(resumo.get("da_ficha") is True, "a ficha criada já diz o bastante para desenhar", resumo)
        antes = len(api.pedidos)
        st, v = srv.req("POST", "/api/visual", {"arquivo": arq, "acao": "retrato", "descricao": ""}, headers=M)
        check(st == 200 and v.get("gerando") == "retrato", "sem descrição, o retrato sai pela ficha", v)
        check(esperar(lambda: vis().get("retrato") and not vis().get("gerando"), 20), "o retrato pela ficha fica pronto", vis())
        novos = [x for x in api.pedidos[antes:] if x["caminho"].endswith("/images/generations")]
        pr = novos[-1]["corpo"]["prompt"] if novos else ""
        check("Character sheet" in pr and "Appearance details from the player" not in pr
              and not re.search(r"Jogador:|Experi[êe]ncia:", pr), "o pedido leva o resumo da ficha (sem números nem o jogador)", pr[:500])
        st, v = srv.req("POST", "/api/visual", {"arquivo": arq, "acao": "salvar", "descricao": "olho esquerdo azul"}, headers=M)
        srv.req("POST", "/api/visual", {"arquivo": arq, "acao": "retrato"}, headers=M)
        esperar(lambda: not vis().get("gerando"), 20)
        novos = [x for x in api.pedidos[antes:] if x["caminho"].endswith("/images/generations")]
        pr = novos[-1]["corpo"]["prompt"] if novos else ""
        check("Character sheet" in pr and "olho esquerdo azul" in pr and "take precedence" in pr,
              "com detalhes extras, vão a ficha e os detalhes (que mandam se discordarem)", pr[:600])
        check('data-v="minimizar"' in pag or "minimizar" in pag, "o cartão do visual tem o botão de minimizar")
        secao("🎭 Arte dos NPCs")
        check("arte-npcs.md" in ultimo_pedido(controle), "o Narrador sabe registrar a aparência dos NPCs relevantes")
        (pasta / "campanha" / "arte-npcs.md").write_text(
            "# Arte dos NPCs\n\n## Dona Odete Sá Viana\nMulher de uns 60 anos, cabelo branco preso num coque, xale azul, "
            "voz calma, anel de prata.\n", encoding="utf-8")
        npcs = lambda: srv.req("GET", "/api/npcs", headers=M)[1]
        enviar("Entro na sala.")                    # fim da resposta: a mesa confere os NPCs registrados
        check(esperar(lambda: (npcs().get("npcs") or [{}])[0].get("conceito"), 20), "no fim da resposta, a mesa desenha a arte do NPC sozinha", npcs())
        ger = [x for x in api.pedidos if x["caminho"].endswith("/images/generations")]
        check("Dona Odete" in ger[-1]["corpo"]["prompt"] and "turnaround" in ger[-1]["corpo"]["prompt"],
              "a arte do NPC é uma folha de concept art com a aparência dele", ger[-1]["corpo"]["prompt"][:300])
        (controle / "extra.txt").write_text("[ilustração: Odete pours tea by the window, candlelight]", encoding="utf-8")
        evs = enviar("Aceito o chá.")
        (controle / "extra.txt").unlink()
        m = re.search(r"⟦img:([0-9a-f]{12})⟧", txt(evs))
        check(m and esperar(lambda: srv.req("GET", f"/imagens/{m.group(1)}.estado")[1].get("pronta"), 20), "a cena com o NPC sai")
        ed = [x for x in api.pedidos if x["caminho"].endswith("/images/edits")]
        corpo = ed[-1]["corpo"]["multipart"] if ed else b""
        check("image 1 is Dona Odete Sá Viana".encode() in corpo, "o NPC citado só pelo nome vai com a arte dele como referência", corpo[:500])
        n0 = npcs()["npcs"][0]
        check(n0["id"] == "dona-odete-sa-viana" and "## Dona Odete Sá Viana {dona-odete-sa-viana}" in
              (pasta / "campanha" / "arte-npcs.md").read_text(encoding="utf-8"), "a mesa dá um id fixo ao NPC sem id", n0)
        check("dona-odete-sa-viana = Dona Odete Sá Viana" in ultimo_pedido(controle) and "| quem:" in ultimo_pedido(controle),
              "o Narrador recebe a lista de ids de quem tem arte", ultimo_pedido(controle)[-800:])
        (controle / "extra.txt").write_text("[ilustração: an old woman and a young man share tea | quem: dona-odete-sa-viana, "
                                            f"criada-solo, fantasma]", encoding="utf-8")
        evs = enviar("Bebo o chá.")
        (controle / "extra.txt").unlink()
        m = re.search(r"⟦img:([0-9a-f]{12})⟧", txt(evs))
        esperar(lambda: srv.req("GET", f"/imagens/{m.group(1)}.estado")[1].get("pronta"), 20) if m else None
        ed = [x for x in api.pedidos if x["caminho"].endswith("/images/edits")]
        corpo = ed[-1]["corpo"]["multipart"] if ed else b""
        check(b"image 1 is Dona Odete" in corpo and f"image 2 is {nome_pers}".encode() in corpo and b"quem:" not in corpo,
              "pelos ids, vão as artes de quem aparece, mesmo sem o nome no texto (id que não existe é ignorado)", corpo[:600])
        st, r = srv.req("POST", "/api/npc", {"id": n0["id"], "nome": "Odete, a Matriarca", "acao": "salvar",
                                             "descricao": n0["descricao"]}, headers=M)
        check(st == 200 and r["npcs"][0]["id"] == n0["id"] and r["npcs"][0]["nome"] == "Odete, a Matriarca"
              and r["npcs"][0]["conceito"] and not r["npcs"][0]["desatualizada"],
              "renomear o NPC mantém o id e a arte", r)
        primeira = npcs()["npcs"][0]["conceito"]
        st, r = srv.req("POST", "/api/npc", {"id": n0["id"], "acao": "refazer",
                                             "descricao": "Mulher de uns 70 anos, cabelo branco curto, xale vermelho, bengala de madeira."}, headers=M)
        check(st == 200, "o anfitrião muda a aparência do NPC", r)
        check("xale vermelho" in (pasta / "campanha" / "arte-npcs.md").read_text(encoding="utf-8"),
              "a aparência nova volta para o arte-npcs.md (o Narrador lê)")
        check(esperar(lambda: npcs()["npcs"][0]["conceito"] not in ("", primeira) and not npcs()["npcs"][0]["gerando"], 20),
              "e a arte é refeita", npcs())
        st, r = srv.req("POST", "/api/npc", {"id": n0["id"], "acao": "apagar"}, headers=M)
        check(st == 200 and not r["npcs"], "o anfitrião tira um NPC da lista", r)
    finally:
        srv.derrubar()


# ---------------------------------------------------------------- OpenAI falsa (imagens)

class ApiOpenAIFalsa:
    """Imita a API de imagens da OpenAI (/images/generations e /images/edits): devolve um "JPEG" com o caminho dentro."""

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

            def do_POST(self):
                bruto = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                if "/images/edits" in self.path:                  # multipart: guarda o corpo cru
                    corpo = {"multipart": bruto}
                else:
                    corpo = json.loads(bruto or b"{}")
                chave = self.headers.get("Authorization", "").replace("Bearer ", "")
                api.pedidos.append({"caminho": self.path, "corpo": corpo, "chave": chave})
                if chave != "sk-teste":
                    self.responder(401, b'{"error":{"message":"Incorrect API key"}}')
                    return
                if "/images/" in self.path:
                    import base64  # noqa: PLC0415
                    modelo = corpo.get("model") if isinstance(corpo.get("model"), str) else ""
                    if modelo == "gpt-image-2.6-flare":           # a conta "não tem" o mais novo: a mesa tenta o próximo
                        self.responder(400, b'{"error":{"message":"The model gpt-image-2.6-flare does not exist or you do not have access to it."}}')
                        return
                    jpeg = b"\xff\xd8\xff\xe0JPEGFALSO" + self.path.encode() + b"\0" * 3000
                    self.responder(200, json.dumps({"data": [{"b64_json": base64.b64encode(jpeg).decode()}]}).encode())
                    return
                self.responder(404, b'{"error":{"message":"not found"}}')

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/v1"


def testes_config_openai(pasta, env):
    srv = Servidor(pasta, env, grupo=True).abrir()
    aparelhos = {}
    cfg_arq = pasta / "ferramentas" / "config-interface.json"
    try:
        T = {"Ana": entrar(srv, "Ana", aparelhos, anfitriao=True), "Bia": entrar(srv, "Bia", aparelhos)}
        secao("Chave da OpenAI (imagens) e a voz do Narrador, que saiu da mesa")
        cfg = json.loads(cfg_arq.read_text(encoding="utf-8"))
        cfg.update(voz_narrador=True, voz_provedor="elevenlabs", chave_elevenlabs="xi-velha")   # config de antes
        cfg_arq.write_text(json.dumps(cfg), encoding="utf-8")
        st, r = srv.req("POST", "/api/config", {"chave_openai_img": "sk-teste"}, token=T["Ana"])
        check(st == 200, "a anfitriã cola a chave da OpenAI em ⚙ → Ilustrações", r)
        pub = srv.req("GET", "/api/config", token=T["Ana"])[1]
        check("sk-teste" not in txt(pub) and pub.get("tem_chave_openai") is True, "a página só sabe que a chave existe", pub)
        salvo = json.loads(cfg_arq.read_text(encoding="utf-8"))
        check(salvo.get("chave_openai") == "sk-teste" and not any(k.startswith("voz_") or "eleven" in k for k in salvo),
              "a chave fica guardada e as opções antigas da voz somem da configuração", salvo)
        check(srv.req("POST", "/api/config", {"chave_openai_img": "sk-outra"}, token=T["Bia"])[0] == 403,
              "convidado não troca a chave")
        pag = srv.req("GET", "/")[1]
        check("cfgVoz" not in pag and "VOZ." not in pag and "cfgMic\"" not in pag, "a página não tem mais a voz do Narrador nem o microfone F9")
        for nome in ("falar.py", "voz_nuvem.py", "voz_servidor.py", "voz_marcas.py", "microfone.py", "preferencias.py"):
            check(not (pasta / "ferramentas" / nome).exists(), f"{nome} saiu da mesa")
        check(pub.get("gerador_imagens") == "pollinations", "sem o modelo offline instalado, quem desenha é o Pollinations", pub)
        st, r = srv.req("POST", "/api/npc", {"nome": "Fulano", "acao": "salvar", "descricao": "x" * 30}, token=T["Bia"])
        check(st == 403, "convidado não mexe na arte dos NPCs", r)
        check(srv.req("GET", "/api/npcs", token=T["Bia"])[0] == 200, "mas vê a lista")
        secao("Botão 🎤: Whisper do PC por padrão")
        check(pub.get("microfone_pc") is True and "cfgMicPC" in pag, "por padrão o 🎤 transcreve no PC do anfitrião", pub)
        check(srv.req("POST", "/api/config", {"microfone_pc": False}, token=T["Ana"])[0] == 200, "a anfitriã troca para o navegador")
        st, r = srv.req("POST", "/api/transcritor", {"preparar": True}, token=T["Bia"])
        check(st == 200 and r.get("disponivel") is False, "aí o 🎤 de todos usa o reconhecimento do navegador", r)
        srv.req("POST", "/api/config", {"microfone_pc": True}, token=T["Ana"])
    finally:
        srv.derrubar()
        cfg = json.loads(cfg_arq.read_text(encoding="utf-8"))
        cfg.pop("chave_openai", None)
        cfg.pop("microfone_pc", None)
        cfg_arq.write_text(json.dumps(cfg), encoding="utf-8")
        (pasta / "ferramentas" / "jogadores-grupo.json").unlink(missing_ok=True)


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
    pag = (ferr / "interface.html").read_text(encoding="utf-8")
    check(pag.count("<!--CATALOGO-->") == 1 and pag.index("<!--CATALOGO-->") > pag.rindex("</script>"),
          "o catálogo carrega depois da página, de quem usa as funções")
    for nome in ("glossario.js", "sistema.js", "catalogo.js", *(["evolucao.js"] if (ferr / "evolucao.js").exists() else [])):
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
    do_motor = {"TOM_IMAGEM", "TOM_TEXTO"}                      # o motor preenche (vêm do TOM_IMAGEM do sistema.py)
    faltam = sorted(set(re.findall(r"%%([A-Z0-9_]+)%%", html)) - set(sistema.TEXTOS) - do_motor)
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
    check(not any(x["res"].get("txt", "").startswith("Vence ") for x in out["rolagens"]),
          "quem ganha vem antes: 'Fulano vence'", [x["res"] for x in out["rolagens"]])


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


def sortear_fichas(node, n):
    """N personagens inteiros sorteados pelo criar-ficha.html: (fichas, erro)."""
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as js:
        js.write(CRIAR_FICHA_JS)
    r = subprocess.run([node, js.name, str(RAIZ / "ferramentas" / "criar-ficha.html"), str(n)],
                       capture_output=True, text=True, encoding="utf-8")
    os.unlink(js.name)
    return (json.loads(r.stdout), "") if r.returncode == 0 else ([], r.stderr)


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
    fichas, erro = sortear_fichas(node, n)
    if not check(fichas, f"o assistente sorteia {n} personagens inteiros sem erro", erro[-600:]):
        return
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
        for etapa in (lambda: testes_de_unidade(pasta, env), testes_pagina, testes_ficha, testes_dado_em_segredo, testes_trilha_nao_emudece, testes_lembrar, testes_evolucao, testes_upar,
                      lambda: testes_config_openai(pasta, env), lambda: testes_link_no_ar(pasta, env),
                      lambda: testes_grupo(pasta, env),
                      lambda: testes_solo(montar_solo(pasta), env),
                      lambda: testes_perfil_e_oneshot(pasta, env),
                      lambda: testes_conversa_longa(pasta, env, pathlib.Path(env["FAKE_DIR"])),
                      lambda: testes_escolhas(pasta, env, pathlib.Path(env["FAKE_DIR"])),
                      lambda: testes_despedida(pasta, env, pathlib.Path(env["FAKE_DIR"])),
                      lambda: testes_catalogo(pasta, env),
                      lambda: testes_som_no_lugar_certo(pasta, env),
                      lambda: testes_upar_mesa(pasta, env),
                      lambda: testes_oficina(pasta, env),
                      lambda: testes_primeira_abertura(pasta, env)):
            try:
                etapa()
            except Exception:
                check(False, "a etapa terminou sem erro inesperado", "..." + traceback.format_exc()[-290:])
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


def testes_primeira_abertura(pasta, env):
    """Mesa recém-baixada, aberta direto pelo menu: ainda não tem a pasta campanha/."""
    secao("Primeira abertura da mesa")
    camp = pasta / "campanha"
    for rodada in ("sem a pasta campanha/", "com a campanha em andamento"):
        if rodada.startswith("sem"):
            shutil.rmtree(camp)
        else:
            (camp / "cronica.md").write_text("- Nome da crônica: Em andamento\n", encoding="utf-8")
        srv = Servidor(pasta, dict(env, MESA_HUB="1"), grupo=False)
        try:
            srv.abrir()
            st, c = srv.req("GET", "/api/cronicas")
            check(st == 200 and (camp / "cronica.md").exists() and (camp / "sessoes").is_dir(), f"a mesa abre {rodada}", c)
            for pag in ("/", "/criar-ficha.html"):
                icones = re.findall(r'<link rel="icon" href="(favicon\.ico\?v=\d+)"', srv.req("GET", pag)[1])
                check(len(icones) == 1, f"a aba do navegador mostra o ícone da mesa ({pag})", icones)
            with urllib.request.urlopen(srv.base + "/favicon.ico?v=1", timeout=10) as resp:
                check(resp.read() == (pasta / "ferramentas" / "icone.ico").read_bytes(), "o ícone da aba é o mesmo do atalho")
        except RuntimeError as e:
            check(False, f"a mesa abre {rodada}", e)
        finally:
            srv.derrubar()
    check("Em andamento" in (camp / "cronica.md").read_text(encoding="utf-8"), "abrir a mesa não mexe na campanha que já existe")


def testes_conversa_longa(pasta, env, controle):
    """A conversa que cresce demais é trocada por uma nova no meio da sessão, sem o jogador notar; e a aba Dúvidas
    recomeça a cada abertura da mesa."""
    secao("Conversa longa renovada, dúvidas novas a cada abertura e consumo")
    camp = pasta / "campanha"
    (camp / ".sessao-duvidas-solo").write_text("conversa-de-ontem", encoding="utf-8")
    (camp / "duvidas-solo.jsonl").write_text(json.dumps({"quem": "jogador", "texto": "PERGUNTA-DE-ONTEM"}) + "\n", encoding="utf-8")
    (pasta / "consumo.log").unlink(missing_ok=True)
    (camp / "combate.json").unlink(missing_ok=True)
    srv = Servidor(pasta, dict(env, MESA_LIMITE_CONVERSA="1000"), grupo=False).abrir()
    pedidos = lambda: (controle / "pedidos.log").read_text(encoding="utf-8").split("=== PEDIDO")

    def enviar(texto, rota="/api/enviar"):
        r = urllib.request.Request(srv.base + rota, data=json.dumps({"texto": texto}).encode(), method="POST",
                                   headers={"X-Mesa": "1", "Content-Type": "application/json"})
        with urllib.request.urlopen(r, timeout=90) as resp:
            return [json.loads(l) for l in resp.read().decode("utf-8").splitlines() if l.strip()]
    try:
        enviar("O que é um teste?", "/api/duvida")
        p = pedidos()[-1]
        check("--resume" not in p and "PERGUNTA-DE-ONTEM" in p, "a aba Dúvidas recomeça ao abrir a mesa e só lembra das últimas perguntas")
        enviar("E o crítico?", "/api/duvida")
        check("--resume sessao-falsa" in pedidos()[-1], "com a mesa aberta, as dúvidas continuam a mesma conversa")
        enviar("PRIMEIRA-FALA")
        antes = len(pedidos())
        enviar("SEGUNDA-FALA")
        check("--resume sessao-falsa" in pedidos()[-1] and len(pedidos()) == antes + 1, "conversa curta: segue a mesma")
        (controle / "tokens.txt").write_text("5000")
        (camp / "combate.json").write_text(json.dumps({"turno": 1, "ordem": [{"nome": "Capanga", "ini": 9}], "vez": 0}), encoding="utf-8")
        (controle / "tokens.txt").write_text("1200")
        enviar("GOLPE-NO-COMBATE")
        time.sleep(1.5)
        check("NÃO narre" not in pedidos()[-1], "em combate, a renovação espera")
        (camp / "combate.json").unlink()
        (controle / "tokens.txt").write_text("5000")
        evs = enviar("FALA-LONGA")
        check(evs[-1].get("tipo") == "fim", "a resposta chega normalmente")
        (controle / "tokens.txt").write_text("20")
        evs = enviar("FALA-SEGUINTE")                 # manda enquanto o Narrador ainda anota: espera a vez
        p = pedidos()
        check("NÃO narre" in p[-2] and "--resume" in p[-2], "ao passar do limite, o Narrador anota tudo na conversa antiga")
        check("--resume" not in p[-1] and "FALA-LONGA" in p[-1] and "MESMA sessão" in p[-1] and p[-1].rstrip().endswith("FALA-SEGUINTE"),
              "e a mensagem seguinte abre uma conversa nova com as últimas falas", p[-1][-300:])
        check(any("A chuva cai" in str(e) for e in evs), "sem o jogador precisar repetir nada")
        chat = (camp / "chat.jsonl").read_text(encoding="utf-8")
        check("NÃO narre" not in chat and "FALA-LONGA" in chat, "nada disso aparece na tela, e o histórico continua")
        enviar("DEPOIS")
        check("--resume" in pedidos()[-1] and "MESMA sessão" not in pedidos()[-1], "depois, a conversa nova segue normal")
        linhas = [json.loads(l) for l in (pasta / "consumo.log").read_text(encoding="utf-8").splitlines()]
        check({"cena", "duvidas"} <= {l["tipo"] for l in linhas} and linhas[-1]["custo"] == 0.01, "o consumo de cada resposta fica anotado")
    finally:
        (controle / "tokens.txt").unlink(missing_ok=True)
        srv.derrubar()


def enviar_solo(srv, texto):
    """Uma mensagem na mesa solo. Devolve os eventos do fluxo."""
    r = urllib.request.Request(srv.base + "/api/enviar", data=json.dumps({"texto": texto}).encode(), method="POST",
                               headers={"X-Mesa": "1", "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=90) as resp:
        return [json.loads(l) for l in resp.read().decode("utf-8").splitlines() if l.strip()]


def testes_escolhas(pasta, env, controle):
    """Botões: as opções que o Narrador oferece e as 3 sugestões de ação (cada jogador liga a sua e só vê a sua)."""
    secao("Opções do Narrador e sugestões de ação")
    M, extra = {"X-Mesa": "1"}, controle / "extra.txt"
    for f in (pasta / "campanha").glob("chat*.jsonl"):
        f.unlink()
    srv = Servidor(pasta, env, grupo=False).abrir()
    ultima = lambda: srv.req("GET", "/api/historico")[1]["mensagens"][-1]
    try:
        extra.write_text("Qual época?\n[opções: Anos 1920 ; Dias de hoje; ; Anos 1920]\nE o tom?\n[Opcoes: Horror ; Investigação]", encoding="utf-8")
        evs = enviar_solo(srv, "OPCOES")
        fluxo = "".join(e.get("texto", "") for e in evs if e.get("tipo") == "texto")
        check("⟦op:Anos 1920¦Dias de hoje⟧" in fluxo and "⟦op:Horror¦Investigação⟧" in fluxo and "[op" not in fluxo.lower(),
              "as opções do Narrador chegam prontas para virar botões, sem repetidas", fluxo)
        extra.write_text("Época?\n[opções: A ; B]\n[cena: hoje ; Cais ; noite]\n[opções: C ; D]\n[sugestões: x ; y ; z] Fim.", encoding="utf-8")
        fluxo = "".join(e.get("texto", "") for e in enviar_solo(srv, "MARCAS-JUNTAS") if e.get("tipo") == "texto")
        check("⟦op:A¦B⟧" in fluxo and "⟦op:C¦D⟧" in fluxo and not re.search(r"\[(op|sug|cena)", fluxo) and "Fim." in fluxo,
              "várias marcas no mesmo pedaço: todas são tratadas, na ordem", fluxo)
        p = ultimo_pedido(controle)
        check("BOTÕES DE ESCOLHA" in p and "sugestões de ação ligadas" not in p, "desligadas, a mesa não pede sugestões")
        check("sugestoes" not in ultima(), "e nada fica guardado")
        extra.write_text("[sugestões: abro a porta ; escuto atrás dela ; grito ; quarta]", encoding="utf-8")
        evs = enviar_solo(srv, "SEM-PEDIR")
        check(not any(e.get("tipo") == "sugestoes" for e in evs) and "abro a porta" not in txt(evs),
              "sugestão que ninguém pediu some do texto")
        srv.req("POST", "/api/config", {"esforco": "low"}, headers=M)
        st, r = srv.req("POST", "/api/config", {"sugestoes": True}, headers=M)
        check(r["config"]["esforco"] == "low", "mudar só uma opção não mexe no esforço do Narrador", r["config"].get("esforco"))
        check(st == 200 and r["config"]["sugestoes"] is True, "⚙ → Jogo liga as sugestões", r)
        check(r["config"]["sugestoes_avisado"] is False, "quem ainda não viu recebe o aviso das sugestões")
        r = srv.req("POST", "/api/config", {"sugestoes_avisado": True}, headers=M)[1]
        check(r["config"]["sugestoes_avisado"] is True and r["config"]["sugestoes"] is True, "o aviso só aparece uma vez", r)
        evs = enviar_solo(srv, "COM-SUGESTOES")
        sug = [e for e in evs if e.get("tipo") == "sugestoes"]
        check(len(sug) == 1 and sug[0]["lista"] == ["abro a porta", "escuto atrás dela", "grito"], "chegam 3 sugestões, à parte", sug)
        check("[sugest" not in "".join(e.get("texto", "") for e in evs if e.get("tipo") == "texto").lower(), "e nunca no texto da narração")
        check("sugestões de ação ligadas. Termine com" in ultimo_pedido(controle), "o Narrador recebe o pedido")
        check(ultima().get("sugestoes") == ["abro a porta", "escuto atrás dela", "grito"], "ao reabrir a página, elas continuam lá")
        extra.write_text("Fim de cena, sem nenhuma marca, com texto bastante para contar como narração de verdade, com mais de cento e vinte letras.", encoding="utf-8")
        enviar_solo(srv, "ESQUECEU")
        enviar_solo(srv, "LEMBRETE")
        check("veio sem as sugestões" in ultimo_pedido(controle), "se o Narrador esquece, a mesa lembra na próxima")
    finally:
        srv.req("POST", "/api/config", {"sugestoes": False}, headers=M)
        srv.derrubar()
    for f in (pasta / "campanha").glob("chat-grupo*.jsonl"):
        f.unlink()
    (pasta / "ferramentas" / "jogadores-grupo.json").unlink(missing_ok=True)
    srv, ap = Servidor(pasta, env, grupo=True).abrir(), {}
    try:
        T = {"Ana": entrar(srv, "Ana", ap, True), "Bia": entrar(srv, "Bia", ap), "Caio": entrar(srv, "Caio", ap)}
        for i, n in enumerate(T):
            (pasta / "personagens" / f"sug-{i}.md").write_text(ficha("Heroi " + n, n), encoding="utf-8")
            srv.req("POST", "/api/escolher-ficha", {"arquivo": f"sug-{i}.md"}, token=T[n])   # recusado se já tem outro
        heroi = rodada(srv, T, "Caio")[1]["eu"]["personagem"]
        eu = rodada(srv, T, "Bia")[1]["eu"]
        check(eu["sugestoes"] is True and eu["sugestoes_avisado"] is False, "no grupo, as sugestões já vêm ligadas, com o aviso por ver", eu)
        st, r = srv.req("POST", "/api/pref", {"sugestoes": False, "sugestoes_avisado": True}, token=T["Ana"])
        check(r["eu"]["sugestoes"] is False and r["eu"]["rolar_sozinho"] is False, "cada jogador desliga a sua", r)
        extra.write_text("[sugestões: Bia = SUG-BIA um ; dois ; três]\n[sugestões: " + heroi + " = SUG-CAIO um ; dois ; três]\n"
                         "[sugestões: Ana = SUG-ANA ; dois ; três]", encoding="utf-8")
        def jogar(texto):
            n = rodada(srv, T)[0]["numero"]
            for quem in T:
                srv.req("POST", "/api/declarar", {"texto": f"{texto} de {quem}"}, token=T[quem])
            return esperar(lambda: rodada(srv, T)[0]["numero"] > n and not rodada(srv, T)[0]["narrando"], 40)
        check(jogar("AGE"), "a rodada anda com as sugestões ligadas")
        p = ultimo_pedido(controle)
        check("ligadas para Bia" in p and "Caio" in p.split("ligadas para")[1].split(".")[0] and "Ana" not in p.split("ligadas para")[1].split(".")[0],
              "o Narrador sabe quem quer sugestões", p[:300])
        vis = {n: rodada(srv, T, n)[1]["mensagens"][-1] for n in T}
        check(vis["Bia"].get("sugestoes", [""])[0] == "SUG-BIA um" and "SUG-CAIO" not in txt(vis["Bia"]), "Bia vê só as dela", vis["Bia"])
        check(vis["Caio"].get("sugestoes", [""])[0] == "SUG-CAIO um" and "SUG-BIA" not in txt(vis["Caio"]),
              "Caio vê só as dele (o Narrador usou o nome do personagem)", vis["Caio"])
        check("SUG-" not in txt(vis["Ana"]), "quem desligou não vê nenhuma, nem o anfitrião", vis["Ana"])
        evs = srv.req("GET", "/api/eventos?desde=1", token=T["Bia"])[1]
        check("SUG-BIA" in txt(evs) and "SUG-CAIO" not in txt(evs), "nem pelos avisos ao vivo")
        T["Ana"] = entrar(srv, "Ana", ap, True)
        eu = rodada(srv, T)[1]["eu"]
        check(eu["sugestoes"] is False and eu["sugestoes_avisado"] is True, "a escolha fica guardada com o nome", eu)
    finally:
        extra.unlink(missing_ok=True)
        srv.derrubar()


def testes_despedida(pasta, env, controle):
    """Depois do fim da sessão, a mesa espera as impressões e fecha sozinha."""
    secao("Fim da sessão: nada a declarar, contagem e pausa ao escrever")
    fim = "Vamos parar: fim da sessão. Siga o CLAUDE.md."
    M, impressoes = {"X-Mesa": "1"}, pasta / "campanha" / "preferencias-jogadores.md"
    curto = dict(env, MESA_DESPEDIDA="4", MESA_DESPEDIDA_ESCREVENDO="6")
    pede = lambda srv, corpo, **k: srv.req("POST", "/api/despedida", corpo, **k)
    estado = lambda srv, **k: srv.req("GET", "/api/estado", **k)[1].get("despedida")
    fechou = lambda srv, s: esperar(lambda: srv.proc.poll() is not None, s)

    srv = Servidor(pasta, env, grupo=False).abrir()
    try:
        enviar_solo(srv, "ANTES-DO-FIM")
        check(estado(srv) is None and pede(srv, {"acao": "nada"}, headers=M)[0] == 400, "no meio do jogo não há despedida")
        (controle / "erro.txt").write_text("overloaded", encoding="utf-8")
        enviar_solo(srv, fim)
        (controle / "erro.txt").unlink()
        check(estado(srv) is None, "se o resumo falhou, a mesa não começa a fechar")
        enviar_solo(srv, fim)
        d = estado(srv)
        check(d and 290 <= d["resta"] <= 300 and not d["pausada"], "depois do resumo, começam os 5 minutos", d)
        pede(srv, {"acao": "continuar"}, headers=M)
        check(estado(srv) is None, "\"Continuar jogando\" cancela o fechamento")
        enviar_solo(srv, fim)
        check(pede(srv, {"acao": "nada"})[0] == 403, "outro site não consegue fechar a mesa")
        st, r = pede(srv, {"acao": "nada"}, headers=M)
        check(st == 200 and r["despedida"]["fechando"], "\"Nada a declarar\" encerra na hora", r)
        check(fechou(srv, 25) and srv.proc.returncode == 0, "e a mesa fecha", srv.proc.poll())
    finally:
        (controle / "erro.txt").unlink(missing_ok=True)
        srv.derrubar()

    srv = Servidor(pasta, curto, grupo=False).abrir()
    try:
        enviar_solo(srv, fim)
        pede(srv, {"acao": "escrevendo", "texto": "Gostei"}, headers=M)
        time.sleep(5)
        d = estado(srv)
        check(d and d["pausada"] and d["escrevo"] and d["resta"] >= 3 and not d["fechando"], "escrevendo, a contagem fica pausada", d)
        pede(srv, {"acao": "escrevendo", "texto": "Gostei muito do NAO-ENVIADO"}, headers=M)
        time.sleep(4)
        check(not estado(srv)["fechando"], "cada letra nova renova a espera")
        check(esperar(lambda: (estado(srv) or {}).get("fechando"), 8), "parou de escrever e esqueceu de enviar: a mesa fecha")
        check(esperar(lambda: impressoes.exists() and "NAO-ENVIADO" in impressoes.read_text(encoding="utf-8"), 5), "e o que ficou sem enviar vai para as impressões")
        check(fechou(srv, 25), "a mesa fecha sozinha")
    finally:
        srv.derrubar()

    srv = Servidor(pasta, curto, grupo=False).abrir()
    try:
        enviar_solo(srv, fim)
        pede(srv, {"acao": "escrevendo", "texto": "oi"}, headers=M)
        pede(srv, {"acao": "escrevendo", "texto": ""}, headers=M)
        check(not estado(srv)["pausada"], "apagou o texto: a contagem volta")
        enviar_solo(srv, "Gostei do suspense")
        d = estado(srv)
        check(d and d["respondeu"] and not d["pausada"] and d["resta"] >= 3, "respondeu: a contagem recomeça", d)
        check(esperar(lambda: (estado(srv) or {}).get("fechando"), 8), "sem mais nada, a mesa fecha no fim da contagem")
    finally:
        srv.derrubar()

    srv, ap = Servidor(pasta, dict(env, MESA_DESPEDIDA="8"), grupo=True).abrir(), {}
    (pasta / "ferramentas" / "jogadores-grupo.json").unlink(missing_ok=True)
    try:
        T = {"Ana": entrar(srv, "Ana", ap, True), "Bia": entrar(srv, "Bia", ap)}
        def espera_fim():
            return esperar(lambda: (estado(srv, token=T["Ana"]) or {"narrando": True})["narrando"] is False, 40)
        srv.req("POST", "/api/encerrar-sessao", {}, token=T["Ana"])
        check(espera_fim(), "no grupo, a despedida começa para todos")
        check(pede(srv, {"acao": "todos"}, token=T["Bia"])[0] == 400, "só o anfitrião encerra para todos")
        pede(srv, {"acao": "nada"}, token=T["Bia"])
        d = estado(srv, token=T["Ana"])
        check(estado(srv, token=T["Bia"])["pronto"] and not d["pronto"] and not d["fechando"], "o botão de um não fecha a mesa dos outros", d)
        srv.req("POST", "/api/declarar", {"texto": "IMPRESSAO-DA-ANA"}, token=T["Ana"])
        check(esperar(lambda: "IMPRESSAO-DA-ANA" in ultimo_pedido(controle), 15), "quem responde não espera por quem já encerrou")
        check(espera_fim(), "o Narrador agradece")
        pede(srv, {"acao": "nada"}, token=T["Ana"])
        check(esperar(lambda: estado(srv, token=T["Ana"])["fechando"], 5), "todos terminaram: a mesa fecha")
        check(srv.req("POST", "/api/declarar", {"texto": "tarde"}, token=T["Bia"])[0] == 409, "depois disso, nada mais entra")
        check(fechou(srv, 25), "a mesa em grupo fecha")
    finally:
        srv.derrubar()


def testes_catalogo(pasta, env):
    """As imagens do catálogo: o dono gera, escolhe a definitiva; os convidados só veem a escolhida."""
    secao("Catálogo ilustrado e estúdio (só o dono gera)")
    catalogo = pasta / "catalogo"
    shutil.rmtree(catalogo, ignore_errors=True)
    ident = "a" * 16
    (catalogo / "brujah").mkdir(parents=True)
    for n in (ident, "b" * 16):
        (catalogo / "brujah" / f"{n}.jpg").write_bytes(b"\xff\xd8" + n.encode())
    (catalogo / "indice.json").write_text(json.dumps({"brujah": {"definitiva": "", "prompt": "x", "versoes": [
        {"arq": ident, "hora": "", "motor": "local", "prompt": "x"}, {"arq": "b" * 16, "hora": "", "motor": "local", "prompt": "x"}]}}), encoding="utf-8")
    M = {"X-Mesa": "1"}
    srv = Servidor(pasta, env, grupo=False).abrir()
    try:
        st, c = srv.req("GET", "/api/catalogo")
        check(st == 200 and c == {"imagens": {}, "estudio": True}, "sem definitiva, ninguém vê rascunho; o dono tem o estúdio", c)
        st, e = srv.req("POST", "/api/estudio", {"acao": "definir", "id": "brujah", "arq": ident}, headers=M)
        check(st == 200 and e["itens"]["brujah"]["definitiva"] == ident, "o dono escolhe a definitiva", e)
        st, c = srv.req("GET", "/api/catalogo")
        check(c["imagens"].get("brujah", {}).get("img") == f"catalogo/brujah/{ident}.jpg", "a definitiva aparece para todos", c)
        check(srv.req("POST", "/api/estudio", {"acao": "apagar", "id": "brujah", "arq": ident}, headers=M)[0] == 400, "a definitiva não é apagada por engano")
        check(srv.req("POST", "/api/estudio", {"acao": "apagar", "id": "brujah", "arq": "b" * 16}, headers=M)[0] == 200
              and not (catalogo / "brujah" / ("b" * 16 + ".jpg")).exists(), "um rascunho pode ser apagado")
        for ruim in ("/catalogo/indice.json", "/catalogo/../personagens/ficha-modelo.md", "/catalogo/brujah/..%2Findice.jpg"):
            check(srv.req("GET", ruim)[0] == 404, f"só as imagens saem da pasta ({ruim})")
        check(srv.req("GET", "/api/estudio", headers={"X-Mesa": "1", "Cf-Ray": "x"})[0] == 403, "de fora do PC, sem a chave: sem estúdio")
        st, r = srv.req("POST", "/api/estudio", {"acao": "gerar", "motor": "openai", "pedidos": [{"id": "../x", "prompt": "y"}]}, headers=M)
        check(st == 400, "pedido com nome estranho é recusado", r)
    finally:
        srv.derrubar()
    srv = Servidor(pasta, dict(env, MESA_CONVIDADO="1", MESA_HUB="1"), grupo=False).abrir()
    try:
        st, c = srv.req("GET", "/api/catalogo")
        check(st == 200 and c["imagens"].get("brujah") and c["estudio"] is False, "o convidado vê a definitiva, sem estúdio", c)
        check(srv.req("POST", "/api/estudio", {"acao": "gerar", "motor": "local", "pedidos": [{"id": "brujah", "prompt": "y"}]}, headers=M)[0] == 403
              and srv.req("GET", "/api/estudio", headers=M)[0] == 403, "o convidado não gera nem gasta")
    finally:
        srv.derrubar()


EVOLUCAO_JS = r"""
const fs=require('fs'),vm=require('vm'),path=require('path');globalThis.window=globalThis;
const f=process.argv[2];for(const a of ['glossario.js','evolucao.js'])vm.runInThisContext(fs.readFileSync(path.join(f,a),'utf8'));
const E=window.EVOLUCAO,erros=[],vazio=E.ler(null);
if(new Set(E.itens.map(x=>x.id)).size!==E.itens.length)erros.push('id repetido');
for(const c of E.itens){if(!/^[a-z0-9][a-z0-9-]{0,39}$/.test(c.id))erros.push('id '+c.id);
 if(!c.nome||!c.texto||!c.grupo)erros.push('falta texto em '+c.id);if(E.pedido(c).length<80)erros.push('pedido '+c.id);E.detalhes(c)}
for(const id of ['',...E.itens.map(x=>x.id)])for(const eu of [vazio,...E.itens.map(x=>({...vazio,item:x.id,xp:12}))])
 for(const g of E.ramos(id,eu))for(const r of g.ramos)for(const n of r.nos)
  if(!n.nome||!n.texto||!n.requisito||!E.legenda[n.estado]||/undefined|NaN/.test(JSON.stringify(n)))erros.push(id+' '+r.nome+' '+n.nome);
console.log(JSON.stringify({erros:[...new Set(erros)].slice(0,10),fichas:JSON.parse(process.argv[3]||'[]').map(x=>{const eu=E.ler(x);return {eu,ramos:E.ramos(eu.item,eu)}})}));
"""


def testes_evolucao():
    """O evolucao.js da mesa (onde existe): todos os textos e requisitos, para qualquer personagem."""
    node = shutil.which("node")
    if not node or not (RAIZ / "ferramentas" / "evolucao.js").exists():
        return
    secao("Evolução do personagem (evolucao.js)")
    fichas = [sistema.ler_ficha(md, "t.md") for md in getattr(sistema_teste, "FICHAS_EVOLUCAO", ())]
    r = subprocess.run([node, "-e", EVOLUCAO_JS, "x", str(RAIZ / "ferramentas"), json.dumps(fichas)],
                       capture_output=True, text=True, encoding="utf-8")
    d = json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else {}
    check(d and not d["erros"], "todos os itens têm textos, pedidos de imagem e requisitos", d.get("erros") or r.stderr[-500:])
    if d and hasattr(sistema_teste, "conferir_evolucao"):
        sistema_teste.conferir_evolucao(d["fichas"], check)


DADO_JS = r"""
/* um DOM de mentira, só o que o cartão usa; os relógios andam quando o teste manda */
const relogio = []; globalThis.setTimeout = (f, t) => relogio.push([t || 0, f]); globalThis.setInterval = () => 0; globalThis.clearInterval = () => {};
const andar = () => { while (relogio.length) relogio.sort((a, b) => a[0] - b[0]).shift()[1](); };
class No { constructor() { this.filhos = []; this._t = ""; this.style = {}; this.c = new Set(); this.sel = {};
    this.classList = { add: (...x) => x.forEach(y => this.c.add(y)), remove: (...x) => x.forEach(y => this.c.delete(y)), contains: x => this.c.has(x), toggle: (x, v) => v ? this.c.add(x) : this.c.delete(x) }; }
  set className(v) { this.c.clear(); String(v).split(/\s+/).filter(Boolean).forEach(x => this.c.add(x)); } get className() { return [...this.c].join(" "); }
  set textContent(v) { this._t = String(v); } get textContent() { return this._t; } set innerHTML(v) { this._h = v; }
  appendChild(x) { this.filhos.push(x); return x; } append(...x) { this.filhos.push(...x); } remove() {} addEventListener(t, f) { this.aoTocar = f; }
  querySelector(s) { return this.sel[s] = this.sel[s] || new No(); } querySelectorAll() { return []; }
  visto() { return this.c.has("rol-depois") ? "" : [this._t, ...this.filhos.map(f => f.visto())].filter(Boolean).join(" "); } }
globalThis.document = { createElement: () => new No() };
const GRUPO = false, EU = null, PREF = {}, ROLAGENS_UI = {}, vibrar = () => {}; let segurou = 0, soltou = 0;
const segurarTexto = () => segurou++, soltarTexto = () => soltou++;
const out = [];
for (const t of SAIDAS) lerRolagens(t).forEach((r, i) => {
  segurou = soltou = 0;
  const pronto = cartaoRolagem(r, { id: "h", dono: "eu" }, false, i, {}).querySelector(".rol-mesa").visto();
  const c = cartaoRolagem(r, { id: "v" + out.length, dono: "eu" }, true, i, {}), mesa = c.querySelector(".rol-mesa"), antes = mesa.visto(), pendente = c.c.has("pendente");
  const botao = c.filhos.find(x => x.aoTocar); if (botao) botao.aoTocar(); andar();
  out.push({ tipo: r.tipo, antes, depois: mesa.visto(), pronto, pendente, botao: !!botao, texto: [segurou, soltou], info: infoRolagem(r).filter(Boolean).join(" ") });
});
console.log(JSON.stringify(out));
"""


def testes_dado_em_segredo():
    """Antes de o jogador girar, o cartão não conta o resultado: nem a soma, nem os dados que dependem dele."""
    node = shutil.which("node")
    if not node:
        return
    secao("O dado só conta o resultado depois de girar")
    ferr = RAIZ / "ferramentas"
    html = (ferr / "interface.html").read_text(encoding="utf-8")
    ini = html.index("function cartaoRolagem(")
    saidas = []
    with tempfile.TemporaryDirectory() as tmp:
        (pathlib.Path(tmp) / "ferramentas").mkdir()
        rolar_tmp = shutil.copy2(ferr / "rolar.py", pathlib.Path(tmp) / "ferramentas" / "rolar.py")
        for args in list(sistema_teste.ROLAGENS_EXEMPLO) * 6:
            saidas.append(subprocess.run([sys.executable, str(rolar_tmp), *args], capture_output=True, text=True, encoding="utf-8",
                                         env=dict(os.environ, PYTHONIOENCODING="utf-8")).stdout)
        roteiro = pathlib.Path(tmp) / "dado.js"
        roteiro.write_text("\n".join([
            (ferr / "glossario.js").read_text(encoding="utf-8"), (ferr / "sistema.js").read_text(encoding="utf-8"),
            "function esc(s) { return String(s); }", html[ini:html.index("\n}", ini) + 2],
            "const SAIDAS = " + json.dumps(saidas, ensure_ascii=False) + ";", DADO_JS]), encoding="utf-8")
        r = subprocess.run([node, str(roteiro)], capture_output=True, text=True, encoding="utf-8")
    if not check(r.returncode == 0, "os cartões rodam sem erro", r.stderr[-800:]):
        return
    d = json.loads(r.stdout)
    check(all(x["pendente"] and x["botao"] for x in d), "a rolagem do jogador espera ele tocar", len(d))
    vaza = [x for x in d if re.search(r"=\s*-?\d|rola de novo|\bperda \d", x["antes"]) or not re.fullmatch(r"\?( \?)*", " ".join(re.findall(r"\?", x["antes"])))]
    check(not vaza, f"nada do resultado aparece antes de girar ({len(d)} rolagens)", vaza[:3])
    check(all(x["depois"] == x["pronto"] and "?" not in x["depois"] for x in d), "depois de girar, tudo aparece igual ao histórico",
          [x for x in d if x["depois"] != x["pronto"]][:3])
    check(all(x["texto"] == [1, 1] for x in d), "o texto do Narrador espera o dado e depois aparece")


def testes_som_no_lugar_certo(pasta, env):
    """A música do PC só toca com a mesa na tela dele e em uso nele; jogando de fora, só o aparelho toca."""
    secao("A música toca só onde se joga")
    recebidos, tocador = [], socket.socket()
    tocador.bind(("127.0.0.1", int(env["TRILHA_PORTA"])))
    tocador.listen(8)

    def ouvir():
        while True:
            try:
                con, _ = tocador.accept()
            except OSError:
                return
            with con:
                pedido = json.loads(con.makefile(encoding="utf-8").readline() or "{}")
                if pedido.get("cmd") == "pausar":
                    recebidos.append(pedido["sim"])
                con.sendall(b"ok\n")
    threading.Thread(target=ouvir, daemon=True).start()
    cfg = pasta / "ferramentas" / "config-interface.json"
    antes = cfg.read_text(encoding="utf-8")
    cfg.write_text(json.dumps({**json.loads(antes), "trilha_no_pc": True}), encoding="utf-8")
    fora = {"Cf-Ray": "teste", "X-Chave": CHAVE}
    ver = lambda uso, vis=1, som=1, h=None: srv.req("GET", f"/api/estado?uso={uso}&vis={vis}&som={som}", headers=h)
    mudo = lambda sim, s=4: esperar(lambda: recebidos and recebidos[-1] is sim, s)
    srv = Servidor(pasta, env, grupo=False).abrir()
    try:
        check(mudo(True), "sem página no PC, ele começa em silêncio", recebidos)
        st, _ = ver(0, h=fora)
        time.sleep(1.5)
        check(st == 200 and recebidos[-1] is True, "jogando só de fora, o PC continua em silêncio", recebidos)
        r = subprocess.run([sys.executable, "-c", "import trilha; print(trilha.calado())"], capture_output=True, text=True,
                           cwd=str(pasta / "ferramentas"), env=env)
        check(r.stdout.strip() == "True", "um tocador que abrir agora já começa mudo", r.stdout + r.stderr)
        ver(300)
        time.sleep(1.5)
        check(recebidos[-1] is True, "a mesa esquecida aberta no PC não toca enquanto se joga de fora", recebidos)
        time.sleep(2)
        ver(0)
        check(mudo(False), "voltou a usar o PC: a música volta nele", recebidos)
        time.sleep(2)
        ver(0, h=fora)
        check(mudo(True), "voltou a jogar de fora: o PC se cala", recebidos)
        ver(0, som=0, h=fora)
        ver(5)
        check(mudo(False), "aparelho de fora sem música não cala o PC", recebidos)
        srv.req("POST", "/api/trilha-pausa", {"pausar": True}, headers={"X-Mesa": "1", **fora})
        time.sleep(1)
        check(recebidos[-1] is False, "minimizar o aparelho de fora não pausa o PC", recebidos)
        srv.req("POST", "/api/trilha-pausa", {"pausar": True}, headers={"X-Mesa": "1"})
        check(mudo(True), "minimizar a mesa no PC pausa na hora", recebidos)
        ver(0)
        check(mudo(False) and mudo(True, 14), "fechar a página do PC cala a música em segundos", recebidos)
        srv.req("GET", "/api/estado?uso=abc&vis=1&som=1")
        check(srv.req("GET", "/api/estado?uso=nan&vis=1&som=1")[0] == 200, "número estranho não derruba a mesa")
    finally:
        srv.derrubar()
        tocador.close()
        cfg.write_text(antes, encoding="utf-8")


TRILHA_JS = r"""
const pausas = [];
class Audio { constructor() { this.paused = true; this.volume = 1; } addEventListener() {} pause() { this.paused = true; } 
  set src(v) { this._src = v; this.vez = (this.vez || 0) + 1; } get src() { return this._src; }
  play() { this.paused = false; const v = this.vez; return Promise.resolve().then(() => { if (v !== this.vez) throw Error("AbortError"); }); } }
const window = {}, NO_PC = false, PREF = { trilha: true, trilhaVol: 50 }, document = { hidden: false };
const elemento = { classList: { toggle() {}, remove() {} } }, $ = () => elemento, salvarPref = () => {}, postar = () => Promise.resolve({});
"""


def testes_trilha_nao_emudece():
    """Desligar e religar a música logo em seguida (ou um silêncio curto) não pode deixá-la muda."""
    node = shutil.which("node")
    if not node:
        return
    secao("Desligar e religar a música")
    html = (RAIZ / "ferramentas" / "interface.html").read_text(encoding="utf-8")
    ini = html.index("const TRILHA = {")
    codigo = TRILHA_JS + html[ini:html.index("\n};", ini) + 3] + r"""
const espera = ms => new Promise(r => setTimeout(r, ms)), clima = c => ({ clima: c, usado: c, faixas: c ? ["a", "b"] : [] });
const tocando = () => TRILHA.els.some((a, i) => i === TRILHA.atual && !a.paused);
(async () => {
  const r = {};
  TRILHA.aplicar(clima("calmo")); TRILHA.preparar(); TRILHA.atualizar(); await espera(100); r.inicio = tocando();
  TRILHA.ligar(false); await espera(300); TRILHA.ligar(true); await espera(4000); r.religou = tocando();
  TRILHA.aplicar(clima("")); await espera(300); TRILHA.aplicar(clima("tensao")); await espera(4000); r.silencio_curto = tocando();
  TRILHA.ligar(false); await espera(2600); r.desligou = !tocando();
  console.log(JSON.stringify(r)); process.exit(0);
})();
"""
    r = subprocess.run([node, "-"], input=codigo, capture_output=True, text=True, encoding="utf-8")
    d = json.loads(r.stdout) if r.returncode == 0 and r.stdout else {}
    check(d.get("inicio") and d.get("religou"), "religar em seguida continua tocando", d or r.stderr[-600:])
    check(d.get("silencio_curto"), "um silêncio curto não cala a música seguinte", d)
    check(d.get("desligou"), "desligar continua calando", d)


def testes_lembrar():
    """lembrar.py: acha o que foi jogado (diário, sessões, conversas passadas) e não inventa quando não acha."""
    secao("Memória do Narrador (lembrar.py)")
    with tempfile.TemporaryDirectory() as tmp:
        camp = pathlib.Path(tmp) / "campanha"
        (camp / "sessoes").mkdir(parents=True)
        (camp / "sessoes" / "sessao-01.md").write_text("# Sessão 1\n\n- Bia salvou o moleiro Anselmo do lobo.\n- Chegou à ponte.\n", encoding="utf-8")
        (camp / "diario.md").write_text("# Diário\n- Dia 3: Bia prometeu a Anselmo devolver o anel até a lua cheia.\n", encoding="utf-8")
        linha = lambda **m: json.dumps(m, ensure_ascii=False)
        velho = [linha(quem="jogador", texto="Eu digo a Anselmo que o código do cofre é girassol.", hora="2026-01-02 20:00")] \
            + [linha(quem="narrador", texto=f"A estrada segue, trecho {i}. " + "Chove sem parar. " * 90, hora="2026-01-02 21:00") for i in range(60)]
        (camp / "chat-20260103-100000.jsonl").write_text("\n".join(velho) + "\nlinha quebrada {\n[1,2]\n", encoding="utf-8")
        (camp / "chat.jsonl").write_text(linha(quem="narrador", segmentos=[{"texto": "Todos veem a torre."}, {"para": "Caio", "texto": "O açougueiro é o traidor."}],
                                               hora="2026-01-05 20:00") + "\n", encoding="utf-8")

        def lembrar(*args):
            r = subprocess.run([sys.executable, str(RAIZ / "ferramentas" / "lembrar.py"), *args], capture_output=True, text=True,
                               encoding="utf-8", env=dict(os.environ, MESA_DADOS=tmp, PYTHONIOENCODING="utf-8"))
            return r.stdout + r.stderr
        a = lembrar("codigo do cofre")
        check("girassol" in a and "2026-01-02 20:00" in a, "acha uma fala antiga, mesmo sem acento e em conversa já trocada", a)
        a = lembrar("promessa Anselmo anel")
        check("lua cheia" in a and "[diario]" in a, "acha os fatos do diário", a)
        a = lembrar("traidor açougueiro")
        check("em segredo, só para Caio" in a and "Todos veem" in a, "o que foi em segredo volta marcado", a)
        a = lembrar("dragão submarino")
        check("Nada disso aparece" in a and "NÃO" in a, "sem achar, avisa para não inventar", a)
        a = lembrar("chove estrada", "--trechos", "99")
        check(a.count("[Narrador") <= 20 and len(a) < 20000, "a resposta nunca fica enorme", len(a))
        check("Nada disso" in lembrar("de a o que"), "só palavras vazias: nada")
    regras = (RAIZ / "CLAUDE.md").read_text(encoding="utf-8")
    permitido = (RAIZ / ".claude" / "settings.json").read_text(encoding="utf-8")
    check("ferramentas/lembrar.py" in regras and "diario.md" in regras and all(x in permitido for x in ("lembrar.py:*", "evoluir.py:*")),
          "o Narrador sabe da memória e pode usar as ferramentas")
    t = (RAIZ / "ferramentas" / "interface.py").read_text(encoding="utf-8")
    pedido, aviso = t[t.index("PEDIDO_ANOTAR = ("):t.index("def conversa_nova")], t[t.index("def aviso_renovada"):t.index("def renovar_se_longa")]
    check("campanha/diario.md" in pedido and "REESCREVA" in pedido and "lembrar.py" in aviso,
          "a troca de conversa anota os fatos e manda procurar em vez de inventar")


UPAR_JS = r"""
const fs=require('fs'),vm=require('vm'),path=require('path');globalThis.window=globalThis;
const f=process.argv[2];for(const a of ['glossario.js','evolucao.js'])vm.runInThisContext(fs.readFileSync(path.join(f,a),'utf8'));
const E=window.EVOLUCAO;
require('readline').createInterface({input:process.stdin}).on('line',l=>{try{
 const p=JSON.parse(l),eu0=Object.assign(E.ler(p.ficha),{mestres:p.mestres,feitos:p.feitos}),eu=(p.fila||[]).reduce((e,u)=>E.simular(e,u,p.resp||{}),eu0),nos={};
 const meus=(eu.meus||[{id:eu.item}]).map(m=>m.id),vistas=p.todas?[...new Set(['',...meus,...E.itens.map(x=>x.id)])]:[...new Set(['',...meus])];
 const g=[...vistas.flatMap(v=>E.ramos(v,eu)),...(E.visoes||[]).flatMap(v=>v.ramos(eu))],ruins=[];
 for(const x of g)for(const r of x.ramos)for(const n of r.nos){if(!n.nome||!n.texto||!n.requisito||!E.legenda[n.estado]||/undefined|NaN|null/.test(JSON.stringify(n)))ruins.push(r.nome+' '+n.nome);
  if(n.estado==='pode'&&!n.up)ruins.push('sem up: '+n.nome);if(n.up){const j=nos[n.up.k];if(j&&(j[0]!==n.estado))ruins.push('dois estados: '+n.up.k);nos[n.up.k]=[n.estado,n.up,n.nome]}}
 console.log(JSON.stringify({eu,nos,ruins,extras:E.extras?E.extras(eu0,p.fila||[],p.resp||{}):[],falta:E.falta?E.falta(eu0,p.fila||[]):''}));
}catch(e){console.log(JSON.stringify({erro:String(e.stack).slice(0,600)}))}});
"""


def testes_upar(rodadas=None):
    """Upar pela árvore, à força: caminhadas ao acaso por fichas inventadas. A tela (evolucao.js) e o servidor (sistema.py)
    têm de concordar em cada passo, o recusado não muda nada e só mexe no que devia."""
    node = shutil.which("node")
    if not node or not hasattr(sistema, "evoluir") or not getattr(sistema_teste, "FICHAS_UPAR", None):
        return
    import random
    import evoluir
    secao("Upar pela árvore, à força (evolucao.js × sistema.py)")
    p = subprocess.Popen([node, "-e", UPAR_JS, "x", str(RAIZ / "ferramentas")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         text=True, encoding="utf-8")

    def tela(md, ctx, fila=(), resp=None, todas=False):
        p.stdin.write(json.dumps({"ficha": sistema.ler_ficha(md, "t.md"), "mestres": ctx["mestres"], "feitos": ctx["feitos"],
                                  "fila": list(fila), "resp": resp or {}, "todas": todas}) + "\n")
        p.stdin.flush()
        return json.loads(p.stdout.readline())

    def aplicar(md, fila, resp, ctx):
        try:
            return sistema.evoluir(md, json.loads(json.dumps(list(fila))), resp, dict(ctx, feitos=dict(ctx["feitos"]))), ""
        except ValueError as e:
            return None, str(e)

    def responder(md, ctx, fila, rnd):
        """Escolhe ao acaso tudo o que a tela pede junto (PV ou Mana, atributos...), até não faltar nada."""
        resp = {}
        for _ in range(16):
            r = tela(md, ctx, fila, resp)
            if r.get("erro"):
                falhas.append(f"a tela quebra em {[u['k'] for u in fila]}: {r['erro']}")
                return None, {"falta": "erro", "extras": []}
            pede = [x for x in r["extras"] if len(resp.get(x["id"], [])) != (x.get("quantos") or 1) and not x.get("opcional")]
            if not pede:
                return resp, r
            for x in pede:
                ids = [o["id"] for o in x["opcoes"]]
                if len(ids) < (x.get("quantos") or 1):
                    return None, r
                resp[x["id"]] = rnd.sample(ids, x.get("quantos") or 1)
        return None, r

    def sem(eu):
        return {k: v for k, v in eu.items() if k not in ("mestres", "feitos", "recurso")}

    criadas = sortear_fichas(node, sistema_teste.CRIADAS_UPAR)[0] if getattr(sistema_teste, "CRIADAS_UPAR", 0) else []
    falhas, passos, recusas = [], 0, 0
    mexe = tuple(getattr(sistema, "EVOLUIR_SECOES", ()))
    dados = evoluir.dados()
    for semente in range(rodadas or getattr(sistema_teste, "RODADAS", 6)):
        for i, (md, mestres) in enumerate(list(sistema_teste.FICHAS_UPAR) + [(x, []) for x in criadas]):
            rnd = random.Random(f"{semente}-{i}")
            ctx = {"mestres": list(mestres), "feitos": {}, "dados": dados}
            onde = f"ficha {i}, semente {semente}"
            for volta in range(getattr(sistema_teste, "VOLTAS", 14)):
                r = tela(md, ctx, todas=not volta)
                if r.get("erro") or r["ruins"]:
                    falhas.append(f"{onde}: {r.get('erro') or r['ruins'][:3]}")
                    break
                pode = [n[1] for n in r["nos"].values() if n[0] == "pode"]
                nega = [n[1] for n in r["nos"].values() if n[0] != "pode"]
                for up in rnd.sample(nega, min(len(nega), 12)):         # o que a tela não oferece, o servidor recusa
                    recusas += 1
                    resp, _ = responder(md, ctx, [up], rnd) if hasattr(sistema, "EVOLUIR_EXTRAS") else ({}, None)
                    if aplicar(md, [up], resp or {}, ctx)[0]:
                        falhas.append(f"{onde}: aceitou {up['k']} que a tela mostra como fora de alcance")
                if not pode:
                    if not volta or not hasattr(sistema_teste, "dar_recurso"):
                        ctx["feitos"] = {}
                    novo = sistema_teste.dar_recurso(md, rnd) if hasattr(sistema_teste, "dar_recurso") else md
                    if novo == md and not ctx["feitos"]:
                        break
                    md, ctx["feitos"] = novo, {}
                    continue
                fila, atual = [], r
                for _ in range(1 if getattr(sistema, "EVOLUIR_UM", False) else rnd.randint(1, 4)):   # várias escolhas de uma vez
                    op = [n[1] for n in atual["nos"].values() if n[0] == "pode"]
                    if not op:
                        break
                    fila.append(rnd.choice(op))
                    atual = tela(md, ctx, fila)
                    if atual.get("erro"):
                        break
                if atual.get("erro"):
                    falhas.append(f"{onde}: {atual['erro']}")
                    break
                resp, atual = responder(md, ctx, fila, rnd)
                if resp is None or atual.get("falta"):
                    falhas.append(f"{onde}: a tela pede algo impossível em {[u['k'] for u in fila]}: {atual.get('falta')} {[x['id'] for x in atual['extras']]}")
                    break
                feito, erro = aplicar(md, fila, resp, ctx)
                if not feito:
                    falhas.append(f"{onde}: a tela oferece {[u['k'] for u in fila]}, o servidor recusa: {erro}")
                    break
                novo, resumo, feitos = feito
                passos += len(fila)
                conta = aplicar(md, fila + [fila[0]], resp, ctx)[0]      # a mesma escolha duas vezes no mesmo pedido
                if conta and not getattr(sistema_teste, "REPETE", False):
                    falhas.append(f"{onde}: aceitou {fila[0]['k']} em dobro")
                fora = [t for t, c in sistema.separar(md)[1].items() if not t.startswith(mexe) and sistema.separar(novo)[1].get(t) != c]
                if fora or list(sistema.separar(md)[1]) != list(sistema.separar(novo)[1]):
                    falhas.append(f"{onde}: mexeu onde não devia: {fora}")
                for u in feitos:
                    ctx["feitos"][u] = 1
                depois = tela(novo, ctx)
                if not getattr(sistema_teste, "SORTEIA", False) and sem(depois["eu"]) != sem(atual["eu"]):
                    a, b = sem(atual["eu"]), sem(depois["eu"])
                    falhas.append(f"{onde}: a ficha ficou diferente do que a tela mostrou {[u['k'] for u in fila]}: "
                                  f"{[(k, a.get(k), b.get(k)) for k in set(a) | set(b) if a.get(k) != b.get(k)]}"[:700])
                md = novo
                if hasattr(sistema_teste, "conferir_upado"):
                    falhas += [f"{onde}: {x}" for x in sistema_teste.conferir_upado(md, sistema)]
                if len(falhas) > 5:
                    break
            if len(falhas) > 5:
                break
    p.stdin.close()
    p.wait(20)
    check(passos > 40 and recusas > 40 and not falhas, f"tela e servidor concordam em {passos} passos e {recusas} recusas", falhas[:4])

    # pedidos tortos: tudo recusado, com a frase certa e sem mexer em nada
    md, mestres = sistema_teste.FICHAS_UPAR[0]
    ctx = {"mestres": list(mestres), "feitos": {}, "dados": dados}
    ruins = [[], [{}], [{"k": ""}], [{"k": None}], [{"k": "d|"}], [{"k": "x|y"}], [{"k": "../../ficha"}], [{"k": "a|.*"}], [{"k": 5}],
             [{"k": "a|Força\n## Notas"}], [{"k": "h|" + "a" * 5000}], [{"k": ["d"]}], [{"k": "t|"}], [{"k": "nivel|99"}], [{"k": "nivel|-1"}]]
    aceitos = [str(x)[:60] for x in ruins if aplicar(md, x, {}, ctx)[0]]
    check(not aceitos, "pedidos tortos são recusados", aceitos)
    if hasattr(sistema_teste, "conferir_upar"):
        sistema_teste.conferir_upar(sistema, dados, check)


def testes_upar_mesa(pasta, env):
    """Upar pela mesa de verdade: quem pode, quando pode, cliques repetidos e a ficha mudando no meio."""
    caso = getattr(sistema_teste, "PEDIDO_UPAR", None)
    if not caso:
        return
    controle, M = pathlib.Path(env["FAKE_DIR"]), {"X-Mesa": "1"}
    camp, arq = pasta / "campanha", pasta / "personagens" / "teste-upar.md"
    fase = getattr(sistema, "EVOLUIR_MODO", "livre") == "fase"

    def comando(*args):
        return subprocess.run([sys.executable, "ferramentas/evoluir.py", *args], cwd=str(pasta), capture_output=True, text=True,
                              encoding="utf-8", env=dict(env, PYTHONIOENCODING="utf-8"))

    def zerar(dono=""):
        for f in ("evolucao.json", "combate.json"):
            apagar(camp / f)
        arq.write_text(caso["md"].replace("- Jogador:", f"- Jogador: {dono} ", 1) if dono else caso["md"], encoding="utf-8")
        for quem, o_que in caso.get("mestres", ()):
            comando("mestre", quem, o_que)
        if fase:
            comando("abrir")
        return arq.read_text(encoding="utf-8")

    secao("Upar pela mesa: quem e quando")
    for f in (pasta / "personagens").glob("teste-*.md"):
        f.unlink()
    antes = zerar()
    (camp / ".personagem").write_text(arq.name, encoding="utf-8")
    srv = Servidor(pasta, env, grupo=False).abrir()
    try:
        info = lambda: srv.req("GET", "/api/evolucao?ficha=" + arq.name)[1]
        pedido = lambda **k: dict({"arquivo": arq.name, "marca": info().get("marca")}, **dict(caso["pedido"], **k))
        upar = lambda corpo, h=M: srv.req("POST", "/api/evoluir", corpo, headers=h)
        igual = lambda: arq.read_text(encoding="utf-8") == antes
        i = info()
        check(i.get("pode") is True and i.get("marca"), "fora de combate, a árvore deixa upar", i)
        check(upar(pedido(), {})[0] == 403 and upar(pedido(), dict(M, **{"Cf-Ray": "x"}))[0] == 401 and igual(), "outro site ou alguém de fora sem a chave: recusado")
        check(upar(pedido(marca="0" * 16))[0] == 409 and upar(pedido(marca=None))[0] == 409 and igual(), "ficha que mudou no meio: recusado")
        for ruim in ("../campanha/estado-atual.md", "ficha-modelo.md", "nao-existe.md", "C:\\Windows\\win.ini"):
            st, r = upar(pedido(arquivo=ruim))
            check(st == 400 and igual(), f"arquivo estranho é recusado ({ruim})", r)
        for ruim in (None, "x", 5, {}, [], [None], [[]], [{"k": {}}], [{"k": "a|Força"}] * 40, [{"k": "nada|disso"}]):
            st, r = upar(pedido(escolhas=ruim))
            if st != 400 or not igual():
                check(False, f"escolhas tortas são recusadas ({str(ruim)[:40]})", r)
        check(igual(), "nenhum pedido torto mexe na ficha")
        (camp / "combate.json").write_text(json.dumps({"turno": 1, "ordem": [{"nome": "Capanga", "ini": 9}], "vez": 0}), encoding="utf-8")
        st, r = upar(pedido())
        check(st == 409 and "combate" in txt(r) and info()["pode"] is False and igual(), "no meio do combate não dá", r)
        apagar(camp / "combate.json")
        comando("fechar", "perseguição no cais")
        st, r = upar(pedido())
        check(st == 409 and "perseguição no cais" in txt(r) and igual(), "cena tensa: o Narrador fecha e o jogador vê o motivo", r)
        comando("abrir")
        check(info()["pode"] is True, "o Narrador abre de novo")
        (controle / "lento.flag").write_text("1")
        t = threading.Thread(target=lambda: urllib.request.urlopen(urllib.request.Request(srv.base + "/api/enviar", method="POST",
            data=json.dumps({"texto": "Olho em volta."}).encode(), headers=dict(M, **{"Content-Type": "application/json"})), timeout=90).read(), daemon=True)
        t.start()
        esperar(lambda: not info()["pode"], 15)
        st, r = upar(pedido())
        check(st == 409 and "Narrador" in txt(r) and igual(), "com o Narrador escrevendo, espera", r)
        (controle / "lento.flag").unlink()
        t.join(60)
        apagar(camp / "combate.json")       # o Narrador falso abre um combate em cada resposta
        antes = zerar()
        corpo, saida = pedido(), []
        ts = [threading.Thread(target=lambda: saida.append(upar(corpo))) for _ in range(12)]
        for x in ts:
            x.start()
        for x in ts:
            x.join()
        boas = [r for st, r in saida if st == 200]
        novo = arq.read_text(encoding="utf-8")
        check(len(boas) == 1 and novo != antes, "12 cliques ao mesmo tempo: aplica uma vez só", [st for st, _ in saida])
        falta = [x for x in caso["espera"] if x not in novo]
        check(not falta, "a ficha ficou como o sistema manda", falta)
        check(srv.req("GET", "/api/estado")[1]["ficha"] == boas[0]["ficha"], "a ficha da mesa já mostra o novo valor")
        copias = [p for p in (camp / ".evolucao").glob("*.md") if p.read_text(encoding="utf-8") == antes]
        check(copias, "a ficha de antes fica guardada")
        with urllib.request.urlopen(urllib.request.Request(srv.base + "/api/enviar", method="POST", data=json.dumps({"texto": "Sigo."}).encode(),
                                                           headers=dict(M, **{"Content-Type": "application/json"})), timeout=60) as resp:
            resp.read()
        # o pedido do jogador, e não o das anotações, que pode vir logo depois quando a conversa está longa
        ps = [p for p in (controle / "pedidos.log").read_text(encoding="utf-8").split("=== PEDIDO") if "Sigo." in p and "JÁ foram atualizados" in p]
        check(len(ps) == 1 and boas[0]["resumo"][0] in ps[0], "o Narrador fica sabendo, para não aplicar de novo")
        apagar(camp / "combate.json")
        antes = zerar()
        antes += "\n- Situação: " + sistema_teste.SITUACOES_FIM[0] + "\n"
        arq.write_text(antes, encoding="utf-8")
        check(upar(pedido())[0] == 409 and igual(), "personagem fora de jogo não upa")
    finally:
        (controle / "lento.flag").unlink(missing_ok=True)
        srv.derrubar()
        apagar(arq)
    apagar(camp / ".personagem")

    secao("Upar em grupo: cada um na própria ficha")
    srv = Servidor(pasta, env, grupo=True).abrir()
    aparelhos = {}                      # Iara e Davi só existem aqui: outras etapas prendem os nomes delas
    try:
        T = {"Ana": entrar(srv, "Ana", aparelhos, anfitriao=True), "Iara": entrar(srv, "Iara", aparelhos), "Davi": entrar(srv, "Davi", aparelhos)}
        st, r = srv.req("POST", "/api/enviar-ficha", {"markdown": caso["md"].replace("- Jogador:", "- Jogador: Iara ", 1)}, token=T["Iara"])
        check(st == 200, "Iara entra com a ficha", r)
        arq = pasta / "personagens" / r["arquivo"]
        for quem, o_que in caso.get("mestres", ()):
            comando("mestre", quem, o_que)
        if fase:
            comando("abrir")
        antes = arq.read_text(encoding="utf-8")
        ver = lambda q: srv.req("GET", "/api/evolucao?ficha=" + arq.name, token=T[q])[1]
        corpo = lambda q: dict(caso["pedido"], arquivo=arq.name, marca=ver(q).get("marca"))
        st, r = srv.req("POST", "/api/evoluir", corpo("Davi"), token=T["Davi"])
        check(st == 409 and "outro jogador" in txt(r) and ver("Davi")["pode"] is False and igual(), "Davi não upa a ficha da Iara", r)
        check(srv.req("POST", "/api/evoluir", corpo("Iara"))[0] == 401 and igual(), "sem entrar na mesa: recusado")
        c, saida = corpo("Iara"), []
        ts = [threading.Thread(target=lambda q=q: saida.append(srv.req("POST", "/api/evoluir", c, token=T[q])[0])) for q in ("Iara", "Ana", "Iara", "Ana", "Davi", "Iara")]
        for x in ts:
            x.start()
        for x in ts:
            x.join()
        novo = arq.read_text(encoding="utf-8")
        check(saida.count(200) == 1 and not [x for x in caso["espera"] if x not in novo], "Iara e a anfitriã clicando juntas: aplica uma vez só", saida)
        check(srv.req("GET", "/api/estado", token=T["Iara"])[1]["ficha"]["nome"] in caso["md"], "a ficha continua aberta para a Iara")
    finally:
        srv.derrubar()
        apagar(arq)
        for f in ("evolucao.json", "combate.json"):
            apagar(camp / f)


def testes_oficina(pasta, env):
    """A fila da placa de vídeo, uma só para todas as mesas (com um motor falso, sem placa nem modelos)."""
    secao("Fila única da placa de vídeo (oficina.py)")
    codigo = r"""
import json, os, sys, threading, time
sys.path.insert(0, sys.argv[1])
os.environ["MESA_DADOS"] = sys.argv[2]
import oficina
quem, n, atraso, fundo = sys.argv[2], int(sys.argv[3]), float(sys.argv[4]), sys.argv[5] == "fundo"
time.sleep(atraso)
saida, visto = [], []
def uma(i):
    oficina.rotular(f"img{i}", fundo)
    try:
        r = oficina.imagem(f"{quem}-{i}" + (" FALHAR" if quem == "F" else ""), "1024x1024", "low", [b"x"]); saida.append([time.time(), r[2:].decode()])
    except oficina.ErroOficina as e:
        saida.append([time.time(), "erro " + str(e)])
ts = [threading.Thread(target=uma, args=(i,)) for i in range(n)]
for t in ts: t.start(); time.sleep(0.05)
if quem == "A":
    time.sleep(1.0); visto = [oficina.na_frente(f"img{i}") for i in range(n)]
for t in ts: t.join()
e = oficina.estado()
print(json.dumps({"saida": saida, "visto": visto, "pid": json.loads(oficina.ESTADO.read_text())["pid"], "depois": oficina.na_frente("img0")}))
"""
    def mesa(quem, n, atraso=0.0, fundo=""):
        return subprocess.Popen([sys.executable, "-c", codigo, str(pasta / "ferramentas"), quem, str(n), str(atraso), fundo or "-"],
                                env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
    def ler(p):
        s, e = p.communicate(timeout=120)
        return json.loads(s) if s.strip() else check(False, "a mesa falou com a oficina", e[-600:]) or {"saida": [], "visto": [], "pid": 0}
    ps = [mesa("E", 2, 1.2, "fundo"), mesa("A", 3), mesa("B", 2, 0.3), mesa("C", 1, 0.3)]
    r = [ler(p) for p in ps]
    check(len({x["pid"] for x in r}) == 1, "várias mesas abrindo juntas: um processo só", [x["pid"] for x in r])
    todas = sorted(s for x in r for s in x["saida"])
    ordem = [t[1] for t in todas]
    check(len(ordem) == 8 and not [o for o in ordem if o.startswith("erro")], "todas as imagens saem", ordem)
    check(all(b[0] - a[0] > 0.45 for a, b in zip(todas, todas[1:])), "uma imagem por vez na placa", [round(b[0] - a[0], 2) for a, b in zip(todas, todas[1:])])
    pos = {o: i for i, o in enumerate(ordem)}
    check(pos["C-0"] < pos["A-2"] and pos["B-0"] < pos["A-2"], "as mesas se alternam: ninguém espera uma mesa inteira", ordem)
    check(all(o.startswith("E-") for o in ordem[-2:]), "os pedidos de fundo (estúdio) ficam para o fim", ordem)
    v = r[1]["visto"]
    check(len(v) == 3 and v[-1] is not None and v[-1] >= 2 and r[1].get("depois") is None, "cada imagem sabe quantas há na frente", v)
    f = ler(mesa("F", 1))
    check(f["saida"] and f["saida"][0][1].startswith("erro falha de teste"), "o erro de uma imagem volta para a mesa certa", f["saida"])
    voz = r"""
import os, sys, threading, time, json
sys.path.insert(0, sys.argv[1])
import oficina
t = time.time(); r = {}
def img(): oficina.imagem("LONGA", "1024x1024", "low", []); r["img"] = time.time() - t
hs = [threading.Thread(target=img) for _ in range(3)]
[h.start() for h in hs]; time.sleep(0.2)
txt, ok = oficina.voz(b"abc", "Recife"); r["voz"] = time.time() - t; r["txt"] = txt
[h.join() for h in hs]
import http.client
e = json.loads(oficina.ESTADO.read_text()); c = http.client.HTTPConnection("127.0.0.1", e["porta"]); c.request("GET", "/estado"); r["semchave"] = c.getresponse().status
print(json.dumps(r))
"""
    s = subprocess.run([sys.executable, "-c", voz, str(pasta / "ferramentas")], env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
    v = json.loads(s.stdout) if s.stdout.strip() else {}
    check(v.get("txt") == "3 bytes; Recife" and v.get("voz", 9) < v.get("img", 0), "a fala passa na frente das imagens", v or s.stderr[-400:])
    check(v.get("semchave") == 403, "sem a chave, a oficina não atende")
    for _ in range(60):
        if not (pasta / "_oficina" / "estado.json").exists():
            break
        time.sleep(0.5)
    check(not (pasta / "_oficina" / "estado.json").exists(), "sem uso, a oficina fecha sozinha e libera a memória")


def testes_perfil_e_oneshot(pasta, env):
    """A mesa aberta pelo menu principal para um convidado: dados numa pasta própria (MESA_DADOS), a IA e as chaves
    do dono, o link e o túnel do menu. E a one-shot: começar, virar campanha, encerrar."""
    secao("Perfil de convidado (menu principal) e one-shot")
    dados = pasta / "_perfil-convidado"
    (dados / "personagens").mkdir(parents=True)
    shutil.copytree(pasta / "modelos" / "campanha-em-branco", dados / "campanha")
    (dados / "campanha" / "sessoes").mkdir(exist_ok=True)
    (dados / "campanha" / ".trilha-clima").write_text("desligada", encoding="utf-8")
    shutil.copy2(pasta / "personagens" / "ficha-modelo.md", dados / "personagens" / "ficha-modelo.md")
    chave = "CHAVE-DO-CONVIDADO-123"
    (dados / "config-interface.json").write_text(json.dumps({"chave_anfitriao": chave, "trilha_no_pc": True,
                                                            "provedor": "deepseek"}), encoding="utf-8")
    dono_antes = (pasta / "ferramentas" / "config-interface.json").read_text(encoding="utf-8")
    formato_dono = (pasta / "campanha" / ".formato").exists()
    salvas_dono = sorted(p.name for p in (pasta / "campanhas-salvas").glob("*")) if (pasta / "campanhas-salvas").exists() else []
    srv = Servidor(pasta, dict(env, MESA_DADOS=str(dados), MESA_HUB="1", MESA_CONVIDADO="1"), grupo=False).abrir()
    try:
        M = {"X-Mesa": "1"}
        st, m = srv.req("GET", "/api/modo", headers={"X-Chave": chave})
        check(st == 200 and m.get("chave") == chave, "pelo menu, o dono da mesa é reconhecido (a página guarda a chave)", m)
        st, m = srv.req("GET", "/api/modo", headers={"X-Chave": "errada"})
        check("chave" not in m, "com outra chave, a mesa não entrega a chave do anfitrião", m)
        check(srv.req("GET", "/api/estado", headers={"X-Remoto": "1"})[0] == 401,
              "pedido de fora repassado pelo menu: sem a chave, não entra")
        check(srv.req("GET", "/api/estado", headers={"X-Remoto": "1", "X-Chave": chave})[0] == 200,
              "pedido de fora repassado pelo menu: com a chave do anfitrião, entra")
        st, c = srv.req("GET", "/api/config")
        check(c.get("convidado") is True and c.get("provedor") == "claude" and c.get("trilha_no_pc") is False,
              "convidado usa a IA do dono e nunca toca música no PC do dono", c)
        st, r = srv.req("POST", "/api/config", {"provedor": "deepseek", "chave_deepseek": "sk-x", "senha_grupo": "abcd9"}, headers=M)
        check(st == 200 and r["config"]["provedor"] == "claude" and not r["config"]["tem_chave_deepseek"],
              "convidado não troca a IA nem as chaves", r.get("config", {}).get("provedor"))
        st, r = srv.req("POST", "/api/config", {"modelo_claude": "opus", "esforco": "max"}, headers=M)
        check(st == 200 and r["config"]["modelo_claude"] == "sonnet" and r["config"]["esforco"] == "medium",
              "convidado não passa de Sonnet nem de esforço médio (Opus e máximo viram Sonnet e médio)", r.get("config"))
        for modelo, esforco in (("", ""), ("fable", "high"), ("sonnet[1m]", "xhigh"), ("claude-opus-5-5", "low")):
            st, r = srv.req("POST", "/api/config", {"modelo_claude": modelo, "esforco": esforco}, headers=M)
            check(r["config"]["modelo_claude"] == "sonnet" and r["config"]["esforco"] in ("medium", "low"),
                  f"convidado: '{modelo or 'padrão'}' / '{esforco or 'padrão'}' fica dentro do limite", r.get("config"))
        st, r = srv.req("POST", "/api/config", {"modelo_claude": "haiku", "esforco": "low"}, headers=M)
        check(r["config"]["modelo_claude"] == "haiku" and r["config"]["esforco"] == "low",
              "convidado pode escolher menos: Haiku e esforço baixo", r.get("config"))
        cfg_conv = json.loads((dados / "config-interface.json").read_text(encoding="utf-8"))
        cfg_conv.update({"modelo_claude": "opus", "esforco": "max"})   # mesmo mexendo no arquivo, o limite vale
        (dados / "config-interface.json").write_text(json.dumps(cfg_conv), encoding="utf-8")
        check((pasta / "ferramentas" / "config-interface.json").read_text(encoding="utf-8") == dono_antes,
              "a configuração do dono fica intacta")
        check(srv.req("POST", "/api/modelos", {"componente": "imagens"}, headers=M)[0] == 403,
              "convidado não instala modelos de IA no PC do dono")
        st, cel = srv.req("GET", "/api/celular", headers={"X-Tunel": "ok", "X-Link-Pessoal": "https://x.test/?perfil=abc"})
        check(cel.get("link") == "https://x.test/?perfil=abc", "📱 pelo menu: o link pessoal do perfil (abre o menu)", cel)
        st, cel = srv.req("GET", "/api/celular", headers={"X-Tunel": "espera"})
        check(not cel.get("link") and cel.get("no_ar_espera"), "📱 pelo menu: espera o link público do menu ficar no ar", cel)

        st, r = srv.req("POST", "/api/cronica", {"acao": "nova", "formato": "oneshot"}, headers=M)
        check(st == 200 and "ONE-SHOT" in r.get("pedido", ""), "nova one-shot: o pedido ao Narrador fala da one-shot", r)
        controle = pathlib.Path(env["FAKE_DIR"])
        r = urllib.request.Request(srv.base + "/api/enviar", data=json.dumps({"texto": "Começar"}).encode(), method="POST",
                                   headers={"X-Mesa": "1", "Content-Type": "application/json"})
        with urllib.request.urlopen(r, timeout=60) as resp:
            resp.read()
        cmd = (controle / "pedidos.log").read_text(encoding="utf-8").split("=== PEDIDO")[-1].splitlines()[0]
        check("Read(**)," not in cmd and "Bash(grep" not in cmd and "--disallowedTools" in cmd and "config-interface.json" in cmd,
              "o Narrador de um convidado não lê fora da pasta dele nem as chaves do dono", cmd[:300])
        check("--model sonnet" in cmd and "--effort medium" in cmd and "opus" not in cmd and "--effort max" not in cmd,
              "o Narrador de um convidado roda no máximo com Sonnet e esforço médio", cmd[:300])

        secao("O menu vê a mesa do amigo e encerra a sessão dele")
        MH = {"X-Chave": chave, "X-Menu": "1"}
        status = lambda: srv.req("GET", "/api/modo", headers=MH)[1].get("status") or {}
        s = status()
        check({"narrando", "online", "atividade", "pendente", "encerrando"} <= set(s) and s["pendente"] and not s["narrando"],
              "o menu vê se a mesa está em jogo (sem nada do conteúdo da campanha)", s)
        check("status" not in srv.req("GET", "/api/modo", headers={"X-Chave": chave})[1]
              and "status" not in srv.req("GET", "/api/modo", headers=dict(MH, **{"X-Remoto": "1"}))[1],
              "o status é só para o menu, neste PC")
        check(srv.req("POST", "/api/menu-encerrar", {}, headers={"X-Chave": "errada", "X-Menu": "1"})[0] == 403
              and srv.req("POST", "/api/menu-encerrar", {}, headers=dict(MH, **{"X-Remoto": "1"}))[0] == 403,
              "ninguém de fora encerra a sessão pelo caminho do menu")
        srv.req("GET", "/api/estado", headers={"X-Remoto": "1", "X-Chave": chave})
        check(status().get("online") == ["solo"], "o menu vê que a página está aberta num aparelho", status())
        st, r = srv.req("POST", "/api/menu-encerrar", {}, headers=MH)
        check(st == 200 and r.get("situacao") == "encerrando", "o menu pede o fim da sessão", r)
        check(esperar(lambda: not status().get("encerrando"), 30), "o Narrador termina o fim da sessão", status())
        ped = ultimo_pedido(controle)
        check("fim da sessão" in ped and "encerrou esta sessão pelo menu" in ped and "experiência" in ped,
              "o pedido é o mesmo do botão Encerrar sessão (resumo, experiência, gancho)", ped[-400:])
        check(not status().get("pendente"), "depois do fim, não há sessão para encerrar", status())
        st, r = srv.req("POST", "/api/menu-encerrar", {}, headers=MH)
        check(st == 200 and r.get("situacao") == "nada", "encerrar de novo: nada a fazer (o Narrador não repete o fim)", r)
        check((dados / "campanha" / ".formato").read_text(encoding="utf-8").strip() == "oneshot",
              "a one-shot fica marcada na campanha do convidado")
        check((pasta / "campanha" / ".formato").exists() == formato_dono, "a campanha do dono não é tocada")
        check(srv.req("GET", "/api/campanhas")[1].get("formato") == "oneshot", "o botão Campanha sabe que é uma one-shot")
        st, r = srv.req("POST", "/api/oneshot", {"acao": "campanha"}, headers=M)
        check(st == 400, "one-shot que ainda não começou não vira campanha (não há história ainda)", r)
        cron = dados / "campanha" / "cronica.md"
        cron.write_text(cron.read_text(encoding="utf-8") + "\n- Nome da crônica: One-shot de teste\n", encoding="utf-8")
        st, r = srv.req("POST", "/api/oneshot", {"acao": "encerrar"}, headers=M)
        check(st == 200 and "ENCERRAR" in r.get("pedido", "") and
              (dados / "campanha" / ".formato").read_text(encoding="utf-8").strip() == "oneshot-encerrada",
              "encerrar a one-shot: o Narrador narra o epílogo e ela fica marcada como encerrada", r)
        st, r = srv.req("POST", "/api/oneshot", {"acao": "campanha"}, headers=M)
        check(st == 200 and "CAMPANHA" in r.get("pedido", "") and not (dados / "campanha" / ".formato").exists(),
              "a one-shot vira campanha (mesmo depois de encerrada)", r)
        st, r = srv.req("POST", "/api/campanha", {"acao": "nova", "formato": "oneshot"}, headers=M)
        salvas = list((dados / "campanhas-salvas").glob("*"))
        agora_dono = sorted(p.name for p in (pasta / "campanhas-salvas").glob("*")) if (pasta / "campanhas-salvas").exists() else []
        check(st == 200 and salvas and (dados / "campanha" / ".formato").exists() and agora_dono == salvas_dono,
              "a campanha guardada vai para a pasta do convidado, não para a do dono", [p.name for p in salvas])
        st, lc = srv.req("GET", "/api/cronicas")
        check(any(c["formato"] == "campanha" for c in lc.get("cronicas", [])), "a lista de crônicas mostra o formato", lc)
        # narração curta: escolhida ao criar, trocada no botão Campanha, lembrada ao Narrador em toda mensagem
        def falar(t):
            r = urllib.request.Request(srv.base + "/api/enviar", data=json.dumps({"texto": t}).encode(), method="POST",
                                       headers={"X-Mesa": "1", "Content-Type": "application/json"})
            with urllib.request.urlopen(r, timeout=60) as resp:
                resp.read()
            return ultimo_pedido(controle)
        curta = lambda: srv.req("GET", "/api/campanhas")[1].get("narracao_curta")
        ped = falar("Olho em volta.")
        check(curta() is False and "NARRAÇÃO CURTA" not in ped and "narração curta" not in ped,
              "sem escolher, a narração é a normal", ped[-300:])
        check(srv.req("POST", "/api/narracao", {"curta": True})[0] == 403, "outro site aberto não troca a narração")
        st, r = srv.req("POST", "/api/narracao", {"curta": True}, headers=M)
        (controle / "extra.txt").write_text("palavra " * 200, encoding="utf-8")
        ped = falar("Abro a gaveta.")
        (controle / "extra.txt").unlink()
        check(st == 200 and curta() is True and "NARRAÇÃO CURTA" in ped and "narração curta ligada" in ped,
              "ligada no meio do jogo, o Narrador recebe o modo curto e o lembrete", ped[-300:])
        ped = falar("Fecho a gaveta.")
        check("longa demais para a narração curta" in ped, "escreveu demais: a mesa pede para cortar na próxima", ped[-400:])
        check("longa demais" not in falar("Espero."), "resposta curta não gera reclamação")
        srv.req("POST", "/api/narracao", {"curta": False}, headers=M)
        ped = falar("Saio dali.")
        check(curta() is False and "NARRAÇÃO CURTA (" not in ped and "narração curta foi DESLIGADA" in ped,
              "desligada, o Narrador é avisado para voltar ao tamanho normal", ped[-300:])
        st, r = srv.req("POST", "/api/campanha", {"acao": "nova", "formato": "oneshot", "narracao": "curta"}, headers=M)
        check(st == 200 and curta() is True, "a história nova já começa com a narração escolhida", r)
        cron.write_text(cron.read_text(encoding="utf-8") + "\n- Nome da crônica: Curta de teste\n", encoding="utf-8")
        srv.req("POST", "/api/campanha", {"acao": "nova"}, headers=M)
        check(curta() is False and any(c.get("narracao_curta") for c in srv.req("GET", "/api/cronicas")[1].get("cronicas", [])),
              "a escolha fica guardada com cada campanha")
        # duas histórias com o mesmo nome no mesmo dia: guardar uma não apaga a outra
        guardadas = lambda: {p.name for p in (dados / "campanhas-salvas").glob("*")}
        antes, original = guardadas(), cron.read_text(encoding="utf-8")
        for marca in ("PRIMEIRA", "SEGUNDA"):
            cron.write_text(original + f"\n- Nome da crônica: Gêmeas\n{marca}\n", encoding="utf-8")
            srv.req("POST", "/api/campanha", {"acao": "nova"}, headers=M)
        novas = sorted(guardadas() - antes)
        textos = [(dados / "campanhas-salvas" / n / "campanha" / "cronica.md").read_text(encoding="utf-8") for n in novas]
        check(len(novas) == 2 and any("PRIMEIRA" in t for t in textos) and any("SEGUNDA" in t for t in textos),
              "duas histórias com o mesmo nome no mesmo dia ficam guardadas separadas", novas)
        if len(novas) == 2:
            srv.req("POST", "/api/campanha", {"acao": "carregar", "id": novas[1]}, headers=M)
            srv.req("POST", "/api/campanha", {"acao": "nova"}, headers=M)
            check(guardadas() == antes | set(novas), "carregar e guardar de novo não cria cópia repetida", sorted(guardadas()))
    finally:
        srv.derrubar()
    r = subprocess.run([sys.executable, str(pasta / "ferramentas" / "rolar.py"), *sistema_teste.ROLAGENS_EXEMPLO[-1], "--motivo", "perfil"],
                       capture_output=True, text=True, encoding="utf-8", cwd=str(pasta),
                       env=dict(env, MESA_DADOS=str(dados), PYTHONIOENCODING="utf-8"))
    log = dados / "campanha" / "rolagens.log"
    check(r.returncode == 0 and log.exists() and "perfil" in log.read_text(encoding="utf-8"),
          "com MESA_DADOS, o rolar.py anota as rolagens na campanha do perfil", r.stderr)


def montar_solo(pasta):
    """Depois do grupo: a mesma cópia, com uma ficha para o modo solo."""
    (pasta / "personagens" / "teste-solo.md").write_text(ficha("Teste Solo"), encoding="utf-8")
    (pasta / "campanha" / ".personagem").write_text("teste-solo.md", encoding="utf-8")
    return pasta


if __name__ == "__main__":
    sys.exit(main())
