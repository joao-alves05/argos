import colorsys
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import ImageChops  # noqa: E402

from argos import desenho, olho  # noqa: E402


def _bytes(img):
    return img.convert("RGBA").tobytes()


class TestDesenho(unittest.TestCase):
    def test_tamanho_certo(self):
        for modo in desenho.MODOS:
            for lado in (40, 120, 240):
                self.assertEqual(desenho.desenhar(modo, lado, 3).size, (lado, lado))
            self.assertEqual(desenho.desenhar_mini(modo).size, (40, 40))

    def test_estados_diferentes(self):
        imgs = {m: _bytes(desenho.desenhar(m, 120, 5)) for m in desenho.MODOS}
        minis = {m: _bytes(desenho.desenhar_mini(m, 40, 5)) for m in desenho.MODOS}
        for grupo in (imgs, minis):
            self.assertEqual(len(set(grupo.values())), 4)

    def test_falando_muda_de_quadro(self):
        a = _bytes(desenho.desenhar("falando", 120, 0))
        b = _bytes(desenho.desenhar("falando", 120, 10))
        self.assertNotEqual(a, b)
        self.assertNotEqual(_bytes(desenho.desenhar_mini("falando", 40, 0)),
                            _bytes(desenho.desenhar_mini("falando", 40, 5)))

    def test_aviso_muda_a_imagem_e_nao_e_laranja(self):
        import colorsys
        for modo in desenho.MODOS:
            self.assertNotEqual(_bytes(desenho.desenhar(modo, 120, 3)),
                                _bytes(desenho.desenhar(modo, 120, 3, aviso=True)))
            self.assertNotEqual(_bytes(desenho.desenhar_mini(modo, 40, 3)),
                                _bytes(desenho.desenhar_mini(modo, 40, 3, aviso=True)))
        img = desenho.desenhar("falando", 160, 3, aviso=True)
        self.assertEqual(img.size, (160, 160))
        for r, g, b, a in img.getdata():
            if a:
                h, s, _ = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
                self.assertFalse(15 <= h * 360 <= 45 and s > 0.5)

    def test_dormindo_parado(self):
        self.assertEqual(_bytes(desenho.desenhar("dormindo", 120, 0)),
                         _bytes(desenho.desenhar("dormindo", 120, 7)))

    def test_fundo_transparente(self):
        img = desenho.desenhar("dormindo", 120, 0)
        self.assertEqual(img.getpixel((0, 0))[3], 0)

    def test_nenhum_pixel_laranja(self):
        for modo in desenho.MODOS:
            for q in (0, 7, 23, 41):
                for img in (desenho.desenhar(modo, 160, q), desenho.desenhar_mini(modo, 40, q)):
                    for r, g, b, a in img.convert("RGBA").getdata():
                        if a == 0:
                            continue
                        h, s, _ = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
                        self.assertFalse(15 <= h * 360 <= 45 and s > 0.5, (modo, q, (r, g, b)))


class TestOlho(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.mkdtemp()

    def test_estado_invalido_vira_dormindo(self):
        self.assertEqual(olho.ler_modo(self.pasta), "dormindo")
        caminho = os.path.join(self.pasta, "estado.json")
        for lixo in ("{", "[]", '{"modo": "xis"}'):
            with open(caminho, "w") as f:
                f.write(lixo)
            self.assertEqual(olho.ler_modo(self.pasta), "dormindo")
        with open(caminho, "w") as f:
            f.write('{"modo": "falando", "desde": %r}' % time.time())
        self.assertEqual(olho.ler_modo(self.pasta, vivo=lambda: False), "falando")

    def test_posicao_atomica(self):
        olho.salvar_posicao(10, 20, True, self.pasta)
        self.assertEqual(olho.carregar_posicao(self.pasta), (10, 20, True))
        self.assertEqual([n for n in os.listdir(self.pasta) if n.endswith(".tmp")], [])

    def test_comando(self):
        olho.gravar_comando("calar", self.pasta)
        import json
        with open(os.path.join(self.pasta, "comando.json")) as f:
            d = json.load(f)
        self.assertEqual(d["acao"], "calar")
        self.assertIn("em", d)

    def test_erro_log_sem_caminho_nem_texto(self):
        exc = OSError(13, "segredo na mensagem")
        olho.registrar_erro("teste", exc, os.path.join("C:\\", "pasta", "x.json"), self.pasta)
        with open(os.path.join(self.pasta, "erro.log")) as f:
            texto = f.read()
        self.assertIn("x.json", texto)
        self.assertIn("errno=13", texto)
        self.assertNotIn("segredo", texto)
        self.assertNotIn("pasta", texto)

    def test_erro_log_rotaciona(self):
        log = os.path.join(self.pasta, "erro.log")
        with open(log, "w") as f:
            f.write("x" * (olho.MAX_LOG + 10))
        olho.registrar_erro("teste", ValueError("a"), pasta=self.pasta)
        self.assertTrue(os.path.exists(log + ".1"))
        self.assertLess(os.path.getsize(log), 1000)

    def _estado(self, modo, desde):
        with open(os.path.join(self.pasta, "estado.json"), "w") as f:
            f.write('{"modo": "%s", "desde": %r}' % (modo, desde))

    def test_estado_preso_vira_dormindo(self):
        agora = 10000.0
        for modo in ("falando", "trabalhando"):
            self._estado(modo, agora - 300)
            self.assertEqual(olho.ler_modo(self.pasta, lambda: agora, lambda: False), "dormindo")
            # residente vivo: o estado velho vale
            self.assertEqual(olho.ler_modo(self.pasta, lambda: agora, lambda: True), modo)
            # estado recente sem residente: ainda vale
            self._estado(modo, agora - 30)
            self.assertEqual(olho.ler_modo(self.pasta, lambda: agora, lambda: False), modo)
        self._estado("pausado", agora - 3000)
        self.assertEqual(olho.ler_modo(self.pasta, lambda: agora, lambda: False), "pausado")

    def test_residente_vivo_pela_trava(self):
        with mock.patch.dict(sys.modules, {"argos.voz": None}):
            self.assertFalse(olho._residente_vivo_agora(self.pasta))
            f = olho._trava_sistema(os.path.join(self.pasta, "residente.lock"))
            self.assertIsNotNone(f)
            try:
                self.assertTrue(olho._residente_vivo_agora(self.pasta))
            finally:
                f.close()
            self.assertFalse(olho._residente_vivo_agora(self.pasta))

    def test_instancia_unica_dois_processos(self):
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        env = dict(os.environ, ARGOS_PASTA=self.pasta)
        cod = ("import sys,time;sys.path.insert(0,%r);from argos import olho;"
               "f=olho._trava_sistema(%r);print('PEGOU' if f else 'NEGADO',flush=True);"
               "time.sleep(float(sys.argv[1]))") % (raiz, os.path.join(self.pasta, "olho.lock"))
        p1 = subprocess.Popen([sys.executable, "-c", cod, "5"], stdout=subprocess.PIPE, env=env, text=True)
        try:
            self.assertEqual(p1.stdout.readline().strip(), "PEGOU")
            p2 = subprocess.run([sys.executable, "-c", cod, "0"], capture_output=True, text=True,
                                env=env, timeout=30)
            self.assertEqual(p2.stdout.strip(), "NEGADO")
        finally:
            p1.kill()
            p1.wait()
            p1.stdout.close()
        # morreu o dono: a trava volta
        p3 = subprocess.run([sys.executable, "-c", cod, "0"], capture_output=True, text=True,
                            env=env, timeout=30)
        self.assertEqual(p3.stdout.strip(), "PEGOU")

    def test_main_segundo_olho_sai_calado(self):
        f = olho._trava_sistema(os.path.join(self.pasta, "olho.lock"))
        self.addCleanup(f.close)
        with mock.patch.dict(os.environ, {"ARGOS_PASTA": self.pasta}), \
                mock.patch.object(olho, "Olho") as o, mock.patch.object(olho, "avisar") as av:
            olho.main()
        o.assert_not_called()
        av.assert_not_called()

    def test_sem_pillow_avisa_e_registra(self):
        avisos = []
        with mock.patch.dict(os.environ, {"ARGOS_PASTA": self.pasta}), \
                mock.patch.dict(sys.modules, {"PIL": None, "PIL.Image": None, "PIL.ImageTk": None}), \
                mock.patch.object(olho, "avisar", avisos.append), mock.patch.object(olho, "Olho") as o:
            olho.main()
        o.assert_not_called()
        self.assertEqual(len(avisos), 1)
        self.assertIn("Pillow", avisos[0])
        with open(os.path.join(self.pasta, "erro.log")) as f:
            self.assertIn("olho.pillow", f.read())

    def test_aviso_vale_60s(self):
        agora = 5000.0
        caminho = os.path.join(self.pasta, "estado.json")

        def grava(d):
            with open(caminho, "w") as f:
                json.dump(d, f)
        grava({"modo": "dormindo", "desde": agora, "aviso": "sem_som", "aviso_desde": agora - 30})
        self.assertEqual(olho.ler_estado(self.pasta, lambda: agora), ("dormindo", "sem_som"))
        grava({"modo": "dormindo", "desde": agora, "aviso": "sem_voz", "aviso_desde": agora - 61})
        self.assertEqual(olho.ler_estado(self.pasta, lambda: agora), ("dormindo", None))
        grava({"modo": "dormindo", "desde": agora, "aviso": "sem_som"})  # sem data
        self.assertEqual(olho.ler_estado(self.pasta, lambda: agora)[1], None)
        grava({"modo": "dormindo", "desde": agora, "aviso": "<b>x</b>", "aviso_desde": agora})
        self.assertEqual(olho.ler_estado(self.pasta, lambda: agora)[1], None)
        self.assertIn("Sem som", olho.AVISOS["sem_som"])

    def test_residente_vivo_em_cache_5s(self):
        olho._cache_vivo.clear()
        relogio = [100.0]
        with mock.patch.object(olho, "_residente_vivo_agora", side_effect=[True, False]) as m:
            self.assertTrue(olho.residente_vivo(self.pasta, lambda: relogio[0]))
            relogio[0] += 4.9
            self.assertTrue(olho.residente_vivo(self.pasta, lambda: relogio[0]))
            self.assertEqual(m.call_count, 1)
            relogio[0] += 0.2
            self.assertFalse(olho.residente_vivo(self.pasta, lambda: relogio[0]))
            self.assertEqual(m.call_count, 2)

    def test_erro_da_trava_vai_para_o_log(self):
        with mock.patch.dict(os.environ, {"ARGOS_PASTA": self.pasta}), \
                mock.patch.dict(sys.modules, {"argos.voz": None}), \
                mock.patch.object(olho, "_trava_sistema", side_effect=OSError(5, "x")):
            self.assertTrue(olho._residente_vivo_agora(self.pasta))
        with open(os.path.join(self.pasta, "erro.log")) as f:
            self.assertIn("trava_residente", f.read())

    def test_pasta_preparada_por_voz(self):
        from argos import voz
        nova = os.path.join(self.pasta, "sub")
        with mock.patch.dict(os.environ, {"ARGOS_PASTA": nova}), \
                mock.patch.object(voz, "PASTA", nova), \
                mock.patch.object(voz, "preparar") as prep:
            self.assertEqual(olho.pasta_estado(), nova)
        prep.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
