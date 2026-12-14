"""Gancho e motor de voz do Argos (ligado ao Claude Code).

Sem argumento: gancho Stop. Com "trabalhando": gancho UserPromptSubmit.
Com "--residente": processo que fala a fila.
"""
import collections
import glob
import json
import os
import re
import subprocess
import sys
import tempfile
import time

if os.name == "nt":
    import msvcrt
else:
    import fcntl

AQUI = os.path.dirname(os.path.abspath(__file__))
PASTA = os.environ.get("ARGOS_PASTA") or os.path.join(tempfile.gettempdir(), "argos")
LIMITE_LOG = 50 * 1024
LIMITE_SINTESE = 30
PADRAO = {"voz": "pt-BR-FranciscaNeural", "velocidade": 0, "volume": 0, "minutos_ocioso": 10,
          "horas_pausa_max": 2}
LIMITES = {"minutos_ocioso": (1, 240), "horas_pausa_max": (0.1, 24)}
AVISOS = ("sem_som", "sem_voz")


def caminho(*partes):
    return os.path.join(PASTA, *partes)


def preparar():
    """Cria a pasta de estado (700 no Linux) e recusa pasta de outro dono."""
    os.makedirs(PASTA, mode=0o700, exist_ok=True)
    os.makedirs(caminho("fila"), mode=0o700, exist_ok=True)
    if os.name != "nt":
        if os.stat(PASTA).st_uid != os.getuid():
            raise PermissionError("pasta de estado de outro dono")
        os.chmod(PASTA, 0o700)


def desligado():
    return os.path.exists(os.path.join(AQUI, "desligado"))


# ---------- log e gravacao ----------

def registrar_erro(lugar, exc):
    """Uma linha: data, lugar, tipo, errno e nome-base do arquivo. Nunca o texto."""
    try:
        preparar()
        log = caminho("erro.log")
        if os.path.exists(log) and os.path.getsize(log) > LIMITE_LOG:
            os.replace(log, log + ".1")
        nome = os.path.basename(str(exc.filename)) if getattr(exc, "filename", None) else "-"
        no = getattr(exc, "errno", None)
        linha = "%s %s %s errno=%s %s\n" % (
            time.strftime("%Y-%m-%dT%H:%M:%S"), lugar, type(exc).__name__,
            "-" if no is None else no, nome)
        with open(log, "a", encoding="utf-8") as f:
            f.write(linha)
    except Exception:
        pass


def gravar_atomico(destino, texto):
    tmp = destino + ".tmp"
    try:
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(texto)
        for tentativa in range(5):  # o olho pode estar lendo o arquivo
            try:
                os.replace(tmp, destino)
                return True
            except PermissionError:
                if tentativa == 4:
                    raise
                time.sleep(0.02)
    except OSError as e:
        registrar_erro("gravar", e)
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False


def estado_atual():
    try:
        with open(caminho("estado.json"), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def marcar(modo, aviso=None):
    """Grava o estado. O aviso (sem_som/sem_voz) vale 60 s e sobrevive as marcas seguintes."""
    d = {"modo": modo, "desde": time.time()}
    antigo = estado_atual()
    try:
        if aviso:
            d.update(aviso=aviso, aviso_desde=time.time())
        elif antigo.get("aviso") in AVISOS and time.time() - float(antigo["aviso_desde"]) <= 60:
            d.update(aviso=antigo["aviso"], aviso_desde=antigo["aviso_desde"])
    except (KeyError, TypeError, ValueError):
        pass
    return gravar_atomico(caminho("estado.json"), json.dumps(d))


def avisar(aviso):
    marcar(estado_atual().get("modo") or "dormindo", aviso)


def ler_config():
    cfg = dict(PADRAO)
    try:
        with open(os.path.join(AQUI, "config.json"), encoding="utf-8") as f:
            lido = json.load(f)
        for k in PADRAO:
            v = lido.get(k)
            if isinstance(PADRAO[k], str):
                ok = isinstance(v, str)
            else:
                ok = isinstance(v, (int, float)) and not isinstance(v, bool)
                if ok and k in LIMITES and not LIMITES[k][0] <= v <= LIMITES[k][1]:
                    registrar_erro("config", ValueError("%s fora do intervalo" % k))
                    ok = False
            if ok:
                cfg[k] = v
    except FileNotFoundError:
        pass
    except (OSError, ValueError, AttributeError) as e:
        registrar_erro("config", e)
    return cfg


def modo_atual():
    return estado_atual().get("modo")


def marcar_gancho(modo):
    if modo_atual() != "pausado":  # a pausa sobrevive aos ganchos
        marcar(modo)


def tocar_gancho():
    try:
        preparar()
        arq = caminho("ultimo_gancho")
        with open(arq, "a"):
            pass
        os.utime(arq)
    except OSError as e:
        registrar_erro("ultimo_gancho", e)


# ---------- texto ----------

def limpar_texto(t):
    t = re.sub(r"```.*?(```|\Z)", " ", t, flags=re.S)
    t = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"(https?://|www\.)\S+", " ", t)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"^\s{0,3}(#{1,6}|>|[-*+])\s+", "", t, flags=re.M)
    t = re.sub(r"-{3,}|[*_~|#`]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def ler_resposta(dados):
    msg = dados.get("last_assistant_message")
    if isinstance(msg, str) and msg.strip():
        return msg
    arq = dados.get("transcript_path")
    if not isinstance(arq, str) or not os.path.isfile(arq):
        return ""
    try:
        with open(arq, encoding="utf-8", errors="replace") as f:
            linhas = collections.deque(f, maxlen=400)
    except OSError as e:
        registrar_erro("transcricao", e)
        return ""
    for linha in reversed(linhas):
        try:
            item = json.loads(linha)
            if item.get("type") != "assistant":
                continue
            blocos = item["message"]["content"]
            if isinstance(blocos, str):
                return blocos
            texto = " ".join(b.get("text", "") for b in blocos if b.get("type") == "text")
            if texto.strip():
                return texto
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return ""


# ---------- fila ----------

def enfileirar(texto):
    preparar()
    ns = time.time_ns()
    tmp = caminho("fila", "%d.%d.tmp" % (ns, os.getpid()))
    try:
        with open(tmp, "w", encoding="utf-8", errors="replace") as f:
            f.write(texto)
        while True:  # os.link nunca sobrescreve
            final = caminho("fila", "%d.txt" % ns)
            try:
                os.link(tmp, final)
                return final
            except FileExistsError:
                ns += 1
            except (OSError, AttributeError):
                break
        while True:  # sem link: open("x") tambem nao sobrescreve
            final = caminho("fila", "%d.txt" % ns)
            try:
                with open(final, "x", encoding="utf-8", errors="replace") as f:
                    f.write(texto)
                return final
            except FileExistsError:
                ns += 1
    except OSError as e:
        registrar_erro("fila", e)
        return None
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def nomes_fila():
    try:
        nomes = [n for n in os.listdir(caminho("fila")) if n.endswith(".txt")]
    except OSError:
        return []
    return sorted(nomes, key=lambda n: (len(n), n))


def limpar_fila():
    for n in nomes_fila():
        try:
            os.remove(caminho("fila", n))
        except OSError as e:
            registrar_erro("limpar_fila", e)


def limpar_mp3():
    for arq in glob.glob(os.path.join(glob.escape(PASTA), "fala*.mp3")):
        try:
            os.remove(arq)
        except OSError as e:
            registrar_erro("mp3", e)


def limpar_tmp(agora=time.time):
    for pasta in (PASTA, caminho("fila")):
        for arq in glob.glob(os.path.join(glob.escape(pasta), "*.tmp")):
            try:
                if agora() - os.path.getmtime(arq) > 60:
                    os.remove(arq)
            except OSError:
                pass


def proximo(falhas, dormir, deixados=()):
    """None se a fila esta vazia; senao (nome, texto). Texto None = falha de leitura.
    O item NAO sai da fila aqui: so depois de falado inteiro."""
    nomes = [n for n in nomes_fila() if n not in deixados]
    if not nomes:
        return None
    nome = nomes[0]
    arq = caminho("fila", nome)
    try:
        with open(arq, encoding="utf-8") as f:
            texto = f.read()
        falhas.pop(nome, None)
        return nome, texto
    except (OSError, ValueError) as e:
        falhas[nome] = falhas.get(nome, 0) + 1
        if falhas[nome] >= 5:
            registrar_erro("fila-descartada", e)
            falhas.pop(nome, None)
            tirar(nome)
        else:
            dormir(1)
        return nome, None


def tirar(nome):
    """None se removeu; senao a excecao (ja registrada)."""
    try:
        os.remove(caminho("fila", nome))
    except OSError as e:
        registrar_erro("fila-remover", e)
        return e


# ---------- processos ----------

def achar_ffplay():
    nome = "ffplay.exe" if os.name == "nt" else "ffplay"
    for pasta in os.environ.get("PATH", "").split(os.pathsep):
        if pasta and os.path.isabs(pasta):
            c = os.path.join(pasta, nome)
            if os.path.isfile(c):
                return c
    local = os.environ.get("LOCALAPPDATA")
    if local and os.path.isabs(local):
        base = glob.escape(os.path.join(local, "Microsoft", "WinGet"))
        for padrao in (("Links", "ffplay.exe"), ("Packages", "*", "*", "bin", "ffplay.exe")):
            achados = sorted(glob.glob(os.path.join(base, *padrao)))
            if achados:
                return achados[0]
    return None


def pegar_trava():
    """Trava do sistema em residente.lock, sem bloquear. Devolve o arquivo aberto
    (a trava dura enquanto ele estiver aberto) ou None se outro processo a tem."""
    f = open(caminho("residente.lock"), "a+b")
    try:
        if os.name == "nt":
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def soltar_trava(f):
    try:
        if os.name == "nt":
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            fcntl.flock(f, fcntl.LOCK_UN)
    except OSError as e:
        registrar_erro("soltar_lock", e)
    finally:
        try:
            f.close()
        except OSError as e:
            registrar_erro("soltar_lock", e)


def residente_vivo():
    try:
        preparar()
        f = pegar_trava()
    except OSError as e:
        registrar_erro("lock", e)
        return False
    if f is None:
        return True
    soltar_trava(f)
    return False


def sem_console():
    if os.name == "nt":
        return {"creationflags": 0x00000008 | 0x08000000}  # DETACHED_PROCESS | CREATE_NO_WINDOW
    return {"start_new_session": True}


def lancar(cmd, lugar):
    try:
        subprocess.Popen(cmd, cwd=os.path.dirname(AQUI), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **sem_console())
    except OSError as e:
        registrar_erro(lugar, e)


def lancar_residente():
    lancar([os.path.abspath(sys.executable), os.path.abspath(__file__), "--residente"], "residente")


def subir_olho():
    """O olho tem trava propria: subir duas vezes nao abre duas janelas."""
    olho = os.path.join(AQUI, "olho.py")
    if os.path.isfile(olho):
        lancar([os.path.abspath(sys.executable), olho], "olho")


def garantir_residente():
    if not residente_vivo():
        lancar_residente()


def encerrar(deixados=()):
    """A fila nao e limpa aqui: se sobrou texto, sobe outro residente."""
    if [n for n in nomes_fila() if n not in deixados] and not desligado():
        lancar_residente()


# ---------- fala ----------

class Comandos:
    def __init__(self, agora, pausado=False):
        self.visto = agora()
        self.pausado = pausado

    def ler(self):
        try:
            with open(caminho("comando.json"), encoding="utf-8") as f:
                c = json.load(f)
            em, acao = float(c["em"]), c["acao"]
        except (OSError, ValueError, KeyError, TypeError):
            return None
        if em <= self.visto:
            return None
        self.visto = em
        if acao == "pausar":
            self.pausado = True
        elif acao == "retomar":
            self.pausado = False
        return acao if acao in ("pausar", "retomar", "calar") else None


def sintetizar(texto, destino, cfg):
    import asyncio
    import edge_tts
    com = edge_tts.Communicate(texto, cfg["voz"], rate="%+d%%" % cfg["velocidade"],
                               volume="%+d%%" % cfg["volume"])
    asyncio.run(asyncio.wait_for(com.save(destino), LIMITE_SINTESE))


def prazo(texto):
    return 15 + 0.2 * len(texto)


def parar(p):
    """Termina o tocador e ESPERA ele sair (so assim o mp3 pode ser apagado)."""
    try:
        p.terminate()
        p.wait(timeout=5)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()
    except OSError as e:
        registrar_erro("tocador", e)


def falar(texto, cmds, dormir):
    """Devolve "ok" (terminou, ou falhou e ja foi registrado), "pausar" ou "calar"."""
    ff = achar_ffplay()
    if not ff:
        registrar_erro("ffplay", FileNotFoundError("ffplay"))
        avisar("sem_som")
        return "ok"
    mp3 = caminho("fala%d.mp3" % os.getpid())
    try:
        try:
            sintetizar(texto, mp3, ler_config())
        except Exception as e:
            registrar_erro("sintese", e)
            avisar("sem_voz")
            return "ok"
        try:
            p = subprocess.Popen([ff, "-nodisp", "-autoexit", "-loglevel", "quiet", mp3],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
        except OSError as e:
            registrar_erro("tocador", e)
            avisar("sem_som")
            return "ok"
        limite = time.monotonic() + prazo(texto)
        while p.poll() is None:
            acao = cmds.ler()
            if acao in ("calar", "pausar"):
                parar(p)
                return acao
            if time.monotonic() > limite:
                p.kill()
                p.wait()
                registrar_erro("tocador", TimeoutError("prazo estourado"))
                return "ok"
            dormir(0.1)
        return "ok"
    finally:
        try:
            os.remove(mp3)
        except OSError:
            pass


def ocioso(inicio, agora):
    try:
        ultimo = os.path.getmtime(caminho("ultimo_gancho"))
    except OSError:
        ultimo = inicio
    return agora() - ultimo > ler_config()["minutos_ocioso"] * 60


def residente(agora=time.time, dormir=time.sleep):
    try:
        preparar()
    except OSError as e:
        registrar_erro("pasta", e)
        return
    limpar_tmp(agora)
    for tentativa in range(3):  # o olho pode estar olhando a trava neste instante
        trava = pegar_trava()
        if trava is not None:
            break
        if tentativa < 2:
            dormir(0.05)
    if trava is None:
        return
    deixados = set()
    try:
        inicio = agora()
        limpar_mp3()
        subir_olho()
        est = estado_atual()
        cmds = Comandos(agora, pausado=est.get("modo") == "pausado")
        marcado = cmds.pausado
        try:
            pausa_desde = float(est["desde"])
        except (KeyError, TypeError, ValueError):
            pausa_desde = inicio
        falhas, falhas_tirar = {}, {}
        pendentes = lambda: [n for n in nomes_fila() if n not in deixados]  # noqa: E731
        while True:
            if desligado():
                limpar_fila()
                break
            if cmds.ler() == "calar":
                limpar_fila()
            if cmds.pausado != marcado:
                marcado = cmds.pausado
                pausa_desde = agora()
                marcar("pausado" if marcado else ("falando" if pendentes() else "dormindo"))
            if cmds.pausado and agora() - pausa_desde > ler_config()["horas_pausa_max"] * 3600:
                registrar_erro("pausa", TimeoutError("pausa esquecida expirou"))
                limpar_fila()
                cmds.pausado = marcado = False
                marcar("dormindo")
            item = None if cmds.pausado else proximo(falhas, dormir, deixados)
            if item is None:
                if not cmds.pausado and not pendentes() and ocioso(inicio, agora):
                    break
                dormir(0.2)
                continue
            nome, texto = item
            if texto is None:  # falha de leitura, ja contada
                continue
            resultado = "ok"
            if texto.strip():
                marcar("falando")
                resultado = falar(texto, cmds, dormir)
            if resultado == "calar":
                limpar_fila()
            elif resultado == "ok" and tirar(nome):
                falhas_tirar[nome] = falhas_tirar.get(nome, 0) + 1
                if falhas_tirar[nome] >= 3:  # nao fala de novo em laco
                    deixados.add(nome)
                    registrar_erro("fila-deixada", OSError("nao saiu da fila"))
            if not cmds.pausado and not pendentes():
                marcar("dormindo")
    except Exception as e:
        registrar_erro("residente", e)
    finally:
        soltar_trava(trava)
        encerrar(deixados)


# ---------- ganchos ----------

def gancho(argv):
    if desligado():
        return
    tocar_gancho()
    if argv[1:2] == ["trabalhando"]:
        marcar_gancho("trabalhando")
    else:
        try:
            dados = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="replace") or "{}")
        except ValueError:
            dados = {}
        texto = limpar_texto(ler_resposta(dados if isinstance(dados, dict) else {}))
        if texto:
            enfileirar(texto)
        marcar_gancho("dormindo")
    garantir_residente()


def main(argv):
    os.chdir(os.path.dirname(AQUI))
    try:
        if argv[1:2] == ["--residente"]:
            residente()
        else:
            gancho(argv)
    except Exception as e:
        registrar_erro("gancho", e)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
