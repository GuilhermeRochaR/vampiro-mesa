#!/usr/bin/env python3
"""
Microfone da mesa: aperte para falar, com o Whisper offline (faster-whisper, na GPU se houver).

Como usar:
  1. Abra o Claude Code no terminal (o jogo).
  2. Rode este programa (Microfone.bat na pasta da mesa, ou: pyw -3.12 ferramentas/microfone.py).
     Uma janelinha fica sempre por cima, no canto da tela.
  3. Com o terminal do jogo em foco, aperte F9 (ou clique em "Falar"): grava, e a transcrição vai aparecendo.
  4. Aperte F9 de novo: o texto é colado no terminal e enviado (Enter).
     F10 (durante a gravação) ou o botão "Cancelar" descartam a fala.
  Ao começar a gravar, a narração que estiver tocando é interrompida (para o microfone não ouvir o Narrador).

Opções:
  --tecla f9              tecla de falar (padrão f9)
  --modelo large-v3-turbo modelo do Whisper (tiny, base, small, medium, large-v3, large-v3-turbo)
  --cpu                   força o processador
  --digitar               digita o texto em vez de colar (se Ctrl+V não funcionar no seu terminal)
"""
import argparse
import ctypes
import os
import pathlib
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import traceback

RAIZ = pathlib.Path(__file__).resolve().parent.parent
LOG = pathlib.Path(__file__).resolve().parent / "microfone.log"
TAXA = 16000
VOCABULARIO = ("Vampiro: A Máscara, Narrador, Nosferatu, Camarilla, Membros, Força de Vontade, "
               "Pontos de Sangue, Ofuscação, Animalismo, Sabá, Anarquistas, Príncipe, Senhor, Cria, Besta, Frenesi.")


def vocabulario():
    """Termos do jogo + nomes da campanha em andamento (cidade, NPCs, locais, personagem), para o Whisper acertar."""
    import re
    camp = RAIZ / "campanha"
    nomes = []
    try:
        m = re.search(r"^- Cidade e época:[ \t]*(.+)$", (camp / "cronica.md").read_text(encoding="utf-8"), re.M)
        if m:
            nomes.append(m.group(1).split(".")[0])
    except OSError:
        pass
    for arq in (camp / "npcs.md", camp / "locais.md"):
        try:
            nomes += re.findall(r"^##\s+(.+)$", arq.read_text(encoding="utf-8"), re.M)
        except OSError:
            pass
    for f in (RAIZ / "personagens").glob("*.md"):
        if f.name != "ficha-modelo.md":
            m = re.search(r"^#\s*(?:Ficha\s*[—-]\s*)?(.+)$", f.read_text(encoding="utf-8"), re.M)
            if m:
                nomes.append(m.group(1))
    nomes = [re.sub(r"[\"()/]", " ", n).strip() for n in nomes if n.strip() != "Nome"]
    extra = ", ".join(dict.fromkeys(" ".join(n.split()) for n in nomes if n))[:400]
    return VOCABULARIO + (" " + extra + "." if extra else "")


# Frases que o Whisper costuma "inventar" no silêncio.
ALUCINACOES = ("legendas pela comunidade", "amara.org", "obrigado por assistir", "inscreva-se",
               "legendado por", "transcrição por")

user32 = ctypes.windll.user32 if os.name == "nt" else None


def log(msg):
    try:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def carregar_modelo(nome, forcar_cpu):
    if not forcar_cpu:
        try:
            import torch  # a DLL do cuBLAS/cuDNN vem junto com o PyTorch CUDA
            os.add_dll_directory(str(pathlib.Path(torch.__file__).parent / "lib"))
        except Exception:
            pass
    from faster_whisper import WhisperModel
    import numpy as np
    if not forcar_cpu:
        try:
            m = WhisperModel(nome, device="cuda", compute_type="float16")
            m.transcribe(np.zeros(TAXA, dtype=np.float32), language="pt")  # aquece a GPU
            return m, "GPU"
        except Exception as e:
            log(f"GPU indisponível, usando CPU: {e}")
    nome_cpu = nome if nome in ("tiny", "base", "small") else "small"
    return WhisperModel(nome_cpu, device="cpu", compute_type="int8"), f"CPU ({nome_cpu})"


class Microfone:
    def __init__(self, args):
        self.args = args
        self.modelo = None
        self.vocab = vocabulario()
        self.trava_modelo = threading.Lock()
        self.gravando = False
        self.blocos = []
        self.stream = None
        self.inicio = 0.0
        self.alvo = None          # janela (terminal) onde o texto será colado
        self.parcial = ""
        self.eventos = queue.Queue()

        self.root = tk.Tk()
        self.root.title("Microfone da mesa")
        self.root.attributes("-topmost", True)
        self.root.configure(bg="#1b1014")
        larg, alt = 420, 190
        x = self.root.winfo_screenwidth() - larg - 20
        self.root.geometry(f"{larg}x{alt}+{x}+40")
        self.meu_hwnd = None

        fonte = ("Segoe UI", 10)
        self.status = tk.Label(self.root, text="Carregando o Whisper…", fg="#e8c9a0", bg="#1b1014",
                               font=("Segoe UI", 10, "bold"), anchor="w")
        self.status.pack(fill="x", padx=10, pady=(8, 2))
        self.texto = tk.Label(self.root, text="", fg="#f2ece6", bg="#2a1a20", font=fonte,
                              wraplength=larg - 30, justify="left", anchor="nw")
        self.texto.pack(fill="both", expand=True, padx=10, pady=4)
        barra = tk.Frame(self.root, bg="#1b1014")
        barra.pack(fill="x", padx=10, pady=(2, 8))
        self.botao = tk.Button(barra, text=f"Falar ({args.tecla.upper()})", command=self.alternar_pelo_botao,
                               bg="#7a1622", fg="white", activebackground="#a01e2e", relief="flat",
                               font=("Segoe UI", 10, "bold"), state="disabled", width=14)
        self.botao.pack(side="left")
        tk.Button(barra, text="Cancelar", command=lambda: self.eventos.put("cancelar"), relief="flat",
                  bg="#3a2a30", fg="#ddd", font=fonte).pack(side="left", padx=6)
        self.auto_enviar = tk.BooleanVar(value=True)
        tk.Checkbutton(barra, text="Enviar sozinho", variable=self.auto_enviar, bg="#1b1014", fg="#ccc",
                       selectcolor="#2a1a20", activebackground="#1b1014", font=fonte).pack(side="right")

        self.root.after(100, self.processar_eventos)
        self.root.after(200, self.guardar_meu_hwnd)
        threading.Thread(target=self.iniciar_modelo, daemon=True).start()

    # ---------- infraestrutura ----------
    def guardar_meu_hwnd(self):
        if user32:
            self.meu_hwnd = user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()

    def janela_em_foco(self):
        return user32.GetForegroundWindow() if user32 else None

    def lembrar_alvo(self):
        h = self.janela_em_foco()
        if h and h != self.meu_hwnd:
            self.alvo = h

    def focar_alvo(self):
        if not (user32 and self.alvo):
            return
        if user32.GetForegroundWindow() == self.alvo:
            return
        user32.keybd_event(0x12, 0, 0, 0)        # Alt: libera o SetForegroundWindow
        user32.SetForegroundWindow(self.alvo)
        user32.keybd_event(0x12, 0, 2, 0)
        time.sleep(0.15)

    def mostrar(self, status=None, texto=None):
        if status is not None:
            self.status.config(text=status)
        if texto is not None:
            self.texto.config(text=texto)

    def processar_eventos(self):
        try:
            while True:
                ev = self.eventos.get_nowait()
                if ev == "alternar":
                    self.alternar()
                elif ev == "cancelar":
                    self.cancelar()
                elif isinstance(ev, tuple):
                    self.mostrar(*ev)
        except queue.Empty:
            pass
        self.lembrar_alvo()
        if self.gravando:
            self.status.config(text=f"● Gravando… {time.time() - self.inicio:4.0f}s   ({self.args.tecla.upper()} envia, F10 cancela)")
        self.root.after(100, self.processar_eventos)

    def iniciar_modelo(self):
        try:
            self.modelo, onde = carregar_modelo(self.args.modelo, self.args.cpu)
        except Exception as e:
            log(traceback.format_exc())
            self.eventos.put((f"Erro ao carregar o Whisper: {e}", ""))
            return
        import keyboard
        keyboard.add_hotkey(self.args.tecla, lambda: (self.lembrar_alvo(), self.eventos.put("alternar")),
                            suppress=True)
        keyboard.add_hotkey("f10", lambda: self.eventos.put("cancelar"), suppress=True)
        self.eventos.put((f"Pronto ({onde}). Com o terminal do jogo em foco, aperte {self.args.tecla.upper()}.", ""))
        self.root.after(0, lambda: self.botao.config(state="normal"))

    # ---------- gravação ----------
    def alternar_pelo_botao(self):
        # Clicar no botão rouba o foco: o alvo continua sendo o último terminal lembrado.
        self.alternar()

    def alternar(self):
        if not self.modelo:
            return
        if self.gravando:
            self.parar_e_enviar()
        else:
            self.comecar()

    def comecar(self):
        import sounddevice as sd
        subprocess.Popen([sys.executable.replace("pythonw", "python"), str(RAIZ / "ferramentas" / "falar.py"), "--parar"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=0x08000000 if os.name == "nt" else 0)  # sem janela
        self.blocos = []
        self.parcial = ""
        try:
            self.stream = sd.InputStream(samplerate=TAXA, channels=1, dtype="float32",
                                         callback=lambda d, *_: self.blocos.append(d[:, 0].copy()))
            self.stream.start()
        except Exception as e:
            log(traceback.format_exc())
            self.mostrar(f"Erro no microfone: {e}")
            return
        self.gravando = True
        self.inicio = time.time()
        self.botao.config(text=f"Enviar ({self.args.tecla.upper()})", bg="#1f6b3a")
        self.mostrar(texto="…")
        threading.Thread(target=self.laco_parcial, daemon=True).start()

    def audio(self):
        import numpy as np
        return np.concatenate(self.blocos) if self.blocos else np.zeros(0, dtype="float32")

    def transcrever(self, a, final):
        import numpy as np
        if len(a) < TAXA * 0.4 or float(np.sqrt(np.mean(a ** 2))) < 0.0008:
            return ""
        with self.trava_modelo:
            segs, _ = self.modelo.transcribe(a, language="pt", beam_size=5 if final else 1,
                                             vad_filter=final, initial_prompt=self.vocab,
                                             condition_on_previous_text=False)
            txt = " ".join(s.text.strip() for s in segs).strip()
        if any(h in txt.lower() for h in ALUCINACOES):
            txt = ""
        return txt

    def laco_parcial(self):
        while self.gravando:
            time.sleep(0.7)
            if not self.gravando:
                break
            try:
                txt = self.transcrever(self.audio(), final=False)
            except Exception:
                log(traceback.format_exc())
                continue
            if self.gravando and txt:
                self.parcial = txt
                self.eventos.put((None, txt))

    def fechar_stream(self):
        self.gravando = False
        if self.stream:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            self.stream = None
        self.botao.config(text=f"Falar ({self.args.tecla.upper()})", bg="#7a1622")

    def cancelar(self):
        if not self.gravando:
            return
        self.fechar_stream()
        self.mostrar("Fala descartada. Pronto.", "")

    def parar_e_enviar(self):
        self.fechar_stream()
        self.mostrar("Transcrevendo…")
        a = self.audio()

        def trabalho():
            try:
                txt = self.transcrever(a, final=True)
            except Exception as e:
                log(traceback.format_exc())
                self.eventos.put((f"Erro na transcrição: {e}", None))
                return
            if not txt:
                self.eventos.put(("Não ouvi nada. Pronto para tentar de novo.", ""))
                return
            self.root.after(0, lambda: self.colar(txt))

        threading.Thread(target=trabalho, daemon=True).start()

    def colar(self, txt):
        import keyboard
        self.mostrar(texto=txt)
        if self.args.digitar:
            self.focar_alvo()
            keyboard.write(txt, delay=0.005)
            self.finalizar_envio()
            return
        try:
            antigo = self.root.clipboard_get()
        except tk.TclError:
            antigo = None
        self.root.clipboard_clear()
        self.root.clipboard_append(txt)
        self.root.update()
        self.focar_alvo()
        keyboard.send("ctrl+v")
        self.finalizar_envio()
        if antigo is not None:
            self.root.after(1500, lambda: (self.root.clipboard_clear(), self.root.clipboard_append(antigo)))

    def finalizar_envio(self):
        import keyboard
        enviar = self.auto_enviar.get()
        if enviar:
            time.sleep(0.25)
            keyboard.send("enter")
        self.mostrar("Enviado. Pronto." if enviar else "Colado (sem enviar). Revise e aperte Enter.")

    def rodar(self):
        self.root.mainloop()


def main():
    ap = argparse.ArgumentParser(description="Aperte para falar, com Whisper offline.")
    ap.add_argument("--tecla", default="f9")
    ap.add_argument("--modelo", default="large-v3-turbo")
    ap.add_argument("--cpu", action="store_true")
    ap.add_argument("--digitar", action="store_true")
    args = ap.parse_args()
    try:
        Microfone(args).rodar()
    except Exception:
        log(traceback.format_exc())
        raise


if __name__ == "__main__":
    main()
