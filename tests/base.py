import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "argos"))
sys.path.insert(0, RAIZ)

import voz  # noqa: E402

ARGOS_DIR = os.path.join(RAIZ, "argos")
subir_olho_real = voz.subir_olho


INICIO = 1000000.0


class Relogio:
    def __init__(self):
        self.t = INICIO

    def agora(self):
        return self.t

    def dormir(self, s):
        self.t += s


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.aqui = os.path.join(self.tmp, "argos")
        os.makedirs(self.aqui)
        for nome, valor in (("PASTA", os.path.join(self.tmp, "estado")), ("AQUI", self.aqui)):
            p = mock.patch.object(voz, nome, valor)
            p.start()
            self.addCleanup(p.stop)
        voz.preparar()
        self.rel = Relogio()
        p = mock.patch.object(voz, "subir_olho")  # nunca abrir janela de verdade
        self.olho = p.start()
        self.addCleanup(p.stop)

    def escrever(self, *partes, dados="", modo="w"):
        with open(voz.caminho(*partes), modo) as f:
            f.write(dados)

    def ocioso_antigo(self):
        """ultimo_gancho velho: o residente pode sair por ociosidade."""
        self.escrever("ultimo_gancho")
        os.utime(voz.caminho("ultimo_gancho"), (self.rel.t - 10000,) * 2)

    def fila(self):
        return voz.nomes_fila()

    def ler(self, *partes):
        with open(voz.caminho(*partes), encoding="utf-8") as f:
            return f.read()

    def log(self):
        try:
            return self.ler("erro.log")
        except OSError:
            return ""
