import math
import os
import tempfile

os.environ.setdefault("FOLHEIA_DATA", tempfile.mkdtemp(prefix="folheia-test-"))

from PIL import Image, ImageDraw


def make_page(width=800, height=1100, lines=18, x0=80, x1=None):
    """Página sintética com linhas de 'texto' (retângulos)."""
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    x1 = x1 or width - 80
    y = 100
    for _ in range(lines):
        draw.rectangle([x0, y, x1, y + 14], fill="black")
        y += 48
    return image


def make_spread():
    """Livro aberto: duas colunas de texto e a dobra vazia no meio."""
    image = Image.new("RGB", (1600, 1100), "white")
    draw = ImageDraw.Draw(image)
    for x0, x1 in [(90, 680), (920, 1510)]:
        y = 100
        for _ in range(18):
            draw.rectangle([x0, y, x1, y + 14], fill="black")
            y += 48
    draw.rectangle([792, 0, 808, 1100], fill=(200, 200, 200))
    return image


def _aged_paper(width, height, spine_x=None):
    """Papel envelhecido: brilho ~130-170, gradiente de luz e, se houver
    lombada, a sombra vertical escura junto à dobra.

    Reproduz o caso real que quebrava a detecção: com limiar fixo de
    brilho, esse papel inteiro contava como tinta.
    """
    image = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(image)
    for x in range(width):
        value = 168 - 22 * abs(x - width / 2) / (width / 2)
        if spine_x is not None:
            value -= 62 * math.exp(-(((x - spine_x) / (width * 0.045)) ** 2))
        value = int(value)
        draw.line([(x, 0), (x, height)], fill=(value, value - 9, value - 28))
    return image


def _text_lines(draw, x0, x1, lines=18, y=110):
    for _ in range(lines):
        draw.rectangle([x0, y, x1, y + 13], fill=(48, 42, 36))
        y += 50


def make_aged_spread(lines=18):
    """Livro aberto em papel amarelado, com sombra da lombada no meio."""
    image = _aged_paper(1600, 1180, spine_x=790)
    draw = ImageDraw.Draw(image)
    _text_lines(draw, 110, 660, lines=lines)
    _text_lines(draw, 940, 1490, lines=lines)
    return image


def make_aged_wide():
    """Página larga única em papel amarelado, texto cruzando o centro."""
    image = _aged_paper(1600, 1100)
    draw = ImageDraw.Draw(image)
    _text_lines(draw, 110, 1490)
    return image


def make_aged_page():
    """Página simples em pé em papel amarelado."""
    image = _aged_paper(820, 1180)
    draw = ImageDraw.Draw(image)
    _text_lines(draw, 90, 730)
    return image
