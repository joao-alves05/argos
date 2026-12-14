"""Janela do olho do Argos: pequena, sem borda, sempre por cima e arrastavel.

- le estado.json a cada 100 ms (arquivo ausente ou invalido = dormindo);
- duplo clique alterna entre o olho normal e a versao mini;
- botao direito: Pausar/Retomar, Calar e Fechar (gravam comando.json).
"""
import json
import os
import tempfile
import time

TAM = 120
TAM_MINI = 40
INTERVALO_MS = 100
CHAVE = "#010101"  # cor que vira transparente
MAX_LOG = 50 * 1024
MODOS = ("dormindo", "trabalhando", "falando", "pausado")


def pasta_estado():
    """Pasta de estado, preparada por voz.preparar() (modo 700 e dono conferido)."""
    base = os.environ.get("ARGOS_PASTA") or os.path.join(tempfile.gettempdir(), "argos")
    try:
        from argos import voz
        if os.path.abspath(voz.PASTA) == os.path.abspath(base):
            voz.preparar()
            return base
    except ImportError:
        pass
    os.makedirs(base, mode=0o700, exist_ok=True)
    return base


def gravar_atomico(caminho, dados):
    """Grava JSON em arquivo temporario e troca de uma vez (os.replace)."""
    tmp = "%s.%d.tmp" % (caminho, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dados, f)
    os.replace(tmp, caminho)


def registrar_erro(lugar, exc, arquivo=None, pasta=None):
    """Uma linha no erro.log: data, lugar, tipo, errno e so o nome-base do arquivo.
    Nunca grava a mensagem do erro nem caminho completo. Nao levanta erro."""
    try:
        pasta = pasta or pasta_estado()
        log = os.path.join(pasta, "erro.log")
        try:
            if os.path.getsize(log) > MAX_LOG:
                os.replace(log, log + ".1")
        except OSError:
            pass
        linha = "%s olho.%s %s errno=%s arquivo=%s\n" % (
            time.strftime("%Y-%m-%d %H:%M:%S"), lugar, type(exc).__name__,
            getattr(exc, "errno", None) or "-",
            os.path.basename(arquivo) if arquivo else "-")
        with open(log, "a", encoding="utf-8") as f:
            f.write(linha)
    except Exception:
        pass


def _trava_sistema(caminho):
    """Tenta pegar uma trava do sistema sem bloquear. Devolve o arquivo aberto
    (a trava dura enquanto ele ficar aberto) ou None se outro processo a tem."""
    f = open(caminho, "a+b")
    try:
        f.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close()
        return None


_cache_vivo = {}
CACHE_VIVO_S = 5.0


def residente_vivo(pasta=None, agora=time.monotonic):
    """Ha um residente de voz vivo? Resultado guardado por 5 s: conferir a trava
    a cada 100 ms faria o residente recem-lancado perder a vez."""
    chave = os.path.abspath(pasta or "")
    t = agora()
    antigo = _cache_vivo.get(chave)
    if antigo and t - antigo[0] < CACHE_VIVO_S:
        return antigo[1]
    valor = _residente_vivo_agora(pasta)
    _cache_vivo[chave] = (t, valor)
    return valor


def _residente_vivo_agora(pasta=None):
    """Usa voz.residente_vivo() quando a pasta e a da voz; senao tenta a trava
    residente.lock (se conseguir pegar, ninguem a tem)."""
    try:
        pasta = pasta or pasta_estado()
        from argos import voz
        if hasattr(voz, "residente_vivo") and os.path.abspath(voz.PASTA) == os.path.abspath(pasta):
            return bool(voz.residente_vivo())
    except ImportError:
        pass
    try:
        f = _trava_sistema(os.path.join(pasta, "residente.lock"))
    except OSError as e:
        registrar_erro("trava_residente", e, "residente.lock")
        return True  # na duvida, confia no estado
    if f is None:
        return True
    f.close()
    return False


PRESO_S = 120  # estado ativo velho demais, sem residente = preso


AVISO_VALE_S = 60
AVISOS = {"sem_som": "Sem som: falta o ffplay neste computador.",
          "sem_voz": "Sem voz: não foi possível gerar a fala."}


def ler_estado(pasta=None, agora=time.time, vivo=None):
    """(modo, aviso) lidos de estado.json. Qualquer problema vira ('dormindo', None).
    'falando'/'trabalhando' com mais de 2 min e sem residente vivo tambem viram dormindo.
    O aviso so vale por 60 s."""
    caminho = os.path.join(pasta or pasta_estado(), "estado.json")
    try:
        with open(caminho, "r", encoding="utf-8") as f:
            d = json.load(f)
        modo = d.get("modo")
        if modo not in MODOS:
            return "dormindo", None
        if modo in ("falando", "trabalhando"):
            try:
                desde = float(d.get("desde"))
            except (TypeError, ValueError):
                desde = 0.0
            if agora() - desde > PRESO_S and not (vivo or (lambda: residente_vivo(pasta)))():
                modo = "dormindo"
        aviso = d.get("aviso")
        if aviso not in AVISOS:
            return modo, None
        try:
            if not 0 <= agora() - float(d.get("aviso_desde")) <= AVISO_VALE_S:
                aviso = None
        except (TypeError, ValueError):
            aviso = None
        return modo, aviso
    except (OSError, ValueError, AttributeError):
        return "dormindo", None


def ler_modo(pasta=None, agora=time.time, vivo=None):
    return ler_estado(pasta, agora, vivo)[0]


def gravar_comando(acao, pasta=None):
    gravar_atomico(os.path.join(pasta or pasta_estado(), "comando.json"),
                   {"acao": acao, "em": time.time()})


def carregar_posicao(pasta=None):
    try:
        with open(os.path.join(pasta or pasta_estado(), "posicao.json"), "r", encoding="utf-8") as f:
            d = json.load(f)
        return int(d["x"]), int(d["y"]), bool(d.get("mini", False))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def salvar_posicao(x, y, mini, pasta=None):
    gravar_atomico(os.path.join(pasta or pasta_estado(), "posicao.json"),
                   {"x": int(x), "y": int(y), "mini": bool(mini)})


class Olho:
    def __init__(self):
        import tkinter as tk
        from PIL import ImageTk
        from argos import desenho

        self.tk, self.ImageTk, self.desenho = tk, ImageTk, desenho
        self.pasta = pasta_estado()
        self.modo = "dormindo"
        self.aviso = None
        self.dica = None
        self.quadro = 0
        self.cache = {}
        self.arrasto = None
        pos = carregar_posicao(self.pasta)
        self.mini = bool(pos and pos[2])

        self.raiz = tk.Tk()
        self.raiz.title("Argos")
        self.raiz.overrideredirect(True)
        self.raiz.attributes("-topmost", True)
        try:
            self.raiz.attributes("-transparentcolor", CHAVE)
        except tk.TclError as e:
            registrar_erro("transparencia", e, pasta=self.pasta)
        self.raiz.configure(bg=CHAVE)
        self.tela = tk.Canvas(self.raiz, bg=CHAVE, highlightthickness=0, bd=0)
        self.tela.pack()
        self.imagem_id = self.tela.create_image(0, 0, anchor="nw")
        self._tamanho()

        x, y = (pos[0], pos[1]) if pos else (self.raiz.winfo_screenwidth() - TAM - 40, 40)
        self._posicionar(x, y)

        self.menu = tk.Menu(self.raiz, tearoff=0)
        self.menu.add_command(label="Pausar", command=self._pausar_retomar)
        self.menu.add_command(label="Calar", command=lambda: self._comando("calar"))
        self.menu.add_separator()
        self.menu.add_command(label="Fechar", command=self.raiz.destroy)

        self.tela.bind("<ButtonPress-1>", self._apertou)
        self.tela.bind("<B1-Motion>", self._arrastou)
        self.tela.bind("<ButtonRelease-1>", self._soltou)
        self.tela.bind("<Double-Button-1>", self._duplo)
        self.tela.bind("<Button-3>", self._menu)
        self.tela.bind("<Enter>", self._mostrar_dica)
        self.tela.bind("<Leave>", self._esconder_dica)
        self.raiz.after(INTERVALO_MS, self._tic)
        self._desenhar()

    # -- tamanho e posicao
    def _lado(self):
        return TAM_MINI if self.mini else TAM

    def _tamanho(self):
        self.tela.configure(width=self._lado(), height=self._lado())

    def _posicionar(self, x, y):
        w, h = self.raiz.winfo_screenwidth(), self.raiz.winfo_screenheight()
        x = max(0, min(int(x), w - self._lado()))
        y = max(0, min(int(y), h - self._lado()))
        self.raiz.geometry("%dx%d+%d+%d" % (self._lado(), self._lado(), x, y))

    def _salvar(self):
        try:
            salvar_posicao(self.raiz.winfo_x(), self.raiz.winfo_y(), self.mini, self.pasta)
        except OSError as e:
            registrar_erro("salvar_posicao", e, "posicao.json", self.pasta)

    # -- gestos
    def _mostrar_dica(self, ev):
        self._esconder_dica()
        if not self.aviso:
            return
        d = self.tk.Toplevel(self.raiz)
        d.overrideredirect(True)
        d.attributes("-topmost", True)
        self.tk.Label(d, text=AVISOS[self.aviso], bg="#1d1f1e", fg="#cfd8d4", padx=8, pady=4,
                      relief="solid", bd=1).pack()
        d.geometry("+%d+%d" % (ev.x_root + 12, ev.y_root + 18))
        self.dica = d

    def _esconder_dica(self, _ev=None):
        if self.dica is not None:
            self.dica.destroy()
            self.dica = None

    def _apertou(self, ev):
        self._esconder_dica()
        self.arrasto = (ev.x_root - self.raiz.winfo_x(), ev.y_root - self.raiz.winfo_y())

    def _arrastou(self, ev):
        if self.arrasto:
            self._posicionar(ev.x_root - self.arrasto[0], ev.y_root - self.arrasto[1])

    def _soltou(self, _ev):
        if self.arrasto:
            self.arrasto = None
            self._salvar()

    def _duplo(self, _ev):
        x, y = self.raiz.winfo_x(), self.raiz.winfo_y()
        antes = self._lado()
        self.mini = not self.mini
        # mantem o centro no mesmo lugar
        d = (antes - self._lado()) // 2
        self._tamanho()
        self._posicionar(x + d, y + d)
        self._desenhar()
        self._salvar()

    def _menu(self, ev):
        self.menu.entryconfigure(0, label="Retomar" if self.modo == "pausado" else "Pausar")
        try:
            self.menu.tk_popup(ev.x_root, ev.y_root)
        finally:
            self.menu.grab_release()

    def _comando(self, acao):
        try:
            gravar_comando(acao, self.pasta)
        except OSError as e:
            registrar_erro("comando", e, "comando.json", self.pasta)

    def _pausar_retomar(self):
        self._comando("retomar" if self.modo == "pausado" else "pausar")

    # -- desenho e leitura do estado
    def _desenhar(self):
        animado = self.modo in ("trabalhando", "falando")
        q = self.quadro % self.desenho.QUADROS if animado else 0
        chave = (self.modo, q, self.mini, bool(self.aviso))
        foto = self.cache.get(chave)
        if foto is None:
            try:
                if self.mini:
                    img = self.desenho.desenhar_mini(self.modo, TAM_MINI, q, aviso=bool(self.aviso))
                else:
                    img = self.desenho.desenhar(self.modo, TAM, q, ss=3, aviso=bool(self.aviso))
                fundo = self.ImageTk.Image.new("RGB", img.size, (1, 1, 1))
                fundo.paste(img, (0, 0), img)
                foto = self.ImageTk.PhotoImage(fundo, master=self.raiz)
            except Exception as e:  # nao derruba a janela por causa de um quadro
                registrar_erro("desenho", e, pasta=self.pasta)
                return
            self.cache[chave] = foto
        self.tela.itemconfigure(self.imagem_id, image=foto)

    def _tic(self):
        try:
            self.modo, novo = ler_estado(self.pasta)
            if novo != self.aviso:
                self.aviso = novo
                if self.dica is not None:
                    self._esconder_dica()
            self.quadro += 1
            self._desenhar()
        except Exception as e:
            registrar_erro("tic", e, pasta=self.pasta)
        self.raiz.after(INTERVALO_MS, self._tic)

    def rodar(self):
        self.raiz.mainloop()


def avisar(msg):
    """Aviso visivel: janela simples se o tkinter abrir, senao o console."""
    try:
        import tkinter as tk
        r = tk.Tk()
        r.title("Argos")
        tk.Label(r, text=msg, padx=24, pady=16, justify="left").pack()
        tk.Button(r, text="Ok", width=8, command=r.destroy).pack(pady=(0, 16))
        r.mainloop()
    except Exception:
        print(msg)


def verificar_pillow():
    try:
        import importlib
        importlib.import_module("PIL.Image")
        importlib.import_module("PIL.ImageTk")
        return True
    except ImportError as e:
        registrar_erro("pillow", e)
        avisar("O olho do Argos precisa do Pillow.\nInstale com: python -m pip install pillow")
        return False


def main():
    import sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    try:
        trava = _trava_sistema(os.path.join(pasta_estado(), "olho.lock"))
    except OSError as e:
        registrar_erro("trava", e, "olho.lock")
        return
    if trava is None:
        return  # ja existe um olho aberto
    if not verificar_pillow():
        trava.close()
        return
    try:
        Olho().rodar()
    except Exception as e:
        registrar_erro("main", e)


if __name__ == "__main__":
    main()
