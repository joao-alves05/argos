"""Nada pessoal nem secreto entra no repositório público.

Os termos pessoais NUNCA ficam no repositório. Vêm só de fora:
- variável de ambiente PRIVADO_TERMOS (um termo por linha, ou o caminho de um arquivo);
- ou ~/.config/agentes-publico/termos.txt (um termo por linha).
Sem lista, o teste de termos é pulado.
"""

import os
import re
import subprocess
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

TITULAR = re.compile(r"^Copyright \(c\) \d{4} \S+$")
BINARIOS = {".png", ".ttf", ".otf", ".ico", ".jpg", ".wav", ".mp3"}
PASTAS_IGNORADAS = {".git", ".claude", "__pycache__", ".venv", "venv", "node_modules"}

PADROES = {
    "e-mail": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"),
    "telefone": re.compile(
        r"\+\d{1,3}[\s.-]?\(?\d{2}\)?[\s.-]?9?\d{4}[\s.-]?\d{4}\b"
        r"|\(\d{2}\)\s?9?\d{4}[\s.-]?\d{4}\b"
        r"|\b9\d{4}-\d{4}\b"
    ),
    "caminho de usuário": re.compile(
        r"[A-Za-z]:[\\/]+Users[\\/]+[^\\/\s\"'`<>]+"
        r"|/home/[A-Za-z0-9_.-]+"
        r"|/Users/[A-Za-z0-9_.-]+"
    ),
    "IP privado": re.compile(
        r"\b(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b"
    ),
    "token ou chave": re.compile(
        r"gh[pousr]_[A-Za-z0-9]{30,}"
        r"|github_pat_[A-Za-z0-9_]{30,}"
        r"|sk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}"
        r"|AKIA[0-9A-Z]{16}"
        r"|AIza[0-9A-Za-z_-]{35}"
        r"|xox[abposr]-[A-Za-z0-9-]{10,}"
        r"|-----BEGIN [A-Z ]*PRIVATE KEY-----"
        r"|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"
        r"|(?i:api[_-]?key|secret|token|passw(?:or)?d|senha)\s*[:=]\s*[\"'][^\"'\s]{12,}[\"']"
    ),
    # montado em pedaços para este arquivo não acusar a si mesmo
    "trailer de autoria": re.compile(
        "Co" + "-Authored" + "-By|Generated" + r"\s+with", re.IGNORECASE
    ),
}


def arquivos_do_repo():
    """Arquivos que iriam para o repositório: rastreados e não ignorados."""
    try:
        saida = subprocess.run(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=RAIZ, capture_output=True, check=True, timeout=30,
        ).stdout.decode("utf-8", "replace")
        caminhos = [RAIZ / p for p in saida.split("\0") if p]
    except (OSError, subprocess.SubprocessError):
        caminhos = [p for p in RAIZ.rglob("*") if p.is_file()]
    for p in sorted(set(caminhos)):
        rel = p.relative_to(RAIZ)
        if any(parte in PASTAS_IGNORADAS for parte in rel.parts[:-1]):
            continue
        if p.suffix.lower() in BINARIOS or not p.is_file():
            continue
        yield p


def ler(caminho):
    return caminho.read_text(encoding="utf-8", errors="replace")


def e_noreply(email):
    return "noreply" in email.lower() or "no-reply" in email.lower()


def termos_privados():
    termos = []
    valor = os.environ.get("PRIVADO_TERMOS", "")
    if valor.strip():
        possivel = Path(valor.strip()).expanduser()
        if "\n" not in valor and possivel.is_file():
            termos = ler(possivel).splitlines()
        else:
            termos = valor.splitlines()
    else:
        arquivo = Path.home() / ".config" / "agentes-publico" / "termos.txt"
        if arquivo.is_file():
            termos = ler(arquivo).splitlines()
    return [t.strip() for t in termos if t.strip() and not t.strip().startswith("#")]


class TestPrivacidade(unittest.TestCase):
    def test_padroes_proibidos(self):
        achados = []
        for caminho in arquivos_do_repo():
            rel = caminho.relative_to(RAIZ).as_posix()
            for n, linha in enumerate(ler(caminho).splitlines(), start=1):
                for nome, padrao in PADROES.items():
                    for m in padrao.finditer(linha):
                        if nome == "e-mail" and e_noreply(m.group()):
                            continue
                        achados.append(f"{rel}:{n}: {nome}")
        self.assertEqual(achados, [], "\n" + "\n".join(achados))

    def test_termos_pessoais(self):
        termos = termos_privados()
        if not termos:
            self.skipTest("sem lista de termos (PRIVADO_TERMOS ou ~/.config/agentes-publico/termos.txt)")
        achados = []
        for caminho in arquivos_do_repo():
            rel = caminho.relative_to(RAIZ).as_posix()
            linhas = ler(caminho).splitlines()
            if rel == "LICENSE":
                # o titular da licença é público por definição
                linhas = [l for l in linhas if not TITULAR.match(l)]
            texto = "\n".join(linhas).lower()
            for i, termo in enumerate(termos, start=1):
                if termo.lower() in texto:
                    # mostra só o número do termo, nunca o termo
                    achados.append(f"{rel}: termo #{i} da lista")
        self.assertEqual(achados, [], "\n" + "\n".join(achados))

    def test_padroes_pegam_exemplos(self):
        """Os padrões funcionam (exemplos montados em tempo de execução)."""
        arroba = "@"
        exemplos = {
            "e-mail": "fulano" + arroba + "exemplo.com",
            "telefone": "(11) 9" + "8765-4321",
            "caminho de usuário": "C:" + "\\Users\\" + "fulano\\x",
            "IP privado": "192." + "168.0.10",
            "token ou chave": "gh" + "p_" + "a" * 36,
            "trailer de autoria": "Co" + "-Authored" + "-By" + ": x",
        }
        for nome, texto in exemplos.items():
            with self.subTest(padrao=nome):
                self.assertRegex(texto, PADROES[nome])
        self.assertTrue(e_noreply("noreply" + arroba + "exemplo.com"))
        self.assertNotRegex("versão 2025-2026", PADROES["telefone"])


if __name__ == "__main__":
    unittest.main()
