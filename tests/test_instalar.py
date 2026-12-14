import json
import os
import shutil
import tempfile
import unittest

from base import RAIZ  # noqa: F401  (ajusta o sys.path)
import instalar


class TestInstalar(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.settings = os.path.join(self.tmp, "settings.json")
        self.cmds = instalar.comandos(os.path.join(self.tmp, "py", "python"),
                                      os.path.join(self.tmp, "r", "argos", "voz.py"))

    def test_10_recusa_caminhos_perigosos(self):
        for ruim in ('a"b', "a$b", "a`b", "a%b"):
            with self.assertRaises(SystemExit):
                instalar.comandos(os.path.join(self.tmp, ruim, "python"), "/r/argos/voz.py")
            with self.assertRaises(SystemExit):
                instalar.comandos("/py/python", os.path.join(self.tmp, ruim, "voz.py"))

    def test_10_caminhos_entre_aspas_e_absolutos(self):
        stop = self.cmds["Stop"]
        self.assertTrue(stop.startswith('"') and stop.endswith('voz.py"'))
        self.assertEqual(self.cmds["UserPromptSubmit"], stop + " trabalhando")
        py = stop.split('"')[1]
        self.assertTrue(os.path.isabs(py))

    def test_3_instalador_usa_o_python_absoluto(self):
        c = instalar.comandos("python", os.path.join(self.tmp, "argos", "voz.py"))
        self.assertTrue(os.path.isabs(c["Stop"].split('"')[1]))

    def test_10_aplicar_faz_backup_antes_de_gravar(self):
        original = {"theme": "dark", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "outro"}]}]}}
        with open(self.settings, "w") as f:
            json.dump(original, f)
        instalar.aplicar(self.settings, self.cmds)
        backups = [n for n in os.listdir(self.tmp) if n.startswith("settings.json.bak-")]
        self.assertEqual(len(backups), 1)
        with open(os.path.join(self.tmp, backups[0])) as f:
            self.assertEqual(json.load(f), original)
        with open(self.settings) as f:
            novo = json.load(f)
        self.assertEqual(novo["theme"], "dark")
        comandos = [h["command"] for e in novo["hooks"]["Stop"] for h in e["hooks"]]
        self.assertEqual(comandos, ["outro", self.cmds["Stop"]])
        self.assertIn("UserPromptSubmit", novo["hooks"])

    def test_aplicar_duas_vezes_nao_duplica(self):
        instalar.aplicar(self.settings, self.cmds)
        instalar.aplicar(self.settings, self.cmds)
        with open(self.settings) as f:
            self.assertEqual(len(json.load(f)["hooks"]["Stop"]), 1)

    def test_settings_invalido_nao_e_tocado(self):
        with open(self.settings, "w") as f:
            f.write("{quebrado")
        with self.assertRaises(SystemExit):
            instalar.aplicar(self.settings, self.cmds)
        with open(self.settings) as f:
            self.assertEqual(f.read(), "{quebrado")

    def test_sem_aplicar_so_imprime(self):
        self.assertEqual(instalar.main(["instalar.py", "--settings", self.settings]), 0)
        self.assertFalse(os.path.exists(self.settings))

    def test_com_aplicar_grava(self):
        instalar.main(["instalar.py", "--settings", self.settings, "--aplicar"])
        self.assertTrue(os.path.exists(self.settings))


if __name__ == "__main__":
    unittest.main()
