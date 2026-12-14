"""Cada agente em agents/ tem frontmatter válido de subagente do Claude Code."""

import re
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PASTA = RAIZ / "agents"

ESPERADOS = {
    "engenheiro-software",
    "designer-software",
    "dev-front",
    "dev-back-api",
    "dev-back-automacao",
    "revisor-codigo",
    "seguranca",
    "falha-silenciosa",
    "analista-testes",
    "qa-funcional",
    "qa-quebra",
    "qa-ux",
}
OBRIGATORIOS = ("name", "description", "tools", "model")
MODELOS = {"sonnet", "opus", "haiku", "inherit"}
FERRAMENTAS = {
    "Read", "Grep", "Glob", "Bash", "Edit", "Write",
    "WebSearch", "WebFetch", "NotebookEdit", "TodoWrite",
}
SO_LEITURA = {
    "engenheiro-software", "revisor-codigo", "seguranca", "falha-silenciosa",
    "analista-testes", "qa-funcional", "qa-quebra", "qa-ux",
}
NOME_VALIDO = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def ler_frontmatter(caminho):
    """Devolve (campos, corpo). Levanta ValueError se o bloco não existir."""
    texto = caminho.read_text(encoding="utf-8")
    linhas = texto.splitlines()
    if not linhas or linhas[0].strip() != "---":
        raise ValueError("não começa com ---")
    try:
        fim = next(i for i in range(1, len(linhas)) if linhas[i].strip() == "---")
    except StopIteration:
        raise ValueError("frontmatter sem --- de fechamento") from None
    campos = {}
    for n, linha in enumerate(linhas[1:fim], start=2):
        if not linha.strip():
            continue
        if ":" not in linha or linha[0].isspace():
            raise ValueError(f"linha {n} não é 'chave: valor'")
        chave, valor = linha.split(":", 1)
        chave = chave.strip()
        if chave in campos:
            raise ValueError(f"chave repetida: {chave}")
        campos[chave] = valor.strip()
    corpo = "\n".join(linhas[fim + 1:]).strip()
    return campos, corpo


def arquivos_de_agente():
    return sorted(p for p in PASTA.glob("*.md") if p.name.lower() != "readme.md")


class TestAgentes(unittest.TestCase):
    def test_time_completo(self):
        nomes = {p.stem for p in arquivos_de_agente()}
        self.assertEqual(nomes, ESPERADOS)

    def test_frontmatter(self):
        arquivos = arquivos_de_agente()
        self.assertTrue(arquivos, "nenhum agente encontrado")
        for caminho in arquivos:
            with self.subTest(agente=caminho.name):
                campos, corpo = ler_frontmatter(caminho)
                for chave in OBRIGATORIOS:
                    self.assertTrue(campos.get(chave), f"falta '{chave}'")
                self.assertEqual(campos["name"], caminho.stem)
                self.assertRegex(campos["name"], NOME_VALIDO)
                self.assertIn(campos["model"], MODELOS)
                # ": " no meio quebra o YAML do frontmatter
                self.assertNotIn(": ", campos["description"])
                self.assertGreaterEqual(len(campos["description"]), 40)
                ferramentas = [f.strip() for f in campos["tools"].split(",")]
                self.assertTrue(all(ferramentas), "ferramenta vazia em tools")
                self.assertEqual(len(ferramentas), len(set(ferramentas)))
                for f in ferramentas:
                    self.assertIn(f, FERRAMENTAS)
                self.assertTrue(corpo, "corpo vazio")

    def test_quem_so_le_nao_edita(self):
        for caminho in arquivos_de_agente():
            if caminho.stem not in SO_LEITURA:
                continue
            with self.subTest(agente=caminho.name):
                campos, _ = ler_frontmatter(caminho)
                ferramentas = {f.strip() for f in campos["tools"].split(",")}
                self.assertFalse(ferramentas & {"Edit", "Write", "NotebookEdit"})


if __name__ == "__main__":
    unittest.main()
