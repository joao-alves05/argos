"""Imprime (ou, com --aplicar, grava) os ganchos do Argos no settings.json do Claude Code."""
import copy
import json
import os
import shutil
import sys
import time

PROIBIDOS = '"$`%'
MARCA = "argos/voz.py"


def conferir(caminho):
    if any(c in caminho for c in PROIBIDOS):
        raise SystemExit("Caminho recusado (tem aspas, $, crase ou %): " + caminho)


def comandos(python, voz):
    python = os.path.abspath(python).replace("\\", "/")
    voz = os.path.abspath(voz).replace("\\", "/")
    conferir(python)
    conferir(voz)
    base = '"%s" "%s"' % (python, voz)
    return {"UserPromptSubmit": base + " trabalhando", "Stop": base}


def mesclar(settings, cmds):
    novo = copy.deepcopy(settings)
    hooks = novo.setdefault("hooks", {})
    for evento, cmd in cmds.items():
        lista = [e for e in hooks.get(evento, [])
                 if not any(MARCA in h.get("command", "") for h in e.get("hooks", []))]
        lista.append({"hooks": [{"type": "command", "command": cmd}]})
        hooks[evento] = lista
    return novo


def aplicar(destino, cmds):
    antigo = {}
    if os.path.exists(destino):
        with open(destino, encoding="utf-8") as f:
            try:
                antigo = json.load(f)
            except ValueError:
                raise SystemExit("settings.json invalido; nada foi alterado.")
        shutil.copy2(destino, destino + ".bak-" + time.strftime("%Y%m%d%H%M%S"))
    tmp = destino + ".tmp"
    os.makedirs(os.path.dirname(os.path.abspath(destino)), exist_ok=True)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(mesclar(antigo, cmds), f, indent=2, ensure_ascii=False)
    os.replace(tmp, destino)


def main(argv):
    args = argv[1:]
    destino = os.path.join(os.path.expanduser("~"), ".claude", "settings.json")
    if "--settings" in args:
        destino = args[args.index("--settings") + 1]
    voz = os.path.join(os.path.dirname(os.path.abspath(__file__)), "argos", "voz.py")
    cmds = comandos(sys.executable, voz)
    if "--aplicar" in args:
        aplicar(destino, cmds)
        print("Ganchos gravados em " + os.path.basename(destino) + " (backup ao lado).")
    else:
        print(json.dumps({"hooks": mesclar({}, cmds)["hooks"]}, indent=2, ensure_ascii=False))
        print("\nNada foi gravado. Para aplicar: python instalar.py --aplicar")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
