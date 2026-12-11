#!/usr/bin/env python3
"""
Preferências da mesa que valem em todo lugar (interface solo, grupo e terminal):
voz do Narrador e microfone. Ficam em ferramentas/config-interface.json e começam DESLIGADAS.

Uso pelo terminal (o Narrador usa quando o jogador diz "com voz"/"sem voz"):
  py -3.12 ferramentas/preferencias.py voz on|off
  py -3.12 ferramentas/preferencias.py microfone on|off
  py -3.12 ferramentas/preferencias.py            # mostra o estado
"""
import json
import os
import pathlib
import re
import subprocess
import sys
import seguro  # gravação à prova de queda de energia

AQUI = pathlib.Path(__file__).resolve().parent
RAIZ = AQUI.parent
CONFIG = AQUI / "config-interface.json"
ESTADO = RAIZ / "campanha" / "estado-atual.md"
TITULO_MICROFONE = "Microfone da mesa"


def ler():
    try:
        cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
        return cfg if isinstance(cfg, dict) else {}
    except (OSError, ValueError):
        return {}


def gravar(**valores):
    cfg = ler()
    cfg.update(valores)
    seguro.gravar(CONFIG, json.dumps(cfg, ensure_ascii=False, indent=2))


def voz_ligada():
    return bool(ler().get("voz_narrador", False))


def microfone_ligado():
    return bool(ler().get("microfone", False))


def anotar_voz_no_estado(ligada):
    """Mantém a linha '- Voz:' de estado-atual.md igual à configuração (o Narrador lê essa linha)."""
    try:
        txt = ESTADO.read_text(encoding="utf-8")
    except OSError:
        return
    linha = ("- Voz: LIGADA (desliga na engrenagem ⚙ ou dizendo \"sem voz\")" if ligada
             else "- Voz: DESLIGADA (liga na engrenagem ⚙ ou dizendo \"com voz\")")
    novo, n = re.subn(r"^- Voz:.*$", linha, txt, count=1, flags=re.M)
    if n and novo != txt:
        seguro.gravar(ESTADO, novo)


def _python_sem_janela():
    exe = pathlib.Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    return str(pyw if pyw.exists() else exe)


def _segundo_plano(*args):
    kwargs = {"cwd": str(RAIZ), "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
              "stdin": subprocess.DEVNULL}
    if os.name == "nt":
        kwargs["creationflags"] = 0x00000008 | 0x00000200  # DETACHED_PROCESS | NEW_PROCESS_GROUP
    subprocess.Popen([_python_sem_janela(), *args], **kwargs)


def voz_local():
    """A voz roda no PC (Chatterbox/Kokoro)? Senão, vem da internet e toca nos navegadores."""
    return (ler().get("voz_provedor") or "openai") == "local"


def ligar_voz(ligada):
    """Grava a preferência, anota no estado da cena e abre/fecha o servidor de voz (só a voz local tem servidor)."""
    gravar(voz_narrador=bool(ligada))
    anotar_voz_no_estado(ligada)
    falar = str(AQUI / "falar.py")
    if ligada and not voz_local():
        return
    if ligada:
        _segundo_plano(falar, "--abrir")          # carrega o modelo antes da primeira fala
    else:
        _segundo_plano(falar, "--desligar-tudo")  # para a fala e fecha o servidor


def tem_whisper():
    import importlib.util
    return all(importlib.util.find_spec(m) for m in ("faster_whisper", "keyboard", "sounddevice"))


def microfone_aberto():
    if os.name != "nt":
        return False
    r = subprocess.run(["tasklist", "/v", "/fo", "csv", "/fi", "IMAGENAME eq pythonw.exe"],
                       capture_output=True, text=True, errors="ignore")
    return TITULO_MICROFONE in r.stdout


def abrir_microfone():
    """Abre a janelinha do microfone se ele estiver ligado, instalado e ainda fechado. Devolve um aviso ou ''."""
    if not tem_whisper():
        return "O microfone precisa do Whisper: baixe em ⚙ → Modelos de IA local."
    if not microfone_aberto():
        _segundo_plano(str(AQUI / "microfone.py"))
    return ""


def fechar_microfone():
    if os.name == "nt":
        subprocess.run(["taskkill", "/f", "/fi", f"WINDOWTITLE eq {TITULO_MICROFONE}"],
                       capture_output=True, text=True, errors="ignore")


def ligar_microfone(ligado):
    gravar(microfone=bool(ligado))
    if ligado:
        return abrir_microfone()
    fechar_microfone()
    return ""


def abrir_ao_iniciar():
    """Chamado ao abrir a mesa: abre só o que estiver ligado nas preferências."""
    if voz_ligada() and voz_local():
        _segundo_plano(str(AQUI / "falar.py"), "--abrir")
    if microfone_ligado():
        abrir_microfone()


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = [a.lower() for a in sys.argv[1:]]
    if len(args) == 2 and args[0] in ("voz", "microfone") and args[1] in ("on", "off"):
        ligado = args[1] == "on"
        if args[0] == "voz":
            ligar_voz(ligado)
            print("Voz do Narrador " + ("LIGADA." if ligado else "DESLIGADA."))
        else:
            aviso = ligar_microfone(ligado)
            print("Microfone " + ("LIGADO." if ligado else "DESLIGADO.") + (" " + aviso if aviso else ""))
        return
    if args:
        sys.exit("Uso: preferencias.py [voz on|off] [microfone on|off]")
    print(f"Voz do Narrador: {'ligada' if voz_ligada() else 'desligada'}")
    print(f"Microfone: {'ligado' if microfone_ligado() else 'desligado'}")


if __name__ == "__main__":
    main()
