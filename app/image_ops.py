"""Detecção de página simples/dupla, corte da dobra e pré-processamento."""

from __future__ import annotations

from dataclasses import dataclass

from PIL import Image, ImageFilter, ImageOps


@dataclass(frozen=True)
class LayoutDecision:
    layout: str  # "single" | "spread"
    confidence: float
    reason: str


def _ink_density(image: Image.Image, box: tuple[int, int, int, int]) -> float:
    """Fração de pixels escuros (tinta) numa região."""
    region = image.crop(box).convert("L")
    # Reduz para a análise ser rápida mesmo em fotos grandes.
    region.thumbnail((400, 400))
    pixels = region.tobytes()
    if not pixels:
        return 0.0
    dark = sum(1 for p in pixels if p < 180)
    return dark / len(pixels)


def analyze_layout(image: Image.Image) -> LayoutDecision:
    """Decide se a imagem traz uma página ou duas lado a lado.

    Combina a proporção da imagem com a presença de uma faixa central
    quase sem tinta (a dobra do livro aberto). Uma página larga única
    tem texto cruzando o centro; um livro aberto tem a dobra vazia.
    """
    width, height = image.size
    ratio = width / max(height, 1)

    if ratio < 1.05:
        return LayoutDecision(
            "single", 0.95, "Imagem em pé: uma página por foto."
        )

    center = _ink_density(
        image, (int(width * 0.47), 0, int(width * 0.53), height)
    )
    left = _ink_density(
        image, (int(width * 0.08), 0, int(width * 0.42), height)
    )
    right = _ink_density(
        image, (int(width * 0.58), 0, int(width * 0.92), height)
    )
    sides = max(left, right, 0.001)
    gutter = max(0.0, 1.0 - center / sides)  # 1 = dobra totalmente vazia

    # Pontuação: proporção deitada + dobra vazia empurram para "spread".
    aspect_score = min(1.0, max(0.0, (ratio - 1.05) / 0.45))
    score = 0.55 * aspect_score + 0.45 * gutter

    if score >= 0.5:
        confidence = round(0.55 + 0.45 * score, 2)
        return LayoutDecision(
            "spread",
            confidence,
            "Imagem deitada com a dobra central sem texto: duas páginas.",
        )
    confidence = round(0.55 + 0.45 * (1 - score), 2)
    return LayoutDecision(
        "single",
        confidence,
        "Texto cruzando o centro da imagem: uma página larga.",
    )


def find_gutter_x(image: Image.Image) -> int:
    """Encontra a coluna mais vazia perto do centro (a dobra)."""
    width, height = image.size
    gray = image.convert("L")
    small = gray.resize((min(width, 800), max(1, int(height * min(width, 800) / width))))
    sw, sh = small.size
    pixels = small.load()
    start, end = int(sw * 0.42), int(sw * 0.58)
    # Soma de tinta por coluna, suavizada numa janela de 5 colunas.
    column_ink = []
    for x in range(sw):
        ink = sum(1 for y in range(sh) if pixels[x, y] < 180)
        column_ink.append(ink)
    windows = {
        x: sum(column_ink[max(0, x - 2) : x + 3]) for x in range(start, end)
    }
    minimum = min(windows.values())
    # Entre as colunas quase tão vazias quanto a melhor, fica a mais perto
    # do centro: a dobra é uma faixa larga, não a borda do bloco de texto.
    tolerance = minimum + max(2, int(sh * 0.01))
    candidates = [x for x, ink in windows.items() if ink <= tolerance]
    best_x = min(candidates, key=lambda x: abs(x - sw // 2))
    return int(best_x * width / sw)


def split_spread(image: Image.Image) -> tuple[Image.Image, Image.Image]:
    """Corta o livro aberto na dobra: esquerda primeiro, direita depois."""
    gutter = find_gutter_x(image)
    width, height = image.size
    left = image.crop((0, 0, gutter, height))
    right = image.crop((gutter, 0, width, height))
    return left, right


def _deskew(image: Image.Image) -> Image.Image:
    """Endireita inclinações pequenas procurando o ângulo de maior contraste
    entre linhas de texto (variância da projeção horizontal)."""
    gray = image.convert("L")
    small = gray.copy()
    small.thumbnail((700, 700))
    binary = small.point(lambda p: 0 if p < 180 else 255)

    def score(angle: float) -> float:
        rotated = binary.rotate(angle, resample=Image.BILINEAR, fillcolor=255)
        w, h = rotated.size
        data = rotated.tobytes()
        rows = []
        for y in range(h):
            row = data[y * w : (y + 1) * w]
            rows.append(sum(1 for p in row if p < 128))
        mean = sum(rows) / max(len(rows), 1)
        return sum((r - mean) ** 2 for r in rows)

    angles = [a / 2 for a in range(-6, 7)]  # -3° a +3°
    best = max(angles, key=score)
    if abs(best) < 0.5:
        return image
    return image.rotate(best, resample=Image.BICUBIC, expand=False, fillcolor="white")


def preprocess(image: Image.Image) -> Image.Image:
    """Prepara a página para o OCR: endireita, contraste, tamanho e nitidez."""
    img = ImageOps.exif_transpose(image).convert("RGB")
    img = _deskew(img)
    gray = ImageOps.autocontrast(img.convert("L"), cutoff=1)
    width, height = gray.size
    if width < 1600:
        scale = 1600 / width
        gray = gray.resize((1600, int(height * scale)), Image.LANCZOS)
    elif width > 3000:
        scale = 3000 / width
        gray = gray.resize((3000, int(height * scale)), Image.LANCZOS)
    gray = gray.filter(ImageFilter.UnsharpMask(radius=2, percent=120, threshold=2))
    return gray.convert("RGB")
