"""Gera docs/argos.png: os 4 estados lado a lado, mais as versoes mini.

Uso: python docs/gerar_imagem.py [caminho_de_saida]
"""
import os
import sys

from PIL import Image, ImageDraw, ImageFont

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))

from argos import desenho  # noqa: E402

FONTE = os.path.join(os.path.dirname(AQUI), "argos", "fonts", "DejaVuSans-Bold.ttf")
TEMAS = {"escuro": ((0x15, 0x17, 0x16), (0xCF, 0xD8, 0xD4)),
         "claro": ((0xF0, 0xF2, 0xF1), (0x1D, 0x1F, 0x1E))}


def faixa(fundo, texto_cor, titulo):
    fonte = ImageFont.truetype(FONTE, 14)
    L, A, T = 1640, 340, 200
    img = Image.new("RGB", (L, A), fundo)
    d = ImageDraw.Draw(img)
    d.text((24, 16), titulo, font=fonte, fill=texto_cor)
    itens = [("dormindo", 0, "dormindo"), ("trabalhando", 3, "trabalhando (quadro 3)"),
             ("trabalhando", 20, "trabalhando (quadro 20)"), ("falando", 5, "falando (quadro 5)"),
             ("falando", 25, "falando (quadro 25)"), ("pausado", 0, "pausado"), ("dormindo", 0, "aviso: sem som")]
    for i, (modo, q, nome) in enumerate(itens):
        x = 24 + i * 226
        im = desenho.desenhar(modo, T, q, aviso=i == 6)
        img.paste(im, (x, 48), im)
        d.text((x, 256), nome, font=fonte, fill=texto_cor)
    for i, modo in enumerate(("dormindo", "trabalhando", "falando", "pausado", "aviso")):
        x = 24 + i * 230
        im = desenho.desenhar_mini("dormindo" if modo == "aviso" else modo, 40, 3, aviso=modo == "aviso")
        img.paste(im, (x, 288), im)
        d.text((x + 48, 300), "mini " + modo, font=fonte, fill=texto_cor)
    return img


def main():
    saida = sys.argv[1] if len(sys.argv) > 1 else os.path.join(AQUI, "argos.png")
    esc = faixa(*TEMAS["escuro"][:1], TEMAS["escuro"][1], "Argos - tema escuro")
    cla = faixa(*TEMAS["claro"][:1], TEMAS["claro"][1], "Argos - tema claro")
    tudo = Image.new("RGB", (esc.width, esc.height * 2))
    tudo.paste(esc, (0, 0))
    tudo.paste(cla, (0, esc.height))
    tudo.save(saida)


if __name__ == "__main__":
    main()
