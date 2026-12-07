#!/usr/bin/env python3
"""
Interface gráfica da mesa: chat com o Narrador (Claude Code) e a ficha do personagem ao vivo, no navegador.

Uso:
  py -3.12 ferramentas/interface.py                 # retoma a conversa da interface (ou a última do terminal)
  py -3.12 ferramentas/interface.py --nova "texto"  # começa uma conversa nova e já envia "texto"
  py -3.12 ferramentas/interface.py --sem-navegador # só abre o servidor (http://127.0.0.1:8765)
  py -3.12 ferramentas/interface.py --grupo         # modo grupo: amigos jogam pela internet, por rodadas
        --rede      no modo grupo, aceita conexões da rede (LAN/Tailscale) além do túnel
        --sem-tunel no modo grupo, não abre o túnel do Cloudflare (cloudflared)

Como funciona: cada mensagem do jogador roda `claude -p` (modo sem terminal) retomando a mesma sessão,
e a resposta chega em fluxo na página. A ficha (personagens/*.md) e o estado da cena
(campanha/estado-atual.md) são lidos de novo sempre que os arquivos mudam.
A sessão em uso fica em campanha/.sessao-interface; o histórico do chat em campanha/chat.jsonl.
As configurações (engrenagem na página: provedor Claude/DeepSeek, modelo, esforço, conversa nova a cada
inicialização) ficam em ferramentas/config-interface.json (tem a chave da DeepSeek: não compartilhe).

Campanha e personagem pela página: botões "Campanha" (nova, guardar, carregar; mesmas funções do Jogar.bat)
e "Personagem" (assistente de criação, que envia a ficha direto para a mesa). "Jogar em grupo" passa a mesa
aberta para o modo grupo sem reiniciar. Voz do Narrador e microfone começam desligados (⚙ liga; preferencias.py).

Modo grupo: o anfitrião roda o servidor; os amigos entram pelo navegador com a senha da mesa
(o túnel do Cloudflare dá um link https público). Cada um declara a ação da rodada; quando todos
declaram (ou o anfitrião fecha a rodada) o Narrador recebe tudo junto. Respostas e rolagens privadas
vão só para quem deve vê-las. Conversa e sessão do grupo: campanha/chat-grupo.jsonl e campanha/.sessao-grupo.
"""
import atexit
import json
import os
import pathlib
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.parse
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
sys.path.insert(0, str(AQUI))
import mesa            # noqa: E402  guardar / carregar / zerar campanha (o mesmo do Jogar.bat)
import preferencias    # noqa: E402  voz do Narrador e microfone
MARCA_NOVA = "NOVA"        # conteúdo de SESSAO que pede uma conversa nova na próxima mensagem
DEEPSEEK_URL = "https://api.deepseek.com/anthropic"   # API da DeepSeek compatível com a da Anthropic

CONFIG_PADRAO = {
    "nova_conversa_ao_iniciar": False,
    "provedor": "claude",              # "claude" ou "deepseek"
    "modelo_claude": "sonnet",         # "" = o padrão do Claude Code
    "esforco": "medium",               # "" = padrão; low, medium, high, xhigh, max
    "modelo_deepseek": "deepseek-chat",
    "chave_deepseek": "",
    "senha_grupo": "",                 # modo grupo: senha que os amigos digitam para entrar
    "chave_anfitriao": "",             # modo grupo: chave secreta do link do anfitrião (gerada sozinha)
    "voz_narrador": False,             # voz do Narrador (TTS): começa desligada
    "microfone": False,                # microfone com Whisper (F9): começa desligado
}

trava = threading.Lock()
processo_atual = None
pedido_inicial = None      # texto a enviar sozinho ao abrir (modo --nova)
avisos_narrador = []       # recados da mesa para a próxima mensagem ao Narrador (ex.: voz ligada/desligada)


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
    cfg.pop("chave_anfitriao", None)
    cfg["tem_chave_deepseek"] = bool(chave)
    return cfg


def salvar_config(novo):
    """Grava as configurações. Devolve (trocou_provedor, aviso)."""
    cfg = ler_config()
    antes = cfg["provedor"]
    voz_antes, mic_antes = bool(cfg.get("voz_narrador")), bool(cfg.get("microfone"))
    for k in ("voz_narrador", "microfone"):
        if k in novo:
            cfg[k] = bool(novo[k])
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
    senha = str(novo.get("senha_grupo") or "").strip()
    if len(senha) >= 4:
        cfg["senha_grupo"] = senha[:60]
    CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    if cfg["provedor"] != antes:
        # a conversa de um provedor não pode ser retomada pelo outro: a próxima mensagem começa do zero
        SESSAO.write_text(MARCA_NOVA, encoding="utf-8")
    aviso = ""
    if cfg["voz_narrador"] != voz_antes:
        preferencias.ligar_voz(cfg["voz_narrador"])
        avisos_narrador.append(
            "a voz do Narrador foi LIGADA nas configurações: siga a seção \"Voz\" do CLAUDE.md a cada resposta."
            if cfg["voz_narrador"] else
            "a voz do Narrador foi DESLIGADA nas configurações: não escreva fala.txt nem rode falar.py.")
    if cfg["microfone"] != mic_antes:
        aviso = preferencias.ligar_microfone(cfg["microfone"])
    return cfg["provedor"] != antes, aviso


def arquivar_chat():
    if CHAT.exists():
        CHAT.rename(CHAT.with_name(f"{CHAT.stem}-{time.strftime('%Y%m%d-%H%M%S')}.jsonl"))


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


def ler_ficha(arq=None):
    arq = arq or ficha_atual()
    if not arq or not arq.exists():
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
        m = re.search(rf"^- {re.escape(chave)}:[ \t]*(.*)$", est, re.M)   # campo vazio não pega a linha seguinte
        if m:
            cena[chave] = m.group(1).strip()
    return cena


def versao(ficha=None):
    arqs = [ficha or ficha_atual(), CAMPANHA / "estado-atual.md"]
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


def para_da_rolagem(cmd):
    m = re.search(r'--para[\s=]+"([^"]*)"', cmd) or re.search(r"--para[\s=]+'([^']*)'", cmd) \
        or re.search(r"--para[\s=]+(\S+)", cmd)
    return m.group(1).strip() if m else ""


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


def conversar(texto, escrever, sessao_nova=False, salvar=True):
    """Envia `texto` ao Narrador e chama escrever(dict) para cada evento.
    salvar=False: quem chama guarda o histórico (modo grupo)."""
    global processo_atual
    if salvar:
        salvar_chat("jogador", texto)
    args, env = comando_claude(sessao_nova)
    flags = 0x08000000 if os.name == "nt" else 0   # CREATE_NO_WINDOW
    proc = subprocess.Popen(args, cwd=str(RAIZ), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, creationflags=flags, env=env)
    processo_atual = proc
    recados = "".join(f"[Aviso da mesa: {a}]\n" for a in avisos_narrador)
    avisos_narrador.clear()
    proc.stdin.write((recados + texto).encode("utf-8"))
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
                            dados_pendentes[bloco.get("id")] = para_da_rolagem(bloco.get("input", {}).get("command", ""))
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
                        para = dados_pendentes.pop(bloco["tool_use_id"])
                        ev_dado = {"cat": "dados", "texto": saida}
                        if para:
                            ev_dado["para"] = para
                        ferramentas.append(ev_dado)
                        escrever(dict(ev_dado, tipo="dados"))
            elif tipo == "result" and ev.get("is_error"):
                msg = ev.get("result") or "; ".join(ev.get("errors", [])) or "erro desconhecido"
                escrever({"tipo": "erro", "texto": str(msg)})
        proc.wait()
        if proc.returncode not in (0, None) and not resposta:
            erro = proc.stderr.read().decode("utf-8", errors="replace").strip()
            escrever({"tipo": "erro", "texto": erro or f"O Narrador saiu com código {proc.returncode}."})
    finally:
        processo_atual = None
        if salvar and (resposta or ferramentas):
            salvar_chat("narrador", "".join(resposta).strip(), {"ferramentas": ferramentas})
        escrever({"tipo": "fim"})


# ---------------------------------------------------------------- modo grupo (multiplayer por rodadas)

MODO_GRUPO = False
ONLINE_SEG = 45            # sem notícias do navegador há mais que isso = fora da mesa
MAX_TEXTO = 2000
cond = threading.Condition()   # protege o estado do grupo e acorda quem espera eventos
eventos = []               # [(id, evento)]: o que os navegadores ainda não viram
ultimo_id = 0
jogadores = {}             # nome -> {"token", "ficha", "personagem", "anfitriao", "visto"}
tokens = {}                # token -> nome
rodada = {"numero": 1, "acoes": {}, "narrando": False}
narracao_atual = None      # FiltroPrivado da narração em andamento
falhas_login = []
tunel = {"url": "", "proc": None}
timer_fechar = None


def publicar(ev):
    global ultimo_id
    with cond:
        ultimo_id += 1
        eventos.append((ultimo_id, ev))
        del eventos[:-3000]
        cond.notify_all()


def normalizar(s):
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).strip().lower()


def nomes_do_jogador(nome):
    j = jogadores.get(nome, {})
    cands = {normalizar(nome)}
    p = j.get("personagem", "")
    if p:
        cands |= {normalizar(p), normalizar(p.split()[0])}
    return cands


def pode_ver(nome, para):
    """Uma parte privada é vista pelo jogador citado (nome ou personagem). Se ninguém casar, o anfitrião vê."""
    if not para:
        return True
    alvo = normalizar(para)
    if alvo in nomes_do_jogador(nome):
        return True
    return bool(jogadores.get(nome, {}).get("anfitriao")) and not any(alvo in nomes_do_jogador(n) for n in jogadores)


def online(j):
    return time.time() - j.get("visto", 0) < ONLINE_SEG


class FiltroPrivado:
    """Separa a narração em trechos públicos e [privado: Nome] ... [/privado], mesmo chegando em pedaços."""
    TAG = re.compile(r"\[privado:\s*([^\]\n]{1,40})\]\n?|\[/privado\]\n?", re.I)

    def __init__(self, saida):
        self.saida, self.buf, self.para = saida, "", None
        self.segmentos, self.ferramentas = [], []

    def __call__(self, ev):
        if ev.get("tipo") != "texto":
            if ev.get("tipo") in ("ferramenta", "dados"):
                self.ferramentas.append({k: v for k, v in ev.items() if k != "tipo"} | {"cat": ev.get("cat", "dados")})
            self.saida(ev)
            return
        self.buf += ev["texto"]
        self._processar(final=False)

    def _emitir(self, t):
        if not t:
            return
        if self.segmentos and self.segmentos[-1]["para"] == self.para:
            self.segmentos[-1]["texto"] += t
        else:
            self.segmentos.append({"texto": t, "para": self.para})
        self.saida({"tipo": "texto", "texto": t, "para": self.para})

    def _processar(self, final):
        while True:
            m = self.TAG.search(self.buf)
            if m:
                self._emitir(self.buf[:m.start()])
                self.para = m.group(1).strip() if m.group(1) else None
                self.buf = self.buf[m.end():]
                continue
            i = self.buf.rfind("[")
            if not final and i >= 0 and len(self.buf) - i < 60:
                self._emitir(self.buf[:i])          # segura o que pode ser o começo de uma marca
                self.buf = self.buf[i:]
            else:
                self._emitir(self.buf)
                self.buf = ""
            return

    def fim(self):
        self._processar(final=True)


def filtrar_msg(m, nome):
    """O registro do chat como `nome` pode vê-lo."""
    quem = m.get("quem")
    if quem == "rodada":
        acoes = []
        for a in m.get("acoes", []):
            if a.get("privado") and not pode_ver(nome, a.get("para")):
                a = {"nome": a["nome"], "personagem": a.get("personagem", ""), "privado": True, "oculta": True}
            acoes.append(a)
        return dict(m, acoes=acoes)
    if quem == "narrador" and "segmentos" in m:
        segs = [s for s in m["segmentos"] if pode_ver(nome, s.get("para"))]
        ferr = [f for f in m.get("ferramentas", []) if pode_ver(nome, f.get("para"))]
        if not segs and not ferr:
            return None
        return dict(m, segmentos=segs, ferramentas=ferr)
    return m


def todos_declararam():
    on = [n for n, j in jogadores.items() if online(j)]
    return bool(rodada["acoes"]) and all(n in rodada["acoes"] for n in on)


def estado_rodada(nome):
    with cond:
        lista = []
        for n, j in sorted(jogadores.items(), key=lambda x: x[0].lower()):
            if not online(j) and n not in rodada["acoes"]:
                continue
            lista.append({"nome": n, "personagem": j.get("personagem", ""), "online": online(j),
                          "declarou": n in rodada["acoes"], "anfitriao": bool(j.get("anfitriao"))})
        acoes = []
        for n, a in rodada["acoes"].items():
            ver = not a["privado"] or n == nome
            acoes.append({"nome": n, "personagem": a["personagem"], "privado": a["privado"],
                          "texto": a["texto"] if ver else ""})
        return {"numero": rodada["numero"], "narrando": rodada["narrando"], "jogadores": lista,
                "acoes": acoes, "auto": bool(timer_fechar)}


def declarar(nome, texto, privado):
    texto = texto.strip()[:MAX_TEXTO]
    with cond:
        if texto:
            j = jogadores[nome]
            rodada["acoes"][nome] = {"texto": texto, "privado": bool(privado), "personagem": j.get("personagem", ""),
                                     "ficha": j.get("ficha", "")}
        else:
            rodada["acoes"].pop(nome, None)
        publicar({"tipo": "rodada"})
    verificar_fechamento()


def verificar_fechamento():
    """Todos os que estão na mesa declararam: fecha a rodada em 3 segundos (dá tempo de corrigir)."""
    global timer_fechar
    with cond:
        if rodada["narrando"] or timer_fechar or not todos_declararam():
            return
        timer_fechar = threading.Timer(3, _fechar_automatico)
        timer_fechar.daemon = True
        timer_fechar.start()
        publicar({"tipo": "rodada"})


def _fechar_automatico():
    global timer_fechar
    with cond:
        timer_fechar = None
        pronto = todos_declararam() and not rodada["narrando"]
    if pronto:
        fechar_rodada()
    else:
        publicar({"tipo": "rodada"})


def montar_pedido(num, acoes):
    mesa = []
    for n, j in sorted(jogadores.items(), key=lambda x: x[0].lower()):
        if online(j) or n in acoes:
            mesa.append(f"{n} joga com {j['personagem']} (personagens/{j['ficha']})" if j.get("ficha")
                        else f"{n} (ainda sem ficha)")
    linhas = [f"[MODO GRUPO · Rodada {num}]", "Na mesa: " + "; ".join(mesa) + ".", "", "Ações declaradas:"]
    for n, a in acoes.items():
        quem = f"{n} ({a['personagem']})" if a["personagem"] else n
        priv = " [PRIVADA: só o Narrador e este jogador sabem]" if a["privado"] else ""
        linhas.append(f"- {quem}{priv}: {a['texto']}")
    faltou = [n for n, j in jogadores.items() if online(j) and n not in acoes]
    if faltou:
        linhas.append("Não declararam nada nesta rodada: " + ", ".join(faltou) + ".")
    linhas += ["", "(Siga a seção \"Modo grupo\" do CLAUDE.md: o que for só de um jogador vai em "
                   "[privado: Nome] ... [/privado]; rolagem privada com --para \"Nome\".)"]
    return "\n".join(linhas)


def fechar_rodada():
    global timer_fechar
    with cond:
        if rodada["narrando"]:
            return "O Narrador já está narrando."
        if not rodada["acoes"]:
            return "Ninguém declarou ação nesta rodada."
        if timer_fechar:
            timer_fechar.cancel()
            timer_fechar = None
        num, acoes = rodada["numero"], dict(rodada["acoes"])
        pedido = montar_pedido(num, acoes)
        reg = {"quem": "rodada", "numero": num, "hora": time.strftime("%Y-%m-%d %H:%M"),
               "acoes": [{"nome": n, "personagem": a["personagem"], "texto": a["texto"], "privado": a["privado"],
                          **({"para": n} if a["privado"] else {})} for n, a in acoes.items()]}
        salvar_chat("rodada", "", {k: v for k, v in reg.items() if k not in ("quem", "hora")})
        rodada["acoes"] = {}
        rodada["narrando"] = True
        publicar({"tipo": "chat", "msg": reg})
        publicar({"tipo": "rodada"})
    threading.Thread(target=narrar, args=(pedido,), daemon=True).start()
    return ""


def narrar(pedido):
    global narracao_atual
    with trava:
        filtro = FiltroPrivado(publicar)
        narracao_atual = filtro
        publicar({"tipo": "narr_inicio"})

        def saida(ev):
            if ev.get("tipo") != "fim":     # o "fim" sai depois de esvaziar o filtro
                filtro(ev)
        try:
            conversar(pedido, saida, salvar=False)
        except Exception as e:
            filtro({"tipo": "erro", "texto": str(e)})
        filtro.fim()
        if filtro.segmentos or filtro.ferramentas:
            publico = "".join(s["texto"] for s in filtro.segmentos if not s["para"]).strip()
            salvar_chat("narrador", publico, {"segmentos": filtro.segmentos, "ferramentas": filtro.ferramentas})
        narracao_atual = None
    with cond:
        rodada["narrando"] = False
        rodada["numero"] += 1
        publicar({"tipo": "fim"})
        publicar({"tipo": "rodada"})
    verificar_fechamento()   # quem declarou durante a narração já conta para a próxima rodada


def falar_mesa(nome, texto):
    reg = {"quem": "mesa", "nome": nome, "personagem": jogadores[nome].get("personagem", ""),
           "texto": texto.strip()[:MAX_TEXTO], "hora": time.strftime("%Y-%m-%d %H:%M")}
    salvar_chat("mesa", reg["texto"], {"nome": nome, "personagem": reg["personagem"]})
    publicar({"tipo": "chat", "msg": reg})


def esperar_eventos(nome, desde):
    limite = time.time() + 25
    with cond:
        while True:
            if eventos and desde < eventos[0][0] - 1:
                return {"recarregar": True, "ultimo": ultimo_id}
            novos = [(i, e) for i, e in eventos if i > desde]
            resta = limite - time.time()
            if novos or resta <= 0:
                break
            cond.wait(resta)
        saida = []
        for _, e in novos:
            if e.get("tipo") == "chat":
                m = filtrar_msg(e["msg"], nome)
                if m:
                    saida.append({"tipo": "chat", "msg": m})
            elif pode_ver(nome, e.get("para")):
                saida.append(e)
        return {"eventos": saida, "ultimo": ultimo_id}


def historico_grupo(nome):
    msgs = [m for m in (filtrar_msg(m, nome) for m in ler_chat()) if m]
    with cond:
        ult = ultimo_id
    andamento = None
    f = narracao_atual
    if f:
        andamento = {"segmentos": [s for s in list(f.segmentos) if pode_ver(nome, s["para"])],
                     "ferramentas": [x for x in list(f.ferramentas) if pode_ver(nome, x.get("para"))]}
    return {"mensagens": msgs, "ultimo": ult, "andamento": andamento, "rodada": estado_rodada(nome),
            "eu": dados_jogador(nome), "campanha_vazia": mesa.campanha_vazia()}


def dados_jogador(nome):
    j = jogadores[nome]
    return {"nome": nome, "ficha": j.get("ficha", ""), "personagem": j.get("personagem", ""),
            "anfitriao": bool(j.get("anfitriao"))}


def listar_fichas(nome):
    donos = {j["ficha"]: n for n, j in jogadores.items() if j.get("ficha") and online(j)}
    saida = []
    for f in sorted(PERSONAGENS.glob("*.md")):
        if f.name == "ficha-modelo.md":
            continue
        dados = ler_ficha(f) or {}
        cab = dict(dados.get("cabecalho", []))
        saida.append({"arquivo": f.name, "nome": dados.get("nome", f.stem), "cla": cab.get("Clã", ""),
                      "jogador": cab.get("Jogador", ""), "dono": donos.get(f.name, "")})
    return saida


def escolher_ficha(nome, arquivo):
    if not arquivo:
        jogadores[nome].update(ficha="", personagem="")
        return ""
    arq = PERSONAGENS / pathlib.Path(arquivo).name
    if arq.name == "ficha-modelo.md" or arq.suffix != ".md" or not arq.exists():
        return "Ficha não encontrada."
    with cond:
        for n, j in jogadores.items():
            if n != nome and j.get("ficha") == arq.name and online(j):
                return f"Essa ficha já está com {n}."
        dados = ler_ficha(arq) or {}
        jogadores[nome].update(ficha=arq.name, personagem=dados.get("nome", arq.stem))
        publicar({"tipo": "rodada"})
    return ""


def receber_ficha(md, pode_substituir=""):
    """Salva uma ficha colada/enviada pelo assistente. pode_substituir: arquivo que o jogador já usa
    (reenviar a própria ficha corrigida a substitui)."""
    md = (md or "").replace("\r\n", "\n").strip()
    if len(md) > 60000:
        return "", "Ficha grande demais."
    m = re.search(r"^#\s*(?:Ficha\s*[—-]\s*)?(.+)$", md, re.M)
    if not md.startswith("#") or not m or "## " not in md:
        return "", "Isso não parece uma ficha: cole o texto inteiro gerado pelo assistente de criação (começa com \"# Ficha —\")."
    base = normalizar(m.group(1))
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")[:40] or "personagem"
    arq = PERSONAGENS / f"{base}.md"
    if base == "ficha-modelo" or (arq.exists() and arq.name != pode_substituir):
        return "", "Já existe uma ficha com esse nome. Escolha-a na lista ou mude o nome do personagem."
    arq.write_text(md + "\n", encoding="utf-8")
    return arq.name, ""


def entrar(corpo):
    """Login: nome + senha da mesa (ou a chave do anfitrião). Devolve (token, erro)."""
    cfg = ler_config()
    agora = time.time()
    falhas_login[:] = [t for t in falhas_login if agora - t < 60]
    if len(falhas_login) >= 10:
        return "", "Muitas tentativas erradas. Espere um minuto."
    chave = str(corpo.get("chave") or "")
    anfitriao = bool(chave) and secrets.compare_digest(chave, cfg.get("chave_anfitriao") or "\0")
    if not anfitriao and not secrets.compare_digest(str(corpo.get("senha") or ""), cfg.get("senha_grupo") or "\0"):
        falhas_login.append(agora)
        return "", "Senha errada."
    nome = re.sub(r"[\[\]\n\r:|<>]", "", str(corpo.get("nome") or "")).strip()[:30]
    if len(nome) < 2:
        return "", "Escreva o seu nome (pelo menos 2 letras)."
    with cond:
        j = jogadores.get(nome)
        if j and j.get("anfitriao") and not anfitriao:
            return "", "Esse nome é do anfitrião. Use outro."
        if j:
            tokens.pop(j["token"], None)
        token = secrets.token_urlsafe(24)
        j = j or {"ficha": "", "personagem": ""}
        j.update(token=token, anfitriao=anfitriao or bool(j.get("anfitriao")), visto=agora)
        jogadores[nome] = j
        tokens[token] = nome
        publicar({"tipo": "rodada"})
    return token, ""


# ---------------------------------------------------------------- campanhas (botão "Campanha")

def info_campanhas():
    vazia = mesa.campanha_vazia()
    atual = None if vazia else mesa.id_atual()
    salvas = sorted([p for p in mesa.SALVAS.glob("*") if p.is_dir()]) if mesa.SALVAS.exists() else []
    return {"vazia": vazia, "atual": None if vazia else mesa.resumo(CAMPANHA),
            "salvas": [{"id": p.name, "resumo": mesa.resumo(p / "campanha")} for p in salvas if p.name != atual],
            "fichas": [f.name for f in mesa.fichas()]}


def proxima_rodada():
    nums = [m.get("numero", 0) for m in ler_chat(5000) if m.get("quem") == "rodada"]
    return (max(nums) if nums else 0) + 1


def trocar_campanha(acao, ident=""):
    """acao "nova": guarda a atual e começa do zero; "carregar": guarda a atual e abre a guardada `ident`.
    Devolve (pedido para o Narrador, erro)."""
    global timer_fechar
    if not trava.acquire(blocking=False):
        return "", "Espere o Narrador terminar de responder."
    try:
        pasta = None
        if acao == "carregar":
            pasta = mesa.SALVAS / pathlib.Path(str(ident)).name
            if not ident or not (pasta / "campanha").is_dir():
                return "", "Campanha guardada não encontrada."
        elif acao != "nova":
            return "", "Ação desconhecida."
        # campanha em branco não é guardada: as fichas já feitas para ela seguem para a próxima
        soltas = {f.name: f.read_bytes() for f in mesa.fichas()} if mesa.campanha_vazia() else {}
        mesa.guardar_atual()
        if pasta:
            mesa.carregar(pasta)
        else:
            mesa.zerar()
            SESSAO.write_text(MARCA_NOVA, encoding="utf-8")
        for nome_arq, dados in soltas.items():
            if not (PERSONAGENS / nome_arq).exists():
                (PERSONAGENS / nome_arq).write_bytes(dados)
        preferencias.anotar_voz_no_estado(preferencias.voz_ligada())
        avisos_narrador.clear()
        if MODO_GRUPO:
            with cond:
                if timer_fechar:
                    timer_fechar.cancel()
                    timer_fechar = None
                for j in jogadores.values():
                    j.update(ficha="", personagem="")
                rodada.update(numero=proxima_rodada(), acoes={}, narrando=False)
                publicar({"tipo": "recarregar"})
        return (mesa.PEDIDO_NOVA if acao == "nova" else mesa.PEDIDO_CONTINUAR), ""
    finally:
        trava.release()


def abrir_sessao(nome):
    """Botão do anfitrião quando o chat do grupo está vazio: começa a Sessão Zero ou retoma a crônica."""
    texto = mesa.PEDIDO_NOVA if mesa.campanha_vazia() else mesa.PEDIDO_CONTINUAR
    if mesa.campanha_vazia():
        texto += " (Campanha nova em grupo: siga a Sessão Zero e o \"Modo grupo\" do CLAUDE.md.)"
    with cond:
        if rodada["narrando"]:
            return "O Narrador já está narrando."
        rodada["acoes"] = {}
    declarar(nome, texto, False)
    return fechar_rodada()


# ---------------------------------------------------------------- ligar o modo grupo com a mesa aberta

def ativar_grupo():
    """Passa a mesa solo para o modo grupo sem reiniciar. Devolve (chave do anfitrião, erro)."""
    if MODO_GRUPO:
        return ler_config()["chave_anfitriao"], ""
    if not trava.acquire(blocking=False):
        return "", "Espere o Narrador terminar de responder."
    try:
        cfg = preparar_grupo([])
        rodada["numero"] = proxima_rodada()
    finally:
        trava.release()
    if achar_cloudflared():
        abrir_tunel()
    else:
        tunel["erro"] = "falta instalar o programa do link (cloudflared)"
    print("Mesa passou para o modo GRUPO. Senha da mesa: " + cfg["senha_grupo"])
    return cfg["chave_anfitriao"], ""


def desativar_grupo():
    """Volta ao modo solo: fecha o link público e tira todo mundo da mesa."""
    global MODO_GRUPO, SESSAO, CHAT
    if not trava.acquire(blocking=False):
        return "Espere o Narrador terminar de responder."
    try:
        p = tunel.get("proc")
        if p and p.poll() is None:
            p.kill()
        tunel.update(url="", proc=None, erro="")
        with cond:
            publicar({"tipo": "encerrado"})
            MODO_GRUPO = False
            SESSAO = CAMPANHA / ".sessao-interface"
            CHAT = CAMPANHA / "chat.jsonl"
            tokens.clear()
            jogadores.clear()
            rodada.update(acoes={}, narrando=False)
    finally:
        trava.release()
    print("Mesa voltou para o modo solo.")
    return ""


instalacao_tunel = {"rodando": False}


def instalar_tunel():
    """Instala o cloudflared pelo winget (pode pedir permissão do Windows) e abre o link ao terminar."""
    if instalacao_tunel["rodando"]:
        return
    if achar_cloudflared():
        if not tunel.get("proc") or tunel["proc"].poll() is not None:
            abrir_tunel()
        return
    instalacao_tunel["rodando"] = True
    tunel["erro"] = "instalando o cloudflared… (se o Windows pedir permissão, clique em Sim)"
    publicar({"tipo": "convite"})

    def rodar():
        try:
            flags = 0x08000000 if os.name == "nt" else 0
            subprocess.run(["winget", "install", "--id", "Cloudflare.cloudflared", "-e", "--silent",
                            "--accept-source-agreements", "--accept-package-agreements"],
                           capture_output=True, creationflags=flags, timeout=600)
        except (OSError, subprocess.SubprocessError):
            pass
        instalacao_tunel["rodando"] = False
        if achar_cloudflared():
            tunel["erro"] = ""
            abrir_tunel()
        else:
            tunel["erro"] = ("não consegui instalar sozinho. No PowerShell: winget install Cloudflare.cloudflared "
                             "e clique em Convidar de novo")
        publicar({"tipo": "convite"})
    threading.Thread(target=rodar, daemon=True).start()


def enderecos_rede():
    ips = set()
    try:
        ips |= {i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith("127."))


def convite(rede):
    cfg = ler_config()
    links = [tunel["url"]] if tunel["url"] else []
    if rede:
        links += [f"http://{ip}:{PORTA}/" for ip in enderecos_rede()]
    return {"links": links, "senha": cfg.get("senha_grupo", ""), "tunel": bool(tunel["proc"]) and not tunel.get("erro"),
            "tunel_erro": tunel.get("erro", ""), "instalando": instalacao_tunel["rodando"],
            "tem_cloudflared": bool(achar_cloudflared())}


def achar_cloudflared():
    exe = shutil.which("cloudflared")
    if exe:
        return exe
    for base in (os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", "")):
        c = pathlib.Path(base) / "cloudflared" / "cloudflared.exe"
        if base and c.exists():
            return str(c)
    pacotes = pathlib.Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
    if os.environ.get("LOCALAPPDATA") and pacotes.exists():
        for c in pacotes.glob("Cloudflare.cloudflared*/cloudflared*.exe"):
            return str(c)
    return ""


def abrir_tunel():
    """Túnel rápido do Cloudflare: um link https público, sem conta e sem abrir portas no roteador."""
    exe = achar_cloudflared()
    if not exe:
        tunel["erro"] = "cloudflared não instalado (no PowerShell: winget install Cloudflare.cloudflared)"
        print("  Túnel: " + tunel["erro"])
        return
    flags = 0x08000000 if os.name == "nt" else 0
    proc = subprocess.Popen([exe, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{PORTA}"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                            creationflags=flags)
    tunel["proc"] = proc
    tunel["erro"] = ""
    atexit.register(lambda: proc.poll() is None and proc.kill())

    def ler():
        for linha in proc.stderr:
            m = re.search(rb"https://[-a-z0-9]+\.trycloudflare\.com", linha)
            if m and not tunel["url"]:
                tunel["url"] = m.group(0).decode()
                print(f"  Link para os amigos: {tunel['url']}")
                publicar({"tipo": "convite"})
        if tunel.get("proc") is proc:       # um túnel fechado de propósito não apaga o próximo
            tunel["url"] = ""
            tunel["erro"] = "o túnel fechou"
    threading.Thread(target=ler, daemon=True).start()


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
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")   # o link do anfitrião tem a chave na URL
        self.end_headers()
        self.wfile.write(dados)

    # ------------------------------------------------ quem está pedindo (modo grupo)
    def jogador(self):
        """Nome do jogador do token, ou None. Marca presença."""
        nome = tokens.get(self.headers.get("X-Token", ""))
        if nome and nome in jogadores:
            jogadores[nome]["visto"] = time.time()
        return nome

    def rota(self):
        u = urllib.parse.urlsplit(self.path)
        return u.path, dict(urllib.parse.parse_qsl(u.query))

    def ler_corpo(self):
        tamanho = min(int(self.headers.get("Content-Length", 0) or 0), 200_000)
        try:
            corpo = json.loads(self.rfile.read(tamanho) or b"{}")
        except ValueError:
            corpo = {}
        return corpo if isinstance(corpo, dict) else {}

    def do_GET(self):
        global pedido_inicial
        caminho, q = self.rota()
        if caminho in ("/", "/index.html"):
            self.responder(200, PAGINA.read_bytes(), "text/html; charset=utf-8")
            return
        if caminho == "/criar-ficha.html":
            self.responder(200, (AQUI / "criar-ficha.html").read_bytes(), "text/html; charset=utf-8")
            return
        if caminho == "/api/modo":
            self.responder(200, {"grupo": MODO_GRUPO})
            return
        if MODO_GRUPO:
            self.get_grupo(caminho, q)
            return
        if caminho == "/api/estado":
            v = versao()
            if q.get("v") == v:
                self.responder(200, {"versao": v, "igual": True})
            else:
                self.responder(200, {"versao": v, "ficha": ler_ficha(), "cena": ler_cena()})
        elif caminho == "/api/fichas":
            atual = ficha_atual()
            self.responder(200, {"fichas": [dict(f, dono="") for f in listar_fichas("")],
                                 "atual": atual.name if atual else ""})
        elif caminho == "/api/campanhas":
            self.responder(200, info_campanhas())
        elif caminho == "/api/historico":
            inicial, pedido_inicial = pedido_inicial, None
            self.responder(200, {"mensagens": ler_chat(), "ocupado": trava.locked(), "inicial": inicial})
        elif caminho == "/api/config":
            self.responder(200, config_publica())
        elif caminho == "/api/modelos":
            self.responder(200, modelos_status())
        else:
            self.responder(404, {"erro": "não encontrado"})

    def get_grupo(self, caminho, q):
        nome = self.jogador()
        if not nome:
            self.responder(401, {"erro": "Entre na mesa de novo."})
            return
        anfitriao = jogadores[nome].get("anfitriao")
        if caminho == "/api/estado":
            arq = PERSONAGENS / pathlib.Path(q.get("ficha") or jogadores[nome].get("ficha") or "nada").name
            arq = arq if arq.suffix == ".md" and arq.name != "ficha-modelo.md" and arq.exists() else None
            v = versao(arq) if arq else versao(CAMPANHA / "estado-atual.md")
            if q.get("v") == v:
                self.responder(200, {"versao": v, "igual": True})
            else:
                self.responder(200, {"versao": v, "ficha": ler_ficha(arq) if arq else None, "cena": ler_cena()})
        elif caminho == "/api/historico":
            self.responder(200, historico_grupo(nome))
        elif caminho == "/api/eventos":
            try:
                desde = int(q.get("desde", 0))
            except ValueError:
                desde = 0
            r = esperar_eventos(nome, desde)
            verificar_fechamento()
            r["rodada"] = estado_rodada(nome)
            self.responder(200, r)
        elif caminho == "/api/fichas":
            self.responder(200, {"fichas": listar_fichas(nome)})
        elif caminho == "/api/config":
            cfg = config_publica()
            if not anfitriao:
                cfg = {k: cfg.get(k) for k in ("provedor", "modelo_claude", "esforco", "modelo_deepseek")}
            self.responder(200, cfg)
        elif caminho == "/api/convite" and anfitriao:
            self.responder(200, convite(REDE))
        elif caminho == "/api/campanhas" and anfitriao:
            self.responder(200, info_campanhas())
        elif caminho == "/api/modelos" and anfitriao:
            self.responder(200, modelos_status())
        else:
            self.responder(404 if anfitriao else 403, {"erro": "não encontrado ou só para o anfitrião"})

    def do_POST(self):
        caminho, _ = self.rota()
        corpo = self.ler_corpo()
        if MODO_GRUPO:
            self.post_grupo(caminho, corpo)
            return
        if self.headers.get("X-Mesa") != "1":
            # só a página da mesa manda este cabeçalho: outro site aberto no navegador não consegue mandar ordens
            self.responder(403, {"erro": "pedido recusado"})
            return
        if caminho == "/api/parar":
            p = processo_atual
            if p:
                p.kill()
            self.responder(200, {"ok": True})
            return
        if caminho == "/api/modelos":
            self.responder(200, baixar_modelo(str(corpo.get("componente", ""))))
            return
        if caminho == "/api/config":
            trocou, aviso = salvar_config(corpo)
            self.responder(200, {"ok": True, "trocou_provedor": trocou, "aviso": aviso, "config": config_publica()})
            return
        if caminho == "/api/enviar-ficha":
            arquivo, erro = receber_ficha(str(corpo.get("markdown") or ""))
            self.responder(400 if erro else 200, {"erro": erro} if erro else {"ok": True, "arquivo": arquivo})
            return
        if caminho == "/api/escolher-ficha":
            arq = PERSONAGENS / pathlib.Path(str(corpo.get("arquivo") or "nada")).name
            if arq.suffix != ".md" or arq.name == "ficha-modelo.md" or not arq.exists():
                self.responder(400, {"erro": "Ficha não encontrada."})
            else:
                os.utime(arq)        # a ficha mostrada no modo solo é a mexida por último
                self.responder(200, {"ok": True})
            return
        if caminho == "/api/campanha":
            pedido, erro = trocar_campanha(str(corpo.get("acao") or ""), str(corpo.get("id") or ""))
            self.responder(400 if erro else 200, {"erro": erro} if erro else {"ok": True, "pedido": pedido})
            return
        if caminho == "/api/ativar-grupo":
            chave, erro = ativar_grupo()
            self.responder(400 if erro else 200, {"erro": erro} if erro else {"ok": True, "chave": chave})
            return
        if caminho != "/api/enviar":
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

    def post_grupo(self, caminho, corpo):
        if caminho == "/api/entrar":
            token, erro = entrar(corpo)
            if erro:
                self.responder(403, {"erro": erro})
            else:
                self.responder(200, {"token": token, "eu": dados_jogador(tokens[token])})
            return
        nome = self.jogador()
        if not nome:
            self.responder(401, {"erro": "Entre na mesa de novo."})
            return
        anfitriao = jogadores[nome].get("anfitriao")
        if caminho == "/api/declarar":
            declarar(nome, str(corpo.get("texto") or ""), bool(corpo.get("privado")))
            self.responder(200, {"ok": True})
        elif caminho == "/api/mesa":
            texto = str(corpo.get("texto") or "").strip()
            if texto:
                falar_mesa(nome, texto)
            self.responder(200, {"ok": True})
        elif caminho == "/api/escolher-ficha":
            erro = escolher_ficha(nome, str(corpo.get("arquivo") or ""))
            self.responder(400 if erro else 200, {"erro": erro} if erro else {"ok": True, "eu": dados_jogador(nome)})
        elif caminho == "/api/enviar-ficha":
            arquivo, erro = receber_ficha(str(corpo.get("markdown") or ""), jogadores[nome].get("ficha", ""))
            if not erro:
                erro = escolher_ficha(nome, arquivo)
            self.responder(400 if erro else 200, {"erro": erro} if erro else {"ok": True, "eu": dados_jogador(nome)})
        elif caminho == "/api/sair":
            with cond:
                tokens.pop(jogadores[nome]["token"], None)
                if nome not in rodada["acoes"]:
                    jogadores.pop(nome, None)
                else:
                    jogadores[nome]["visto"] = 0
                publicar({"tipo": "rodada"})
            self.responder(200, {"ok": True})
        elif not anfitriao:
            self.responder(403, {"erro": "Só o anfitrião pode fazer isso."})
        elif caminho == "/api/fechar-rodada":
            erro = fechar_rodada()
            self.responder(400 if erro else 200, {"erro": erro} if erro else {"ok": True})
        elif caminho == "/api/parar":
            p = processo_atual
            if p:
                p.kill()
            self.responder(200, {"ok": True})
        elif caminho == "/api/modelos":
            self.responder(200, baixar_modelo(str(corpo.get("componente", ""))))
        elif caminho == "/api/config":
            trocou, aviso = salvar_config(corpo)
            self.responder(200, {"ok": True, "trocou_provedor": trocou, "aviso": aviso, "config": config_publica()})
        elif caminho == "/api/campanha":
            _, erro = trocar_campanha(str(corpo.get("acao") or ""), str(corpo.get("id") or ""))
            self.responder(400 if erro else 200, {"erro": erro} if erro else {"ok": True})
        elif caminho == "/api/abrir-sessao":
            erro = abrir_sessao(nome)
            self.responder(400 if erro else 200, {"erro": erro} if erro else {"ok": True})
        elif caminho == "/api/instalar-tunel":
            instalar_tunel()
            self.responder(200, {"ok": True})
        elif caminho == "/api/desativar-grupo":
            erro = desativar_grupo()
            self.responder(400 if erro else 200, {"erro": erro} if erro else {"ok": True})
        else:
            self.responder(404, {"erro": "não encontrado"})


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


REDE = False


def preparar_grupo(args):
    """Liga o modo grupo: conversa e sessão próprias, senha da mesa e chave do anfitrião."""
    global MODO_GRUPO, REDE, SESSAO, CHAT
    MODO_GRUPO, REDE = True, "--rede" in args
    SESSAO = CAMPANHA / ".sessao-grupo"
    CHAT = CAMPANHA / "chat-grupo.jsonl"
    cfg = ler_config()
    mudou = False
    if not cfg.get("senha_grupo"):
        cfg["senha_grupo"] = "-".join(secrets.choice(["noite", "sangue", "presa", "lua", "cripta", "corvo", "rosa",
                                                      "vela", "sombra", "elisio", "ponte", "neblina"])
                                      for _ in range(2)) + str(secrets.randbelow(90) + 10)
        mudou = True
    if not cfg.get("chave_anfitriao"):
        cfg["chave_anfitriao"] = secrets.token_urlsafe(18)
        mudou = True
    if mudou:
        CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    if not SESSAO.exists() and not CHAT.exists():
        SESSAO.write_text(MARCA_NOVA, encoding="utf-8")   # o grupo não herda a conversa do modo solo
    return cfg


def main():
    global pedido_inicial
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    cfg_grupo = preparar_grupo(args) if "--grupo" in args else None
    if "--nova" in args:
        i = args.index("--nova")
        SESSAO.unlink(missing_ok=True)
        arquivar_chat()
        pedido_inicial = args[i + 1] if i + 1 < len(args) else "Vamos continuar a crônica."
    url = f"http://127.0.0.1:{PORTA}/"
    if cfg_grupo:
        url += "?anfitriao=" + cfg_grupo["chave_anfitriao"]
    try:
        servidor = ThreadingHTTPServer(("0.0.0.0" if REDE else "127.0.0.1", PORTA), Manipulador)
    except OSError:
        print(f"A interface já está aberta em {url}")
        if "--sem-navegador" not in args:
            abrir_janela(url)
        return
    if "--nova" not in args and ler_config().get("nova_conversa_ao_iniciar"):
        # conversa nova: o histórico antigo é arquivado e o Narrador recomeça lendo os arquivos da campanha
        SESSAO.write_text(MARCA_NOVA, encoding="utf-8")
        arquivar_chat()
    if cfg_grupo:
        print("Mesa em GRUPO aberta (feche esta janela para encerrar).")
        print(f"  Seu link de anfitrião (não compartilhe): {url}")
        print(f"  Senha da mesa para os amigos: {cfg_grupo['senha_grupo']}")
        if REDE:
            for ip in enderecos_rede():
                print(f"  Na rede local/Tailscale: http://{ip}:{PORTA}/")
        if "--sem-tunel" not in args:
            abrir_tunel()
    else:
        print(f"Interface da mesa em {url}  (feche esta janela para encerrar)")
    try:   # voz do Narrador e microfone: só se estiverem ligados nas configurações (começam desligados)
        preferencias.abrir_ao_iniciar()
    except Exception:
        pass
    if "--sem-navegador" not in args:
        threading.Timer(0.8, abrir_janela, [url]).start()
    servidor.serve_forever()


if __name__ == "__main__":
    main()
