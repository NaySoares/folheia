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
