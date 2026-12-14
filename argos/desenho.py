"""Desenho do olho do Argos (Pillow puro, sem janela).

desenhar(modo, tamanho, quadro)  -> imagem RGBA com fundo transparente
desenhar_mini(modo, tamanho, quadro) -> versao pequena (40 px) para a janela minimizada

Paleta neutra: so verde e cinza.
"""
import math
import os

from PIL import Image, ImageDraw, ImageFont

MODOS = ("dormindo", "trabalhando", "falando", "pausado")
QUADROS = 60  # a animacao se repete a cada 60 quadros

FUNDO = (0x1D, 0x1F, 0x1E)
VERDE = (0x3D, 0xDC, 0x84)
VERDE_ESCURO = (0x2F, 0xA8, 0x66)
CINZA = (0x8A, 0x94, 0x90)
CLARO = (0xCF, 0xD8, 0xD4)
PRETO = (0x08, 0x0A, 0x09)

_FONTE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts", "DejaVuSans-Bold.ttf")


def _mix(a, b, t):
    """Mistura a cor a com a cor b (t=0 devolve a, t=1 devolve b)."""
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


class _Tela:
    """Pincel em coordenadas 0..100, com supersampling."""

    def __init__(self, tamanho, ss):
        self.ss = ss
        self.k = tamanho * ss / 100.0
        self.tamanho = tamanho
        self.img = Image.new("RGBA", (tamanho * ss, tamanho * ss), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img)

    def p(self, x, y):
        return (x * self.k, y * self.k)

    def pts(self, lista):
        return [self.p(x, y) for x, y in lista]

    def poligono(self, lista, cor=None, borda=None, largura=1.0):
        pts = self.pts(lista)
        if cor is not None:
            self.d.polygon(pts, fill=cor)
        if borda is not None:
            self.linha(lista + [lista[0]], borda, largura)

    def linha(self, lista, cor, largura):
        w = max(1, int(round(largura * self.k)))
        pts = self.pts(lista)
        self.d.line(pts, fill=cor, width=w, joint="curve")
        r = w / 2.0
        for x, y in (pts[0], pts[-1]):
            self.d.ellipse((x - r, y - r, x + r, y + r), fill=cor)

    def circulo(self, cx, cy, r, cor=None, borda=None, largura=1.0):
        x, y = self.p(cx, cy)
        r *= self.k
        w = max(1, int(round(largura * self.k))) if borda is not None else 0
        self.d.ellipse((x - r, y - r, x + r, y + r), fill=cor, outline=borda, width=w)

    def pronto(self):
        return self.img.resize((self.tamanho, self.tamanho), Image.LANCZOS)


def _hexagono(r, cx=50.0, cy=50.0):
    return [(cx + r * math.cos(math.radians(-90 + 60 * i)),
             cy + r * math.sin(math.radians(-90 + 60 * i))) for i in range(6)]


def _elipse(a, b, giro, passos=72):
    """Pontos de uma elipse centrada em (50, 50) girada em `giro` graus."""
    g = math.radians(giro)
    saida = []
    for i in range(passos + 1):
        t = 2 * math.pi * i / passos
        x, y = a * math.cos(t), b * math.sin(t)
        saida.append((50 + x * math.cos(g) - y * math.sin(g), 50 + x * math.sin(g) + y * math.cos(g)))
    return saida


def _ponto_orbita(a, b, giro, t):
    g = math.radians(giro)
    x, y = a * math.cos(math.radians(t)), b * math.sin(math.radians(t))
    return (50 + x * math.cos(g) - y * math.sin(g), 50 + x * math.sin(g) + y * math.cos(g))


def _amendoa(w, h, passo=2.0):
    """Contorno do olho: (cima, baixo), de -w a w."""
    cima, baixo = [], []
    n = int(2 * w / passo)
    for i in range(n + 1):
        x = -w + 2 * w * i / n
        f = 1 - (x / w) ** 2
        cima.append((50 + x, 50 - h * f))
        baixo.append((50 + x, 50 + h * f))
    return cima, baixo


def _olhinho(t, cx, cy, acesso, cor_apagada, escuro):
    """Olhinho pequeno: amendoa com um ponto verde quando aceso."""
    cima, baixo = _amendoa(4.6, 2.6, 1.15)
    forma = [(cx + x - 50, cy + y - 50) for x, y in cima + baixo[::-1]]
    t.poligono(forma, cor=_mix(FUNDO, (0, 0, 0), 0.4))
    t.poligono(forma, borda=VERDE if acesso else cor_apagada, largura=0.9)
    if acesso:
        t.circulo(cx, cy, 1.6, cor=VERDE)
        t.circulo(cx, cy, 0.7, cor=PRETO)
    else:
        t.circulo(cx, cy, 1.0, cor=_mix(cor_apagada, FUNDO, 0.3))


def _letra_z(t, x, y, tam):
    try:
        fonte = ImageFont.truetype(_FONTE, int(tam * t.k))
    except OSError:
        fonte = ImageFont.load_default()
    px, py = t.p(x, y)
    t.d.text((px, py), "z", font=fonte, fill=CLARO, anchor="mm")


def _selo(t, cx, cy, r):
    """Selo de aviso: circulo cinza claro com contorno e um \"!\"."""
    t.circulo(cx, cy, r, cor=CLARO, borda=FUNDO, largura=r * 0.18)
    t.linha([(cx, cy - r * 0.55), (cx, cy + r * 0.12)], FUNDO, r * 0.26)
    t.circulo(cx, cy + r * 0.48, r * 0.15, cor=FUNDO)


def desenhar(modo, tamanho=240, quadro=0, ss=4, aviso=False):
    """Desenha o olho no estado `modo`. Devolve imagem RGBA tamanho x tamanho."""
    if modo not in MODOS:
        modo = "dormindo"
    q = quadro % QUADROS
    pausado = modo == "pausado"
    esc = 0.55 if pausado else 0.0  # quanto escurecer tudo no modo pausado

    def c(cor):
        return _mix(cor, FUNDO, esc) if esc else cor

    t = _Tela(tamanho, ss)
    hexa = _hexagono(46)
    t.poligono(hexa, cor=_mix(FUNDO, (0, 0, 0), 0.5) if pausado else FUNDO)

    # orbitas: giram so quando fala; no trabalho deslizam devagar
    if modo == "falando":
        giro = q * 6.0
    elif modo == "trabalhando":
        giro = 6.0 * math.sin(2 * math.pi * q / QUADROS)
    else:
        giro = 0.0
    orb1 = (38, 15, 28 + giro)
    orb2 = (38, 15, -28 + giro)
    cor_orb = c(CINZA)
    for a, b, g in (orb1, orb2):
        t.linha(_elipse(a, b, g), _mix(cor_orb, FUNDO, 0.25), 0.9)

    # borda e vertices
    t.poligono(hexa, borda=c(VERDE), largura=1.3)
    for x, y in hexa:
        t.circulo(x, y, 2.3, cor=c(VERDE_ESCURO))

    # abertura do olho
    if modo == "dormindo":
        aberto = 0.0
    elif modo == "trabalhando":
        aberto = 0.5 + 0.08 * math.sin(2 * math.pi * q / 20)
    else:
        aberto = 1.0
    w, h = 30.0, 15.0

    if aberto <= 0.0:
        # pálpebra fechada: arco para baixo com cilios
        arco = []
        for i in range(31):
            x = -w + 2 * w * i / 30
            arco.append((50 + x, 52 + 5.5 * (1 - (x / w) ** 2)))
        t.linha(arco, CLARO, 1.5)
        for i in range(1, 8):
            x = -w + 2 * w * i / 8
            y0 = 52 + 5.5 * (1 - (x / w) ** 2)
            dx = (x / w) * 2.0
            t.linha([(50 + x, y0), (50 + x + dx, y0 + 4.0)], c(CLARO), 0.9)
        _letra_z(t, 70, 36, 9)
        _letra_z(t, 77, 28, 6)
    else:
        cima, baixo = _amendoa(w, h * aberto)
        forma = cima + baixo[::-1]
        # íris recortada pelo formato do olho
        camada = _Tela(tamanho, ss)
        pulso = 1.0 + (0.10 * math.sin(2 * math.pi * q / 20) if modo == "falando" else 0.0)
        r = 11.5 * pulso
        camada.circulo(50, 50, r, cor=c(VERDE_ESCURO))
        camada.circulo(50, 50, r * 0.78, cor=c(VERDE))
        camada.circulo(50, 50, r * 0.78, borda=c(VERDE_ESCURO), largura=0.7)
        for i in range(24):  # pequenos raios na íris
            a = math.radians(i * 15)
            camada.linha([(50 + r * 0.84 * math.cos(a), 50 + r * 0.84 * math.sin(a)),
                          (50 + r * 0.98 * math.cos(a), 50 + r * 0.98 * math.sin(a))],
                         _mix(c(VERDE_ESCURO), FUNDO, 0.35), 0.5)
        pupila = _hexagono(r * 0.38, 50, 50)
        camada.poligono(pupila, cor=PRETO)
        if pausado:
            for dx in (-1.9, 1.9):
                camada.d.rectangle([camada.p(50 + dx - 0.9, 50 - 3.2), camada.p(50 + dx + 0.9, 50 + 3.2)],
                                   fill=CLARO)
        else:
            camada.circulo(50 + r * 0.45, 50 - r * 0.5, 1.5, cor=(235, 245, 240))
        mascara = Image.new("L", camada.img.size, 0)
        ImageDraw.Draw(mascara).polygon(t.pts(forma), fill=255)
        alfa = Image.composite(camada.img.getchannel("A"), Image.new("L", mascara.size, 0), mascara)
        camada.img.putalpha(alfa)
        t.img.alpha_composite(camada.img)
        t.poligono(forma, borda=c(CLARO), largura=1.4)

    # 4 olhinhos nas orbitas
    base = [(orb1, 20.0), (orb1, 200.0), (orb2, 340.0), (orb2, 160.0)]
    for i, ((a, b, g), ang) in enumerate(base):
        x, y = _ponto_orbita(a, b, g, ang)
        if modo == "dormindo":
            aceso = i == 2
        elif modo == "trabalhando":
            aceso = (q // 8) % 4 == i
        elif modo == "falando":
            aceso = True
        else:
            aceso = False
        _olhinho(t, x, y, aceso, c(CINZA), pausado)

    if aviso:
        _selo(t, 86, 14, 9)
    return t.pronto()


def desenhar_mini(modo, tamanho=40, quadro=0, aviso=False):
    """Versao simples para a janela minimizada."""
    if modo not in MODOS:
        modo = "dormindo"
    q = quadro % QUADROS
    pausado = modo == "pausado"
    esc = 0.55 if pausado else 0.0

    def c(cor):
        return _mix(cor, FUNDO, esc) if esc else cor

    t = _Tela(tamanho, 8)
    hexa = _hexagono(42)
    t.poligono(hexa, cor=_mix(FUNDO, (0, 0, 0), 0.5) if pausado else FUNDO, borda=c(VERDE), largura=4)
    for i, (x, y) in enumerate(hexa):
        if modo == "falando":
            aceso = True
        elif modo == "trabalhando":
            aceso = (q // 8) % 6 == i
        else:
            aceso = modo == "dormindo" and i == 3
        t.circulo(x, y, 7, cor=c(VERDE) if aceso else c(CINZA))

    if modo == "dormindo":
        arco = [(50 + x, 52 + 9 * (1 - (x / 24.0) ** 2)) for x in range(-24, 25, 4)]
        t.linha(arco, CLARO, 4)
        if aviso:
            _selo(t, 82, 18, 16)
        return t.pronto()
    aberto = 0.55 if modo == "trabalhando" else 1.0
    cima, baixo = _amendoa(26, 17 * aberto, 2.0)
    forma = cima + baixo[::-1]
    t.poligono(forma, cor=_mix(FUNDO, (0, 0, 0), 0.4))
    r = 11 if modo != "falando" else 11 + 1.5 * math.sin(2 * math.pi * q / 20)
    camada = _Tela(tamanho, 8)
    camada.circulo(50, 50, r, cor=c(VERDE))
    camada.circulo(50, 50, r * 0.45, cor=PRETO)
    mascara = Image.new("L", camada.img.size, 0)
    ImageDraw.Draw(mascara).polygon(t.pts(forma), fill=255)
    camada.img.putalpha(Image.composite(camada.img.getchannel("A"), Image.new("L", mascara.size, 0), mascara))
    t.img.alpha_composite(camada.img)
    t.poligono(forma, borda=c(CLARO), largura=4)
    if pausado:
        for dx in (-3.5, 3.5):
            t.d.rectangle([t.p(50 + dx - 1.6, 44), t.p(50 + dx + 1.6, 56)], fill=CLARO)
    if aviso:
        _selo(t, 82, 18, 16)
    return t.pronto()
