#!/usr/bin/env python3
"""
Interface gráfica da mesa: chat com o Narrador (Claude Code) e a ficha do personagem ao vivo, no navegador.

Uso:
  py -3.12 ferramentas/interface.py                 # retoma a conversa da interface (ou a última do terminal)
  py -3.12 ferramentas/interface.py --nova "texto"  # começa uma conversa nova e já envia "texto"
  py -3.12 ferramentas/interface.py --sem-navegador # só abre o servidor (http://127.0.0.1:8765)

Como funciona: cada mensagem do jogador roda `claude -p` (modo sem terminal) retomando a mesma sessão,
e a resposta chega em fluxo na página. A ficha (personagens/*.md) e o estado da cena
(campanha/estado-atual.md) são lidos de novo sempre que os arquivos mudam.
A sessão em uso fica em campanha/.sessao-interface; o histórico do chat em campanha/chat.jsonl.
As configurações (engrenagem na página: provedor Claude/DeepSeek, modelo, esforço, conversa nova a cada
inicialização) ficam em ferramentas/config-interface.json (tem a chave da DeepSeek: não compartilhe).
"""
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

AQUI = pathlib.Path(__file__).resolve().parent
RAIZ = AQUI.parent
CAMPANHA = RAIZ / "campanha"
PERSONAGENS = RAIZ / "personagens"
PAGINA = AQUI / "interface.html"
SESSAO = CAMPANHA / ".sessao-interface"
CHAT = CAMPANHA / "chat.jsonl"
PORTA = 8765
CONFIG = AQUI / "config-interface.json"
MARCA_NOVA = "NOVA"        # conteúdo de SESSAO que pede uma conversa nova na próxima mensagem
DEEPSEEK_URL = "https://api.deepseek.com/anthropic"   # API da DeepSeek compatível com a da Anthropic

CONFIG_PADRAO = {
    "nova_conversa_ao_iniciar": False,
    "provedor": "claude",              # "claude" ou "deepseek"
    "modelo_claude": "sonnet",         # "" = o padrão do Claude Code
    "esforco": "medium",               # "" = padrão; low, medium, high, xhigh, max
    "modelo_deepseek": "deepseek-chat",
    "chave_deepseek": "",
}

trava = threading.Lock()
processo_atual = None
pedido_inicial = None      # texto a enviar sozinho ao abrir (modo --nova)


# ---------------------------------------------------------------- configurações

def ler_config():
    cfg = dict(CONFIG_PADRAO)
    try:
        cfg.update(json.loads(CONFIG.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return cfg


def config_publica():
    """O que a página pode ver: tudo menos a chave (só se ela existe)."""
    cfg = ler_config()
    chave = cfg.pop("chave_deepseek", "") or os.environ.get("DEEPSEEK_API_KEY", "")
    cfg["tem_chave_deepseek"] = bool(chave)
    return cfg


def salvar_config(novo):
    cfg = ler_config()
    antes = cfg["provedor"]
    if novo.get("provedor") in ("claude", "deepseek"):
        cfg["provedor"] = novo["provedor"]
    if novo.get("esforco", "") in ("", "low", "medium", "high", "xhigh", "max"):
        cfg["esforco"] = novo.get("esforco", "")
    for k in ("modelo_claude", "modelo_deepseek"):
        if k in novo:
            cfg[k] = re.sub(r"[^\w.\-\[\]]", "", str(novo[k]))[:80]
    if "nova_conversa_ao_iniciar" in novo:
        cfg["nova_conversa_ao_iniciar"] = bool(novo["nova_conversa_ao_iniciar"])
    if (novo.get("chave_deepseek") or "").strip():
        cfg["chave_deepseek"] = novo["chave_deepseek"].strip()
    CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    if cfg["provedor"] != antes:
        # a conversa de um provedor não pode ser retomada pelo outro: a próxima mensagem começa do zero
        SESSAO.write_text(MARCA_NOVA, encoding="utf-8")
    return cfg["provedor"] != antes


def arquivar_chat():
    if CHAT.exists():
        CHAT.rename(CHAT.with_name(f"chat-{time.strftime('%Y%m%d-%H%M%S')}.jsonl"))


# ---------------------------------------------------------------- modelos de IA local e versão

def modelos_status():
    sys.path.insert(0, str(AQUI))
    import instalar_modelos
    st = instalar_modelos.status()
    try:
        st["versao"] = json.loads((RAIZ / ".instalacao" / "versao.json").read_text(encoding="utf-8"))
        st["versao"].pop("arquivos", None)
    except (OSError, ValueError):
        st["versao"] = None
    return st


def baixar_modelo(comp):
    """Abre o instalador de modelos em segundo plano; o andamento vai para ferramentas/modelos.log."""
    sys.path.insert(0, str(AQUI))
    import instalar_modelos
    if comp not in instalar_modelos.COMPONENTES:
        return {"ok": False, "erro": "componente desconhecido"}
    if instalar_modelos.em_andamento():
        return {"ok": False, "erro": "Já tem um download em andamento."}
    log = open(instalar_modelos.LOG, "w", encoding="utf-8")
    flags = 0x08000000 if os.name == "nt" else 0   # CREATE_NO_WINDOW
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
    subprocess.Popen([sys.executable, str(AQUI / "instalar_modelos.py"), comp], cwd=str(RAIZ),
                     stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=flags, env=env)
    return {"ok": True}


# ---------------------------------------------------------------- ficha

def ficha_atual():
    fichas = [f for f in PERSONAGENS.glob("*.md") if f.name != "ficha-modelo.md"]
    return max(fichas, key=lambda f: f.stat().st_mtime) if fichas else None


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


def ler_ficha():
    arq = ficha_atual()
    if not arq:
        return None
    md = arq.read_text(encoding="utf-8")
    secoes = {}
    partes = re.split(r"^## +", md, flags=re.M)
    topo = partes[0]
    for p in partes[1:]:
        titulo, _, corpo = p.partition("\n")
        secoes[titulo.strip()] = corpo

    def secao(prefixo):
        for t, c in secoes.items():
            if t.lower().startswith(prefixo.lower()):
                return c
        return ""

    nome = re.search(r"^#\s*(?:Ficha\s*[—-]\s*)?(.+)$", topo, re.M)
    cab = []
    for l in topo.splitlines():
        if l.startswith("- "):
            for item in re.split(r"\s{2,}-\s+|\s+-\s+(?=[A-ZÀ-Ú][^:]{0,25}:)", l[2:]):
                k, _, v = item.partition(":")
                if k.strip():
                    cab.append([k.strip(), v.strip()])

    trac = secao("Traços")
    hum = re.search(r"Humanidade:\s*(\d+)", trac)
    fdv = re.search(r"Força de Vontade permanente:\s*(\d+)\s*atual:\s*(\d+)", trac)
    sang = re.search(r"Pontos de Sangue:\s*atual\s*(\d+|_+)\s*/\s*máx\.?\s*(\d+)", trac)
    turno = re.search(r"gasto por turno:\s*(\d+)", trac)

    vit = []
    for l in linhas_tabela(secao("Vitalidade"))[1:]:
        if len(l) >= 3:
            marca = l[2].strip("[] ")
            vit.append({"nivel": l[0], "pen": l[1], "dano": marca})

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
    for t in ("Qualidades", "Perturbações", "Notas"):
        c = secao(t).strip()
        if c:
            extras[t.split(" (")[0]] = c

    return {
        "arquivo": arq.name,
        "nome": nome.group(1).strip() if nome else arq.stem,
        "cabecalho": cab,
        "atributos": tabela_em_pares(secao("Atributos")),
        "habilidades": tabela_em_pares(hab),
        "especializacoes": esp.group(1).strip() if esp else "",
        "vantagens": vant,
        "humanidade": int(hum.group(1)) if hum else None,
        "fdv": {"perm": int(fdv.group(1)), "atual": int(fdv.group(2))} if fdv else None,
        "sangue": {"atual": numero(sang.group(1)) or 0, "max": int(sang.group(2)),
                   "turno": int(turno.group(1)) if turno else 1} if sang else None,
        "vitalidade": vit,
        "xp": {"total": int(total.group(1)) if total else 0, "disp": int(disp.group(1)) if disp else 0},
        "extras": extras,
    }


def ler_cena():
    try:
        est = (CAMPANHA / "estado-atual.md").read_text(encoding="utf-8")
    except OSError:
        return {}
    cena = {}
    for chave in ("Sessão atual", "Noite no jogo", "Local", "Voz", "Trilha sonora"):
        m = re.search(rf"^- {re.escape(chave)}:\s*(.*)$", est, re.M)
        if m:
            cena[chave] = m.group(1).strip()
    return cena


def versao():
    arqs = [ficha_atual(), CAMPANHA / "estado-atual.md"]
    return str(sum(a.stat().st_mtime_ns for a in arqs if a and a.exists()))   # texto: número grande demais p/ JS


# ---------------------------------------------------------------- histórico

def salvar_chat(quem, texto, extra=None):
    reg = {"quem": quem, "texto": texto, "hora": time.strftime("%Y-%m-%d %H:%M")}
    if extra:
        reg.update(extra)
    with CHAT.open("a", encoding="utf-8") as f:
        f.write(json.dumps(reg, ensure_ascii=False) + "\n")


def ler_chat(limite=400):
    if not CHAT.exists():
        return []
    linhas = CHAT.read_text(encoding="utf-8").splitlines()[-limite:]
    saida = []
    for l in linhas:
        try:
            saida.append(json.loads(l))
        except ValueError:
            pass
    return saida


# ---------------------------------------------------------------- Narrador (claude -p)

def resumo_ferramenta(nome, entrada):
    cmd = entrada.get("command", "") if isinstance(entrada, dict) else ""
    if "rolar.py" in cmd:
        m = re.search(r'--motivo\s+"([^"]*)"', cmd)
        return "dados", (m.group(1) if m else "rolagem")
    if "falar.py" in cmd:
        return "voz", "voz do Narrador"
    if "trilha.py" in cmd:
        return "musica", "trilha: " + cmd.split("trilha.py", 1)[1].strip()
    if nome in ("Edit", "Write"):
        caminho = pathlib.Path(entrada.get("file_path", "")).name
        return "edicao", f"atualizou {caminho}"
    if nome in ("Read", "Grep", "Glob"):
        alvo = entrada.get("file_path") or entrada.get("pattern") or ""
        return "leitura", f"consultou {pathlib.Path(alvo).name if '/' in alvo or chr(92) in alvo else alvo}"
    return "outro", nome


def comando_claude(sessao_nova):
    exe = shutil.which("claude")
    if not exe and (pathlib.Path.home() / ".local/bin/claude.exe").exists():
        exe = str(pathlib.Path.home() / ".local/bin/claude.exe")   # instalador oficial, antes de reabrir o PC
    if not exe:
        raise RuntimeError("Não achei o comando 'claude' (Claude Code). Rode o instalador da mesa de novo.")
    args = [exe, "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
            "--permission-mode", "acceptEdits"]
    cfg = ler_config()
    env = dict(os.environ)
    if cfg["provedor"] == "deepseek":
        chave = cfg.get("chave_deepseek") or os.environ.get("DEEPSEEK_API_KEY", "")
        if not chave:
            raise RuntimeError("Falta a chave da API da DeepSeek: abra as configurações (⚙) e cole a chave.")
        modelo = cfg.get("modelo_deepseek") or "deepseek-chat"
        env.pop("ANTHROPIC_API_KEY", None)
        env.update({
            "ANTHROPIC_BASE_URL": DEEPSEEK_URL,
            "ANTHROPIC_AUTH_TOKEN": chave,
            "ANTHROPIC_MODEL": modelo,
            "ANTHROPIC_SMALL_FAST_MODEL": modelo,
            "ANTHROPIC_DEFAULT_HAIKU_MODEL": modelo,
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        })
        args += ["--model", modelo]
    else:
        if cfg.get("modelo_claude"):
            args += ["--model", cfg["modelo_claude"]]
        if cfg.get("esforco"):
            args += ["--effort", cfg["esforco"]]
    sessao = SESSAO.read_text(encoding="utf-8").strip() if SESSAO.exists() else ""
    if sessao_nova or sessao == MARCA_NOVA:
        pass
    elif sessao:
        args += ["--resume", sessao]
    else:
        args += ["--continue", "--fork-session"]   # pega a última conversa do terminal sem mexer nela
    return args, env


def conversar(texto, escrever, sessao_nova=False):
    """Envia `texto` ao Narrador e chama escrever(dict) para cada evento."""
    global processo_atual
    salvar_chat("jogador", texto)
    args, env = comando_claude(sessao_nova)
    flags = 0x08000000 if os.name == "nt" else 0   # CREATE_NO_WINDOW
    proc = subprocess.Popen(args, cwd=str(RAIZ), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, creationflags=flags, env=env)
    processo_atual = proc
    proc.stdin.write(texto.encode("utf-8"))
    proc.stdin.close()

    resposta, ferramentas = [], []
    com_delta = set()
    msg_atual = None
    dados_pendentes = {}
    try:
        for bruta in proc.stdout:
            try:
                ev = json.loads(bruta.decode("utf-8", errors="replace"))
            except ValueError:
                continue
            tipo = ev.get("type")
            if ev.get("session_id") and tipo in ("system", "result"):
                SESSAO.write_text(ev["session_id"], encoding="utf-8")
            if tipo == "stream_event":
                e = ev.get("event", {})
                if e.get("type") == "message_start":
                    msg_atual = e.get("message", {}).get("id")
                elif e.get("type") == "content_block_start" and e.get("content_block", {}).get("type") == "text":
                    if resposta and not "".join(resposta).endswith("\n\n"):
                        resposta.append("\n\n")
                        escrever({"tipo": "texto", "texto": "\n\n"})
                elif e.get("type") == "content_block_delta" and e.get("delta", {}).get("type") == "text_delta":
                    t = e["delta"]["text"]
                    com_delta.add(msg_atual)
                    resposta.append(t)
                    escrever({"tipo": "texto", "texto": t})
            elif tipo == "assistant":
                msg = ev.get("message", {})
                for bloco in msg.get("content", []):
                    if bloco.get("type") == "text" and msg.get("id") not in com_delta:
                        t = ("\n\n" if resposta else "") + bloco.get("text", "")
                        resposta.append(t)
                        escrever({"tipo": "texto", "texto": t})
                    elif bloco.get("type") == "tool_use":
                        cat, desc = resumo_ferramenta(bloco.get("name", ""), bloco.get("input", {}))
                        if cat in ("voz", "musica"):
                            continue
                        if cat == "dados":
                            dados_pendentes[bloco.get("id")] = desc
                            continue
                        ferramentas.append({"cat": cat, "texto": desc})
                        escrever({"tipo": "ferramenta", "cat": cat, "texto": desc})
            elif tipo == "user":
                for bloco in ev.get("message", {}).get("content", []):
                    if isinstance(bloco, dict) and bloco.get("type") == "tool_result" \
                            and bloco.get("tool_use_id") in dados_pendentes:
                        conteudo = bloco.get("content")
                        if isinstance(conteudo, list):
                            conteudo = "\n".join(c.get("text", "") for c in conteudo if isinstance(c, dict))
                        saida = str(conteudo or "").strip()
                        dados_pendentes.pop(bloco["tool_use_id"])
                        ferramentas.append({"cat": "dados", "texto": saida})
                        escrever({"tipo": "dados", "texto": saida})
            elif tipo == "result" and ev.get("is_error"):
                msg = ev.get("result") or "; ".join(ev.get("errors", [])) or "erro desconhecido"
                escrever({"tipo": "erro", "texto": str(msg)})
        proc.wait()
        if proc.returncode not in (0, None) and not resposta:
            erro = proc.stderr.read().decode("utf-8", errors="replace").strip()
            escrever({"tipo": "erro", "texto": erro or f"O Narrador saiu com código {proc.returncode}."})
    finally:
        processo_atual = None
        if resposta or ferramentas:
            salvar_chat("narrador", "".join(resposta).strip(), {"ferramentas": ferramentas})
        escrever({"tipo": "fim"})


# ---------------------------------------------------------------- servidor HTTP

class Manipulador(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def responder(self, codigo, corpo, tipo="application/json; charset=utf-8"):
        dados = corpo if isinstance(corpo, bytes) else json.dumps(corpo, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dados)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(dados)

    def do_GET(self):
        global pedido_inicial
        if self.path in ("/", "/index.html"):
            self.responder(200, PAGINA.read_bytes(), "text/html; charset=utf-8")
        elif self.path.startswith("/api/estado"):
            v = versao()
            m = re.search(r"v=(\d+)", self.path)
            if m and m.group(1) == v:
                self.responder(200, {"versao": v, "igual": True})
            else:
                self.responder(200, {"versao": v, "ficha": ler_ficha(), "cena": ler_cena()})
        elif self.path == "/api/historico":
            inicial, pedido_inicial = pedido_inicial, None
            self.responder(200, {"mensagens": ler_chat(), "ocupado": trava.locked(), "inicial": inicial})
        elif self.path == "/api/config":
            self.responder(200, config_publica())
        elif self.path == "/api/modelos":
            self.responder(200, modelos_status())
        else:
            self.responder(404, {"erro": "não encontrado"})

    def do_POST(self):
        tamanho = int(self.headers.get("Content-Length", 0))
        corpo = json.loads(self.rfile.read(tamanho) or b"{}")
        if self.path == "/api/parar":
            p = processo_atual
            if p:
                p.kill()
            self.responder(200, {"ok": True})
            return
        if self.path == "/api/modelos":
            self.responder(200, baixar_modelo(str(corpo.get("componente", ""))))
            return
        if self.path == "/api/config":
            trocou = salvar_config(corpo)
            self.responder(200, {"ok": True, "trocou_provedor": trocou, "config": config_publica()})
            return
        if self.path != "/api/enviar":
            self.responder(404, {"erro": "não encontrado"})
            return
        texto = (corpo.get("texto") or "").strip()
        if not texto:
            self.responder(400, {"erro": "mensagem vazia"})
            return
        if not trava.acquire(blocking=False):
            self.responder(409, {"erro": "O Narrador ainda está respondendo."})
            return
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

            def escrever(ev):
                try:
                    self.wfile.write((json.dumps(ev, ensure_ascii=False) + "\n").encode("utf-8"))
                    self.wfile.flush()
                except OSError:
                    pass  # página fechada: o Narrador termina e o histórico guarda a resposta

            try:
                conversar(texto, escrever, sessao_nova=bool(corpo.get("nova")))
            except Exception as e:
                escrever({"tipo": "erro", "texto": str(e)})
                escrever({"tipo": "fim"})
        finally:
            trava.release()
            self.close_connection = True


def abrir_janela(url):
    """Abre como janela de aplicativo (Edge/Chrome --app) se der; senão, no navegador padrão."""
    if os.name == "nt":
        candidatos = [
            pathlib.Path(os.environ.get("ProgramFiles(x86)", "")) / "Microsoft/Edge/Application/msedge.exe",
            pathlib.Path(os.environ.get("ProgramFiles", "")) / "Microsoft/Edge/Application/msedge.exe",
            pathlib.Path(os.environ.get("ProgramFiles", "")) / "Google/Chrome/Application/chrome.exe",
            pathlib.Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
        ]
        for c in candidatos:
            if c.exists():
                subprocess.Popen([str(c), f"--app={url}", "--window-size=1400,900"])
                return
    webbrowser.open(url)


def main():
    global pedido_inicial
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    if "--nova" in args:
        i = args.index("--nova")
        SESSAO.unlink(missing_ok=True)
        arquivar_chat()
        pedido_inicial = args[i + 1] if i + 1 < len(args) else "Vamos continuar a crônica."
    url = f"http://127.0.0.1:{PORTA}/"
    try:
        servidor = ThreadingHTTPServer(("127.0.0.1", PORTA), Manipulador)
    except OSError:
        print(f"A interface já está aberta em {url}")
        if "--sem-navegador" not in args:
            abrir_janela(url)
        return
    if "--nova" not in args and ler_config().get("nova_conversa_ao_iniciar"):
        # conversa nova: o histórico antigo é arquivado e o Narrador recomeça lendo os arquivos da campanha
        SESSAO.write_text(MARCA_NOVA, encoding="utf-8")
        arquivar_chat()
    print(f"Interface da mesa em {url}  (feche esta janela para encerrar)")
    try:   # abre o microfone (F9) se ainda não estiver aberto, como o Jogar.bat faz
        import mesa
        if mesa.tem_whisper() and not mesa.microfone_aberto():
            mesa.abrir_em_segundo_plano("microfone.py")
    except Exception:
        pass
    if "--sem-navegador" not in args:
        threading.Timer(0.8, abrir_janela, [url]).start()
    servidor.serve_forever()


if __name__ == "__main__":
    main()
