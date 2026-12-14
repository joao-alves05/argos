import collections
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import time
import types
import unittest
from unittest import mock

from base import ARGOS_DIR, INICIO, Base, subir_olho_real, voz

Popen_real = subprocess.Popen
PROCESSO_LENTO = [sys.executable, "-c", "import time; time.sleep(60)"]


def ler_arq(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def mp3_vazio(texto, destino, cfg):
    with open(destino, "wb") as f:
        f.write(b"mp3")


class TestTexto(Base):
    def test_12_limpa_markdown_codigo_e_url(self):
        t = ("# Titulo\nVeja **isso** e [o site](https://x.com/a) em https://y.org/b?q=1.\n"
             "```python\nprint('segredo')\n```\n- item `cod`\n| a | b |")
        r = voz.limpar_texto(t)
        for ruim in ("#", "*", "http", "print", "segredo", "```", "`", "|", "]("):
            self.assertNotIn(ruim, r)
        for bom in ("Titulo", "isso", "o site", "item", "cod"):
            self.assertIn(bom, r)

    def test_12_bloco_sem_fecha_tambem_some(self):
        self.assertEqual(voz.limpar_texto("oi ```codigo sem fim"), "oi")


class TestFila(Base):
    def test_1_mesmo_ns_nao_sobrescreve(self):
        with mock.patch.object(voz.time, "time_ns", return_value=5):
            a, b, c = (voz.enfileirar(x) for x in ("um", "dois", "tres"))
        self.assertEqual(len({a, b, c}), 3)
        self.assertEqual([ler_arq(p) for p in (a, b, c)], ["um", "dois", "tres"])

    def test_1_sem_link_recorre_a_open_x(self):
        with mock.patch.object(voz.time, "time_ns", return_value=5), \
                mock.patch.object(voz.os, "link", side_effect=OSError("sem link")):
            a, b = voz.enfileirar("um"), voz.enfileirar("dois")
        self.assertNotEqual(a, b)
        self.assertEqual(ler_arq(b), "dois")

    def test_1_nao_sobra_tmp(self):
        voz.enfileirar("x")
        self.assertEqual([n for n in os.listdir(voz.caminho("fila")) if n.endswith(".tmp")], [])

    def test_13_surrogate_solto_nao_derruba_a_gravacao(self):
        arq = voz.enfileirar("a\ud800b")
        self.assertIsNotNone(arq)
        self.assertEqual(ler_arq(arq), "a?b")

    def test_4_arquivo_ilegivel_tenta_5_vezes_e_descarta(self):
        arq = voz.enfileirar("texto")
        real = open

        def abrir(p, *a, **k):
            if str(p).endswith(".txt"):
                raise PermissionError(13, "negado", p)
            return real(p, *a, **k)

        falhas, esperas = {}, []
        with mock.patch.object(voz, "open", abrir, create=True):
            for _ in range(5):
                self.assertIsNone(voz.proximo(falhas, esperas.append)[1])
        self.assertFalse(os.path.exists(arq))
        self.assertEqual(len(esperas), 4)  # espera entre tentativas, sem laco quente
        self.assertIn("fila-descartada PermissionError errno=13", self.log())
        self.assertNotIn("texto", self.log())

    def test_14_bytes_invalidos_contam_como_falha_e_nao_derrubam(self):
        self.escrever("fila", "1.txt", dados=b"ol\xff\xfe", modo="wb")
        falhas, esperas = {}, []
        for _ in range(5):
            self.assertEqual(voz.proximo(falhas, esperas.append), ("1.txt", None))
        self.assertEqual(self.fila(), [])
        self.assertEqual(len(esperas), 4)
        self.assertIn("fila-descartada UnicodeDecodeError", self.log())

    def test_14_residente_segue_depois_do_arquivo_ruim(self):
        self.escrever("fila", "1.txt", dados=b"\xff\xfe", modo="wb")
        self.escrever("fila", "2.txt", dados="bom")
        self.ocioso_antigo()
        falados = []
        with mock.patch.object(voz, "falar", lambda t, c, d: falados.append(t) or "ok"), \
                mock.patch.object(voz, "lancar_residente") as l:
            voz.residente(self.rel.agora, self.rel.dormir)
        self.assertEqual(falados, ["bom"])
        self.assertEqual(self.fila(), [])
        l.assert_not_called()

    def test_7_tmp_antigo_apagado_e_novo_fica(self):
        velho, novo = voz.caminho("a.tmp"), voz.caminho("fila", "b.tmp")
        self.escrever("a.tmp")
        self.escrever("fila", "b.tmp")
        os.utime(velho, (time.time() - 120,) * 2)
        voz.limpar_tmp()
        self.assertFalse(os.path.exists(velho))
        self.assertTrue(os.path.exists(novo))

    def test_falha_ao_limpar_fila_vai_para_o_log(self):
        voz.enfileirar("x")
        with mock.patch.object(voz.os, "remove", side_effect=PermissionError(13, "x")):
            voz.limpar_fila()
        self.assertIn("limpar_fila PermissionError", self.log())


class TestGravacaoELog(Base):
    def test_5_gravacao_atomica_falha_nao_derruba(self):
        with mock.patch.object(voz.os, "replace", side_effect=PermissionError(13, "x")), \
                mock.patch.object(voz.time, "sleep"):
            self.assertFalse(voz.marcar("falando"))
        self.assertIn("gravar PermissionError", self.log())
        self.assertEqual([n for n in os.listdir(voz.PASTA) if n.endswith(".tmp")], [])

    def test_15_marcar_tenta_de_novo_em_permission_error(self):
        real = os.replace
        chamadas = []

        def replace(a, b):
            chamadas.append(1)
            if len(chamadas) <= 2:
                raise PermissionError(13, "olho lendo")
            return real(a, b)
        with mock.patch.object(voz.os, "replace", replace), \
                mock.patch.object(voz.time, "sleep") as dorme:
            self.assertTrue(voz.marcar("falando"))
        self.assertEqual(len(chamadas), 3)
        self.assertEqual(dorme.call_count, 2)
        self.assertEqual(json.loads(self.ler("estado.json"))["modo"], "falando")

    def test_estado_json_no_formato_do_contrato(self):
        self.assertTrue(voz.marcar("falando"))
        d = json.loads(self.ler("estado.json"))
        self.assertEqual(d["modo"], "falando")
        self.assertIsInstance(d["desde"], float)

    def test_log_so_nome_base_e_sem_texto(self):
        e = FileNotFoundError(2, "nao achou", os.path.join(self.tmp, "pasta", "segredo.txt"))
        voz.registrar_erro("fila", e)
        linha = self.log()
        self.assertIn("segredo.txt", linha)
        self.assertIn("errno=2", linha)
        self.assertNotIn(self.tmp, linha)
        self.assertEqual(len(linha.splitlines()), 1)

    def test_log_rotaciona_acima_de_50kb(self):
        self.escrever("erro.log", dados="x" * (51 * 1024))
        voz.registrar_erro("t", OSError(1, "a"))
        self.assertTrue(os.path.exists(voz.caminho("erro.log.1")))
        self.assertLess(os.path.getsize(voz.caminho("erro.log")), 1024)

    def test_config_invalido_vai_para_o_log(self):
        with open(os.path.join(self.aqui, "config.json"), "w") as f:
            f.write("{quebrado")
        self.assertEqual(voz.ler_config(), voz.PADRAO)
        self.assertIn("config JSONDecodeError", self.log())

    def test_5_minutos_ocioso_fora_de_1_a_240_volta_ao_padrao_com_log(self):
        for ruim in (0, -5, 241, 100000):
            with open(os.path.join(self.aqui, "config.json"), "w") as f:
                json.dump({"minutos_ocioso": ruim}, f)
            self.assertEqual(voz.ler_config()["minutos_ocioso"], 10)
        self.assertEqual(self.log().count("config ValueError"), 4)

    def test_5_limites_valem_dentro_do_intervalo(self):
        for bom in (1, 240, 30):
            with open(os.path.join(self.aqui, "config.json"), "w") as f:
                json.dump({"minutos_ocioso": bom, "horas_pausa_max": 0.5}, f)
            c = voz.ler_config()
            self.assertEqual((c["minutos_ocioso"], c["horas_pausa_max"]), (bom, 0.5))
        self.assertEqual(self.log(), "")

    def test_config_padrao_e_exemplo(self):
        self.assertEqual(voz.ler_config(), voz.PADRAO)
        self.assertEqual(self.log(), "")  # sem config.json nao e erro
        d = json.loads(ler_arq(os.path.join(ARGOS_DIR, "config.exemplo.json")))
        self.assertEqual(set(d), set(voz.PADRAO))


class TestPasta(Base):
    @unittest.skipIf(os.name == "nt", "modo 700 e dono so existem no Linux")
    def test_16_pasta_criada_com_700(self):
        shutil.rmtree(voz.PASTA)
        voz.preparar()
        self.assertEqual(stat.S_IMODE(os.stat(voz.PASTA).st_mode), 0o700)

    @unittest.skipIf(os.name == "nt", "modo 700 e dono so existem no Linux")
    def test_16_recusa_pasta_de_outro_dono(self):
        voz.enfileirar("nao pode falar")
        with mock.patch.object(voz.os, "getuid", return_value=os.getuid() + 1), \
                mock.patch.object(voz, "falar") as f:
            with self.assertRaises(PermissionError):
                voz.preparar()
            voz.residente(self.rel.agora, self.rel.dormir)
        f.assert_not_called()

    def test_pasta_de_estado_respeita_argos_pasta(self):
        r = subprocess.run([sys.executable, "-c",
                            "import sys; sys.path.insert(0, sys.argv[1]); import voz; print(voz.PASTA)",
                            ARGOS_DIR], capture_output=True, text=True,
                           env={**os.environ, "ARGOS_PASTA": self.tmp})
        self.assertEqual(r.stdout.strip(), self.tmp)


class TestTranscricao(Base):
    def gravar_t(self, linhas):
        arq = os.path.join(self.tmp, "t.jsonl")
        with open(arq, "w", encoding="utf-8") as f:
            for x in linhas:
                f.write(json.dumps(x) + "\n")
        return arq

    def assistente(self, t):
        return {"type": "assistant", "message": {"content": [{"type": "text", "text": t}]}}

    def test_prefere_last_assistant_message(self):
        self.assertEqual(voz.ler_resposta({"last_assistant_message": "oi"}), "oi")

    def test_8_le_so_o_fim_com_deque_400(self):
        linhas = [self.assistente("antiga")] + [{"type": "user"}] * 500
        linhas.append(self.assistente("recente"))
        arq = self.gravar_t(linhas)
        espia = mock.Mock(wraps=collections.deque)
        with mock.patch.object(voz.collections, "deque", espia):
            self.assertEqual(voz.ler_resposta({"transcript_path": arq}), "recente")
        espia.assert_called_once()
        self.assertEqual(espia.call_args.kwargs["maxlen"], 400)

    def test_8_fora_das_400_linhas_nao_e_lida(self):
        arq = self.gravar_t([self.assistente("antiga")] + [{"type": "user"}] * 500)
        self.assertEqual(voz.ler_resposta({"transcript_path": arq}), "")


class TestExecutaveis(Base):
    def falso(self, pasta):
        os.makedirs(pasta, exist_ok=True)
        nome = "ffplay.exe" if os.name == "nt" else "ffplay"
        c = os.path.join(pasta, nome)
        with open(c, "w"):
            pass
        os.chmod(c, 0o755)
        return c

    def test_3_ffplay_ignora_pasta_atual_e_path_relativo(self):
        self.falso(os.path.join(self.tmp, "aqui"))
        antes = os.getcwd()
        os.chdir(os.path.join(self.tmp, "aqui"))
        try:
            with mock.patch.dict(os.environ, {"PATH": os.pathsep.join(["", ".", "aqui"]),
                                              "LOCALAPPDATA": ""}):
                self.assertIsNone(voz.achar_ffplay())
        finally:
            os.chdir(antes)

    def test_3_ffplay_em_path_absoluto(self):
        c = self.falso(os.path.join(self.tmp, "bin"))
        with mock.patch.dict(os.environ, {"PATH": os.path.join(self.tmp, "bin"), "LOCALAPPDATA": ""}):
            self.assertEqual(voz.achar_ffplay(), c)

    def test_3_ffplay_no_winget(self):
        pasta = os.path.join(self.tmp, "L", "Microsoft", "WinGet", "Packages", "p", "v", "bin")
        os.makedirs(pasta)
        c = os.path.join(pasta, "ffplay.exe")
        with open(c, "w"):
            pass
        with mock.patch.dict(os.environ, {"PATH": "", "LOCALAPPDATA": os.path.join(self.tmp, "L")}):
            self.assertEqual(voz.achar_ffplay(), c)

    def test_3_main_faz_chdir_para_a_pasta_do_argos(self):
        self.escrever("../argos/desligado")
        antes = os.getcwd()
        try:
            voz.main(["voz.py"])
            self.assertEqual(os.path.realpath(os.getcwd()), os.path.realpath(self.tmp))
        finally:
            os.chdir(antes)

    def test_olho_sobe_com_python_absoluto_sem_console(self):
        self.escrever("../argos/olho.py")
        with mock.patch.object(voz.subprocess, "Popen") as p:
            subir_olho_real()
        args, k = p.call_args
        self.assertTrue(os.path.isabs(args[0][0]))
        self.assertEqual(args[0][1], os.path.join(self.aqui, "olho.py"))
        if os.name == "nt":
            self.assertTrue(k["creationflags"] & 0x08000000)  # CREATE_NO_WINDOW
        else:
            self.assertTrue(k["start_new_session"])

    def test_olho_ausente_nao_sobe_nada(self):
        with mock.patch.object(voz.subprocess, "Popen") as p:
            subir_olho_real()
        p.assert_not_called()


class TestTrava(Base):
    CHILD = ("import sys; sys.path.insert(0, sys.argv[1]); import voz; voz.preparar();"
             "f = voz.pegar_trava(); print('ok' if f else 'no', flush=True); sys.stdin.readline()")

    def filho(self):
        p = Popen_real([sys.executable, "-c", self.CHILD, ARGOS_DIR], stdin=subprocess.PIPE,
                       stdout=subprocess.PIPE, text=True,
                       env={**os.environ, "ARGOS_PASTA": voz.PASTA})
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.stdin.close)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        return p

    def test_2_processos_so_um_segura_a_trava(self):
        a = self.filho()
        self.assertEqual(a.stdout.readline().strip(), "ok")
        self.assertTrue(voz.residente_vivo())
        self.assertIsNone(voz.pegar_trava())
        b = self.filho()
        self.assertEqual(b.stdout.readline().strip(), "no")
        a.stdin.write("\n")
        a.stdin.flush()
        a.wait(timeout=20)  # o SO solta a trava quando o processo morre
        self.assertFalse(voz.residente_vivo())

    def test_residente_vivo_solta_a_trava_em_seguida(self):
        self.assertFalse(voz.residente_vivo())
        f = voz.pegar_trava()
        self.assertIsNotNone(f)
        self.assertTrue(voz.residente_vivo())
        voz.soltar_trava(f)
        self.assertFalse(voz.residente_vivo())

    def test_gancho_nao_duplica_residente_vivo(self):
        f = voz.pegar_trava()
        with mock.patch.object(voz, "lancar_residente") as l:
            voz.garantir_residente()
        voz.soltar_trava(f)
        l.assert_not_called()

    def test_gancho_sobe_residente_quando_ausente(self):
        with mock.patch.object(voz, "lancar_residente") as l:
            voz.garantir_residente()
        l.assert_called_once_with()

    def test_segundo_residente_sai_sem_falar(self):
        f = voz.pegar_trava()
        voz.enfileirar("x")
        with mock.patch.object(voz, "falar") as fala:
            voz.residente(self.rel.agora, self.rel.dormir)
        voz.soltar_trava(f)
        fala.assert_not_called()
        self.assertEqual(len(self.fila()), 1)


class TestResidente(Base):
    def rodar(self, falar=None, dormir=None):
        modos, real = [], voz.marcar
        with mock.patch.object(voz, "lancar_residente") as self.lancou, \
                mock.patch.object(voz, "marcar", lambda m: (modos.append(m), real(m))[1]), \
                mock.patch.object(voz, "falar", falar or (lambda *a: "ok")):
            voz.residente(self.rel.agora, dormir or self.rel.dormir)
        return modos

    def comando(self, acao, em):
        voz.gravar_atomico(voz.caminho("comando.json"), json.dumps({"acao": acao, "em": em}))

    def dormir_com(self, passo, acao):
        """dormir simulado que roda acao() no passo numero `passo`."""
        n = {"v": 0}

        def dormir(s):
            self.rel.dormir(s)
            n["v"] += 1
            if n["v"] == passo:
                acao()
        dormir.n = n
        return dormir

    def test_2_encerrar_nao_limpa_a_fila_e_sobe_outro(self):
        arq = voz.enfileirar("chegou tarde")
        with mock.patch.object(voz, "lancar_residente") as l:
            voz.encerrar()
        self.assertTrue(os.path.exists(arq))
        l.assert_called_once_with()

    def test_2_fila_vazia_nao_sobe_outro(self):
        with mock.patch.object(voz, "lancar_residente") as l:
            voz.encerrar()
        l.assert_not_called()

    def test_2_saida_normal_solta_trava_e_confere_fila(self):
        self.ocioso_antigo()
        real = voz.soltar_trava

        def soltar(f):
            real(f)
            voz.enfileirar("chegou na hora de sair")
        with mock.patch.object(voz, "soltar_trava", soltar):
            self.rodar()
        self.assertFalse(voz.residente_vivo())
        self.assertEqual(len(self.fila()), 1)
        self.lancou.assert_called_once()

    def test_ocioso_sai_10_minutos_depois_do_ultimo_gancho(self):
        self.escrever("ultimo_gancho")
        os.utime(voz.caminho("ultimo_gancho"), (self.rel.t - 100,) * 2)
        self.rodar()
        self.assertGreaterEqual(self.rel.t - INICIO, 500)  # 600 s menos os 100 ja passados
        self.assertLess(self.rel.t - INICIO, 501)
        self.assertFalse(voz.residente_vivo())

    def test_minutos_ocioso_vem_da_config(self):
        with open(os.path.join(self.aqui, "config.json"), "w") as f:
            json.dump({"minutos_ocioso": 1}, f)
        self.escrever("ultimo_gancho")
        os.utime(voz.caminho("ultimo_gancho"), (self.rel.t,) * 2)
        self.rodar()
        self.assertGreaterEqual(self.rel.t - INICIO, 60)
        self.assertLess(self.rel.t - INICIO, 61)

    def test_ocioso_nao_sai_pausado(self):
        self.ocioso_antigo()
        self.escrever("estado.json", dados=json.dumps({"modo": "pausado", "desde": self.rel.t}))
        dormir = self.dormir_com(500, lambda: self.escrever("../argos/desligado"))
        self.rodar(dormir=dormir)
        self.assertEqual(dormir.n["v"], 500)  # so o desligado o tirou do laco

    def test_fala_a_fila_em_ordem_e_marca_estados(self):
        falados = []
        voz.enfileirar("primeiro")
        voz.enfileirar("segundo")
        self.ocioso_antigo()
        modos = self.rodar(falar=lambda t, c, d: falados.append(t) or "ok")
        self.assertEqual(falados, ["primeiro", "segundo"])
        self.assertEqual(modos, ["falando", "falando", "dormindo"])
        self.assertEqual(self.fila(), [])

    def test_5_pausar_segura_o_item_e_retomar_repete_a_fala(self):
        falados, vistos = [], []

        def falar(t, cmds, d):
            falados.append(t)
            if falados == ["um"]:
                self.comando("pausar", self.rel.t + 1)
                self.assertEqual(cmds.ler(), "pausar")
                return "pausar"
            return "ok"

        def retomar():
            vistos.append((json.loads(self.ler("estado.json"))["modo"], len(self.fila()), list(falados)))
            self.comando("retomar", self.rel.t + 1)
        voz.enfileirar("um")
        voz.enfileirar("dois")
        self.ocioso_antigo()
        modos = self.rodar(falar=falar, dormir=self.dormir_com(3, retomar))
        self.assertEqual(vistos, [("pausado", 2, ["um"])])  # nada saiu da fila, nada falado
        self.assertEqual(falados, ["um", "um", "dois"])    # "um" repetido do comeco
        self.assertEqual(modos[modos.index("pausado") + 1], "falando")
        self.assertEqual(modos[-1], "dormindo")
        self.assertEqual(self.fila(), [])

    def test_retomar_sem_fila_volta_para_dormindo(self):
        self.ocioso_antigo()
        self.comando("pausar", self.rel.t + 1)
        modos = self.rodar(dormir=self.dormir_com(
            2, lambda: self.comando("retomar", self.rel.t + 1)))
        self.assertEqual(modos[:2], ["pausado", "dormindo"])

    def test_5_pausa_sobrevive_a_residente_novo(self):
        self.escrever("estado.json", dados=json.dumps({"modo": "pausado", "desde": self.rel.t}))
        voz.enfileirar("nao pode falar")
        falou = []
        dormir = self.dormir_com(20, lambda: self.escrever("../argos/desligado"))
        self.rodar(falar=lambda *a: falou.append(1) or "ok", dormir=dormir)
        self.assertEqual(falou, [])
        self.assertEqual(json.loads(self.ler("estado.json"))["modo"], "pausado")

    def test_5_ganchos_nao_apagam_a_pausa(self):
        self.escrever("estado.json", dados=json.dumps({"modo": "pausado", "desde": self.rel.t}))
        voz.marcar_gancho("trabalhando")
        voz.marcar_gancho("dormindo")
        self.assertEqual(json.loads(self.ler("estado.json"))["modo"], "pausado")

    def test_6_calar_durante_a_fala_limpa_a_fila_sem_desligar(self):
        falados = []

        def falar(t, cmds, d):
            falados.append(t)
            self.comando("calar", self.rel.t + 1)
            self.assertEqual(cmds.ler(), "calar")
            return "calar"
        for t in ("um", "dois", "tres"):
            voz.enfileirar(t)
        self.ocioso_antigo()
        modos = self.rodar(falar=falar)
        self.assertEqual(falados, ["um"])
        self.assertEqual(self.fila(), [])
        self.assertNotIn("pausado", modos)
        self.assertFalse(os.path.exists(os.path.join(self.aqui, "desligado")))

    def test_6_calar_entre_duas_falas_tambem_vale(self):
        for t in ("um", "dois"):
            voz.enfileirar(t)
        self.ocioso_antigo()
        self.comando("calar", self.rel.t + 1)
        falou = []
        self.rodar(falar=lambda *a: falou.append(1) or "ok")
        self.assertEqual(falou, [])
        self.assertEqual(self.fila(), [])

    def test_desligado_residente_sai_e_limpa_a_fila(self):
        voz.enfileirar("x")
        self.escrever("../argos/desligado")
        with mock.patch.object(voz, "falar") as f:
            voz.residente(self.rel.agora, self.rel.dormir)
        f.assert_not_called()
        self.assertEqual(self.fila(), [])

    def test_7_inicio_limpa_tmp_antigo_e_mp3_velho(self):
        velho, mp3 = voz.caminho("velho.tmp"), voz.caminho("fala1.mp3")
        self.escrever("velho.tmp")
        self.escrever("fala1.mp3")
        os.utime(velho, (self.rel.t - 500,) * 2)
        self.ocioso_antigo()
        with mock.patch.object(voz.time, "time", self.rel.agora):
            self.rodar()
        self.assertFalse(os.path.exists(velho))
        self.assertFalse(os.path.exists(mp3))

    def test_1_item_que_nao_sai_da_fila_nao_fala_em_laco(self):
        voz.enfileirar("x")
        self.ocioso_antigo()
        falados = []
        real = os.remove

        def remove(p, *a):
            if str(p).endswith(".txt"):
                raise PermissionError(13, "preso", p)
            return real(p, *a)
        with mock.patch.object(voz.os, "remove", remove):
            self.rodar(falar=lambda t, c, d: falados.append(t) or "ok")
        self.assertEqual(falados, ["x", "x", "x"])  # na 3a, deixa de lado
        self.assertIn("fila-deixada", self.log())
        self.lancou.assert_not_called()  # e nao sobe outro residente por causa dele

    def test_2_trava_tenta_3_vezes_antes_de_desistir(self):
        esperas = []
        with mock.patch.object(voz, "pegar_trava", return_value=None) as t, \
                mock.patch.object(voz, "falar") as f:
            voz.residente(self.rel.agora, esperas.append)
        self.assertEqual(t.call_count, 3)
        self.assertEqual(esperas, [0.05, 0.05])
        f.assert_not_called()

    def test_2_trava_pega_na_segunda_tentativa(self):
        self.ocioso_antigo()
        real = voz.pegar_trava
        respostas = [None]

        def pegar():
            return respostas.pop() if respostas else real()
        with mock.patch.object(voz, "pegar_trava", pegar):
            self.rodar()
        self.assertEqual(self.olho.call_count, 1)  # o residente entrou e rodou

    def test_3_pausa_esquecida_expira_descarta_fila_e_volta_a_dormir(self):
        self.escrever("estado.json", dados=json.dumps({"modo": "pausado", "desde": self.rel.t - 3 * 3600}))
        voz.enfileirar("velho")
        self.ocioso_antigo()
        falou = []
        modos = self.rodar(falar=lambda *a: falou.append(1) or "ok")
        self.assertEqual(falou, [])
        self.assertEqual(self.fila(), [])
        self.assertEqual(modos[0], "dormindo")
        self.assertEqual(json.loads(self.ler("estado.json"))["modo"], "dormindo")
        self.assertIn("pausa TimeoutError", self.log())
        self.assertFalse(voz.residente_vivo())  # saiu pela ociosidade normal

    def test_3_pausa_recente_nao_expira(self):
        self.escrever("estado.json", dados=json.dumps({"modo": "pausado", "desde": self.rel.t - 3600}))
        voz.enfileirar("fica")
        self.ocioso_antigo()
        dormir = self.dormir_com(100, lambda: self.escrever("../argos/desligado"))
        self.rodar(dormir=dormir)
        self.assertEqual(self.log(), "")
        self.assertEqual(json.loads(self.ler("estado.json"))["modo"], "pausado")

    def test_3_pausa_por_comando_tambem_expira(self):
        self.ocioso_antigo()
        self.comando("pausar", self.rel.t + 1)
        voz.enfileirar("x")
        self.rodar()
        self.assertEqual(self.fila(), [])
        self.assertIn("pausa TimeoutError", self.log())
        self.assertGreater(self.rel.t - INICIO, 2 * 3600)

    def test_residente_garante_o_olho(self):
        self.ocioso_antigo()
        self.rodar()
        self.olho.assert_called_once_with()


class TestFala(Base):
    def preparar_fala(self, sintese=mp3_vazio):
        self.chamadas = []
        self.cmds = voz.Comandos(self.rel.agora)
        for p in (mock.patch.object(voz, "achar_ffplay", return_value="/abs/ffplay"),
                  mock.patch.object(voz, "sintetizar", sintese)):
            p.start()
            self.addCleanup(p.stop)

    def popen_falso(self, args, **k):
        self.chamadas.append(args)
        self.existia = os.path.exists(args[-1])
        return mock.Mock(poll=mock.Mock(return_value=0))

    def processo_real(self, args, **k):
        self.proc = mock.Mock(wraps=Popen_real(PROCESSO_LENTO))
        self.addCleanup(self.proc._mock_wraps.wait)
        self.addCleanup(self.proc._mock_wraps.kill)
        return self.proc

    def mp3_sobrando(self):
        return [n for n in os.listdir(voz.PASTA) if n.endswith(".mp3")]

    def test_11_audio_chega_ao_tocador(self):
        def sintese(texto, destino, cfg):
            self.assertEqual(texto, "ola mundo")
            mp3_vazio(texto, destino, cfg)
        self.preparar_fala(sintese)
        with mock.patch.object(voz.subprocess, "Popen", self.popen_falso):
            r = voz.falar("ola mundo", self.cmds, self.rel.dormir)
        self.assertEqual(r, "ok")
        self.assertEqual(len(self.chamadas), 1)
        self.assertEqual(self.chamadas[0][0], "/abs/ffplay")
        self.assertIn("-autoexit", self.chamadas[0])
        self.assertTrue(self.existia, "o mp3 tinha de existir quando o tocador abriu")
        self.assertFalse(os.path.exists(self.chamadas[0][-1]))  # limpo depois

    def test_6_erro_na_sintese_vai_para_o_log(self):
        def sintese(*a):
            raise RuntimeError("rede caiu")
        self.preparar_fala(sintese)
        with mock.patch.object(voz.subprocess, "Popen", self.popen_falso):
            voz.falar("texto secreto", self.cmds, self.rel.dormir)
        self.assertEqual(self.chamadas, [])
        self.assertIn("sintese RuntimeError", self.log())
        self.assertNotIn("texto secreto", self.log())

    def test_6_sem_ffplay_vai_para_o_log(self):
        with mock.patch.object(voz, "achar_ffplay", return_value=None), \
                mock.patch.object(voz, "sintetizar") as s:
            voz.falar("x", voz.Comandos(self.rel.agora), self.rel.dormir)
        s.assert_not_called()
        self.assertIn("ffplay FileNotFoundError", self.log())

    def test_6_tocador_que_nao_abre_vai_para_o_log(self):
        self.preparar_fala()
        with mock.patch.object(voz.subprocess, "Popen", side_effect=OSError(2, "x")):
            voz.falar("x", self.cmds, self.rel.dormir)
        self.assertIn("tocador", self.log())
        self.assertEqual(self.mp3_sobrando(), [])

    def test_7_sintese_estoura_o_prazo_e_vai_para_o_log(self):
        import asyncio

        class Lenta:
            def __init__(self, *a, **k):
                pass

            async def save(self, destino):
                await asyncio.sleep(10)
        self.cmds = voz.Comandos(self.rel.agora)
        with mock.patch.dict(sys.modules, {"edge_tts": types.SimpleNamespace(Communicate=Lenta)}), \
                mock.patch.object(voz, "LIMITE_SINTESE", 0.2), \
                mock.patch.object(voz, "achar_ffplay", return_value="/abs/ffplay"):
            t0 = time.monotonic()
            self.assertEqual(voz.falar("x", self.cmds, self.rel.dormir), "ok")
        self.assertLess(time.monotonic() - t0, 5)
        self.assertIn("sintese TimeoutError", self.log())

    def test_7_tocador_estoura_o_prazo_kill_wait_e_log(self):
        self.preparar_fala()
        with mock.patch.object(voz.subprocess, "Popen", self.processo_real), \
                mock.patch.object(voz, "prazo", return_value=0.5):
            self.assertEqual(voz.falar("x", self.cmds, lambda s: time.sleep(0.05)), "ok")
        self.proc.kill.assert_called_once()
        self.proc.wait.assert_called()
        self.assertIsNotNone(self.proc._mock_wraps.returncode)  # morreu e foi esperado
        self.assertIn("tocador TimeoutError", self.log())
        self.assertEqual(self.mp3_sobrando(), [])

    def test_pausar_para_o_processo_de_verdade_e_espera(self):
        self.preparar_fala()
        self.escrever("comando.json", dados=json.dumps({"acao": "pausar", "em": self.rel.t + 1}))
        with mock.patch.object(voz.subprocess, "Popen", self.processo_real):
            r = voz.falar("x", self.cmds, lambda s: time.sleep(0.05))
        self.assertEqual(r, "pausar")
        self.proc.terminate.assert_called_once()
        self.proc.wait.assert_called()
        self.assertIsNotNone(self.proc._mock_wraps.returncode)
        self.assertEqual(self.mp3_sobrando(), [])

    def test_calar_interrompe_o_tocador(self):
        self.preparar_fala()
        proc = mock.Mock(poll=mock.Mock(return_value=None))
        self.escrever("comando.json", dados=json.dumps({"acao": "calar", "em": self.rel.t + 5}))
        with mock.patch.object(voz.subprocess, "Popen", return_value=proc):
            self.assertEqual(voz.falar("x", self.cmds, self.rel.dormir), "calar")
        proc.terminate.assert_called_once()
        proc.wait.assert_called()

    def test_4_sem_ffplay_grava_aviso_sem_som(self):
        self.marcar_falando()
        with mock.patch.object(voz, "achar_ffplay", return_value=None):
            voz.falar("x", voz.Comandos(self.rel.agora), self.rel.dormir)
        d = json.loads(self.ler("estado.json"))
        self.assertEqual((d["modo"], d["aviso"]), ("falando", "sem_som"))
        self.assertIsInstance(d["aviso_desde"], float)

    def test_4_sintese_falha_grava_aviso_sem_voz(self):
        def sintese(*a):
            raise RuntimeError("rede")
        self.preparar_fala(sintese)
        self.marcar_falando()
        voz.falar("x", self.cmds, self.rel.dormir)
        self.assertEqual(json.loads(self.ler("estado.json"))["aviso"], "sem_voz")

    def test_4_aviso_sobrevive_a_marca_seguinte_so_por_60s(self):
        voz.marcar("falando", "sem_som")
        voz.marcar("dormindo")
        self.assertEqual(json.loads(self.ler("estado.json"))["aviso"], "sem_som")
        d = json.loads(self.ler("estado.json"))
        d["aviso_desde"] = time.time() - 61
        self.escrever("estado.json", dados=json.dumps(d))
        voz.marcar("falando")
        self.assertNotIn("aviso", json.loads(self.ler("estado.json")))

    def marcar_falando(self):
        voz.marcar("falando")

    def test_6_workflow_tem_timeout(self):
        wf = os.path.join(os.path.dirname(ARGOS_DIR), ".github", "workflows", "testes.yml")
        self.assertIn("timeout-minutes: 10", ler_arq(wf))

    def test_sintese_usa_a_voz_da_config(self):
        com = mock.Mock()
        fake = types.SimpleNamespace(Communicate=mock.Mock(return_value=com))
        com.save = mock.AsyncMock()
        with mock.patch.dict(sys.modules, {"edge_tts": fake}):
            voz.sintetizar("oi", "x.mp3", {"voz": "v1", "velocidade": 10, "volume": -5})
        fake.Communicate.assert_called_once_with("oi", "v1", rate="+10%", volume="-5%")
        com.save.assert_awaited_once_with("x.mp3")


class TestGanchos(Base):
    def rodar(self, argv, stdin=b""):
        falso = types.SimpleNamespace(buffer=io.BytesIO(stdin))
        with mock.patch.object(voz.sys, "stdin", falso), \
                mock.patch.object(voz, "lancar_residente") as l:
            antes = os.getcwd()
            try:
                voz.main(argv)
            finally:
                os.chdir(antes)
        return l

    def test_stop_enfileira_texto_limpo_e_marca_dormindo(self):
        corpo = json.dumps({"last_assistant_message": "Feito **ok** https://a.b"}).encode()
        l = self.rodar(["voz.py"], corpo)
        self.assertEqual([self.ler("fila", n) for n in self.fila()], ["Feito ok"])
        self.assertEqual(json.loads(self.ler("estado.json"))["modo"], "dormindo")
        l.assert_called_once()

    def test_13_stdin_com_acento_e_byte_invalido_nao_perde_a_resposta(self):
        corpo = b'{"last_assistant_message": "Ol\xc3\xa1 a\xc3\xa7\xc3\xa3o \xff fim"}'
        self.rodar(["voz.py"], corpo)
        texto = [self.ler("fila", n) for n in self.fila()]
        self.assertEqual(len(texto), 1)
        self.assertIn("Olá ação", texto[0])
        self.assertIn("fim", texto[0])

    def test_trabalhando_marca_estado_e_toca_ultimo_gancho(self):
        self.rodar(["voz.py", "trabalhando"])
        self.assertEqual(json.loads(self.ler("estado.json"))["modo"], "trabalhando")
        self.assertTrue(os.path.exists(voz.caminho("ultimo_gancho")))

    def test_gancho_renova_o_ultimo_gancho(self):
        self.ocioso_antigo()
        antigo = os.path.getmtime(voz.caminho("ultimo_gancho"))
        self.rodar(["voz.py", "trabalhando"])
        self.assertGreater(os.path.getmtime(voz.caminho("ultimo_gancho")), antigo + 1000)

    def test_stdin_invalido_nao_derruba(self):
        self.assertEqual(self.rodar(["voz.py"], b"{nao json").call_count, 1)

    def test_desligado_ganchos_nao_fazem_nada(self):
        self.escrever("../argos/desligado")
        l = self.rodar(["voz.py"], json.dumps({"last_assistant_message": "oi"}).encode())
        self.rodar(["voz.py", "trabalhando"])
        self.assertEqual(self.fila(), [])
        self.assertFalse(os.path.exists(voz.caminho("estado.json")))
        self.assertFalse(os.path.exists(voz.caminho("ultimo_gancho")))
        l.assert_not_called()

    def test_5_falha_de_gravacao_nao_derruba_o_gancho(self):
        with mock.patch.object(voz.os, "replace", side_effect=OSError(5, "x")):
            self.assertEqual(self.rodar(["voz.py", "trabalhando"]).call_count, 1)


if __name__ == "__main__":
    unittest.main()
