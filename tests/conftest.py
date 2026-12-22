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


TEXTO_SINTETICO = (
    "A leitura começa muito antes da primeira página. Começa no gesto de "
    "quem escolhe o livro, na luz da tarde que entra pela janela e no "
    "silêncio que a casa faz quando alguém se senta para ler. Ninguém "
    "aprende a gostar de histórias por obrigação; aprende porque alguém "
    "contou uma história boa na hora certa, com a voz calma e sem pressa "
    "de terminar. Quando a criança pede a mesma história outra vez, ela "
    "não quer novidade: quer confirmar que o mundo continua no lugar."
)


def make_aged_text_spread():
    """Livro aberto envelhecido com texto português de verdade (próprio),
    para medir a qualidade do OCR — não só retângulos."""
    from PIL import ImageFont

    image = _aged_paper(1740, 1312, spine_x=862)
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", 27
    )
    for x0, x1 in [(120, 740), (1000, 1620)]:
        words = TEXTO_SINTETICO.split()
        lines, current = [], ""
        for word in words:
            trial = f"{current} {word}".strip()
            if draw.textlength(trial, font=font) > x1 - x0 and current:
                lines.append(current)
                current = word
            else:
                current = trial
        if current:
            lines.append(current)
        y = 150
        for line in lines:
            draw.text((x0, y), line, font=font, fill=(52, 46, 40))
            y += 42
    return image.rotate(0.35, resample=Image.BICUBIC, fillcolor=(160, 148, 122))
