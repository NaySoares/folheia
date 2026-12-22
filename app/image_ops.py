"""Detecção de página simples/dupla, corte da dobra e pré-processamento.

A tinta é detectada por contraste local, não por um limiar fixo de brilho:
papel envelhecido/amarelado pode ter brilho mediano ~130-160, abaixo de
qualquer limiar pensado para papel branco — com limiar fixo, o papel
inteiro vira "tinta" e a dobra do livro some. Comparando cada pixel com o
fundo estimado ao redor dele, o texto continua escuro em relação ao papel
local, enquanto gradientes de iluminação e a sombra larga da lombada são
absorvidos pelo fundo.
"""

from __future__ import annotations

from dataclasses import dataclass

from PIL import Image, ImageChops, ImageFilter, ImageOps

# Diferença mínima para o fundo local para um pixel contar como tinta.
_INK_DELTA = 26
# Coluna quase toda tinta é faixa sólida (sombra da lombada, borda da capa),
# não texto: texto tem linhas com respiro entre elas.
_SOLID_COLUMN = 0.75


@dataclass(frozen=True)
class LayoutDecision:
    layout: str  # "single" | "spread"
    confidence: float
    reason: str


def _analysis_gray(image: Image.Image, max_width: int = 640) -> Image.Image:
    gray = image.convert("L")
    if gray.width > max_width:
        height = max(1, int(gray.height * max_width / gray.width))
        gray = gray.resize((max_width, height), Image.LANCZOS)
    return gray


def _ink_mask(gray: Image.Image) -> Image.Image:
    """Máscara de tinta por contraste local (255 = tinta, 0 = papel).

    O fundo é a própria página bem borrada (reduzida a 1/10 e ampliada de
    volta): ele acompanha papel amarelado, gradiente de luz e a sombra da
    lombada, mas não os traços finos das letras. Tinta é o que está
    sensivelmente mais escuro que esse fundo.
    """
    width, height = gray.size
    background = gray.resize(
        (max(8, width // 10), max(8, height // 10)), Image.BILINEAR
    ).resize((width, height), Image.BILINEAR)
    background = background.filter(ImageFilter.GaussianBlur(6))
    diff = ImageChops.subtract(background, gray)
    return diff.point(lambda p: 255 if p > _INK_DELTA else 0)


def _column_profile(image: Image.Image) -> list[float]:
    """Valor médio de cada coluna (0-255), calculado pela redução da imagem."""
    return list(image.resize((image.width, 1), Image.BOX).tobytes())


def _column_ink(mask: Image.Image) -> list[float]:
    """Fração de tinta por coluna; faixas sólidas contam como vazias.

    A sombra da lombada pode aparecer como uma faixa vertical contínua de
    "tinta" na máscara. Como texto de verdade nunca preenche a coluna
    inteira, coluna sólida é tratada como dobra, não como texto cruzando
    o centro.
    """
    columns = [value / 255 for value in _column_profile(mask)]
    return [0.0 if column > _SOLID_COLUMN else column for column in columns]


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    return ordered[min(len(ordered) - 1, int(fraction * len(ordered)))]


def _valley(columns: list[float]) -> tuple[float, int]:
    """Janela de 4% da largura com menos tinta perto do centro.

    É a dobra do livro aberto: entre os dois blocos de texto existe uma
    faixa vertical quase sem tinta. Numa página larga única, qualquer
    janela perto do centro atravessa as linhas de texto.
    """
    width = len(columns)
    window = max(4, int(width * 0.04))
    start, end = int(width * 0.42), int(width * 0.58) - window
    best_x, best_mean = start, float("inf")
    for x in range(start, max(start + 1, end)):
        mean = sum(columns[x : x + window]) / window
        # Empate (faixa larga vazia): fica a janela mais perto do centro.
        if mean < best_mean - 1e-9 or (
            abs(mean - best_mean) <= 1e-9
            and abs(x + window // 2 - width // 2) < abs(best_x + window // 2 - width // 2)
        ):
            best_x, best_mean = x, mean
    return best_mean, best_x


def _spine_shadow_depth(gray: Image.Image) -> float:
    """Profundidade do mergulho de brilho da sombra da lombada.

    Livro aberto fotografado/escaneado costuma ter uma faixa vertical
    escura junto à dobra. Mede quanto o ponto mais escuro perto do centro
    fica abaixo do papel dos dois lados. Página larga única não tem esse
    mergulho: o brilho atravessa o centro sem cair.
    """
    width = gray.width
    bright = _column_profile(gray)
    smoothed = [
        sum(bright[max(0, x - 4) : x + 5]) / len(bright[max(0, x - 4) : x + 5])
        for x in range(width)
    ]
    dip = min(smoothed[int(width * 0.42) : int(width * 0.57)])
    left_ref = _percentile(bright[int(width * 0.25) : int(width * 0.40)], 0.5)
    right_ref = _percentile(bright[int(width * 0.60) : int(width * 0.75)], 0.5)
    return min(left_ref, right_ref) - dip


def analyze_layout(image: Image.Image) -> LayoutDecision:
    """Decide se a imagem traz uma página ou duas lado a lado.

    Combina três evidências, nesta ordem de força: a faixa central sem
    texto (a dobra), a sombra vertical da lombada e a proporção deitada.
    Uma página larga única tem texto cruzando o centro e nenhum mergulho
    de sombra, então continua simples mesmo sendo deitada.
    """
    width, height = image.size
    ratio = width / max(height, 1)

    if ratio < 1.05:
        return LayoutDecision(
            "single", 0.95, "Imagem em pé: uma página por foto."
        )

    gray = _analysis_gray(image)
    columns = _column_ink(_ink_mask(gray))
    valley, _ = _valley(columns)
    side = max(
        _percentile(columns[int(len(columns) * 0.08) : int(len(columns) * 0.42)], 0.75),
        _percentile(columns[int(len(columns) * 0.58) : int(len(columns) * 0.92)], 0.75),
    )
    gutter = max(0.0, min(1.0, 1.0 - valley / max(side, 0.001)))
    # Sem texto de verdade nos lados (página de título, quase vazia), o
    # vale vazio não prova nada: a evidência da dobra perde força e quem
    # decide é a sombra da lombada com a proporção.
    if side < 0.015:
        gutter *= side / 0.015
    shadow = max(0.0, min(1.0, _spine_shadow_depth(gray) / 40))
    aspect = max(0.0, min(1.0, (ratio - 1.05) / 0.35))

    score = 0.65 * gutter + 0.20 * shadow + 0.15 * aspect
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
    """Encontra a dobra perto do centro: o meio da faixa sem texto.

    Parte da janela mais vazia e expande para os lados enquanto as colunas
    continuarem quase sem tinta; o corte fica no centro dessa faixa, entre
    os dois blocos de texto (a sombra sólida da lombada conta como faixa).
    """
    width = image.width
    gray = _analysis_gray(image, max_width=800)
    columns = _column_ink(_ink_mask(gray))
    # Suaviza para um traço isolado não quebrar a faixa.
    smoothed = [
        sum(columns[max(0, x - 2) : x + 3]) / len(columns[max(0, x - 2) : x + 3])
        for x in range(len(columns))
    ]
    valley, window_x = _valley(smoothed)
    side = max(
        _percentile(smoothed[int(len(smoothed) * 0.08) : int(len(smoothed) * 0.42)], 0.75),
        _percentile(smoothed[int(len(smoothed) * 0.58) : int(len(smoothed) * 0.92)], 0.75),
    )
    level = max(0.01, valley + side * 0.15)
    center = window_x + max(4, int(len(smoothed) * 0.04)) // 2
    left = center
    while left > int(len(smoothed) * 0.35) and smoothed[left - 1] <= level:
        left -= 1
    right = center
    while right < int(len(smoothed) * 0.65) and smoothed[right + 1] <= level:
        right += 1
    gutter = (left + right) // 2
    gutter = max(int(len(smoothed) * 0.40), min(int(len(smoothed) * 0.60), gutter))
    return int(gutter * width / len(smoothed))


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
    # Mesma máscara por contraste local: com limiar fixo, papel envelhecido
    # viraria tinta inteira e a projeção não diria nada.
    mask = _ink_mask(small)

    def score(angle: float) -> float:
        rotated = mask.rotate(angle, resample=Image.BILINEAR, fillcolor=0)
        w, h = rotated.size
        rows = [value / 255 for value in rotated.resize((1, h), Image.BOX).tobytes()]
        mean = sum(rows) / max(len(rows), 1)
        return sum((r - mean) ** 2 for r in rows) * w

    angles = [a / 2 for a in range(-6, 7)]  # -3° a +3°
    best = max(angles, key=score)
    if abs(best) < 0.5:
        return image
    return image.rotate(best, resample=Image.BICUBIC, expand=False, fillcolor="white")


def _normalize_background(gray: Image.Image) -> Image.Image:
    """Divide a página pelo fundo local estimado: o papel vira branco.

    Papel envelhecido/amarelado e gradiente de luz deixam o fundo escuro e
    irregular, e o OCR confunde mancha com tinta. Estimando o fundo (a
    página bem borrada) e dividindo por ele, o papel fica branco uniforme
    e só o texto continua escuro. Medido num scan envelhecido real:
    confiança média do OCR subiu de ~88 para ~92-99 e as palavras reais
    em português de ~89% para ~91-93%, conforme o motor.
    """
    import numpy as np

    width, height = gray.size
    background = gray.resize(
        (max(8, width // 12), max(8, height // 12)), Image.BILINEAR
    ).resize((width, height), Image.BILINEAR)
    background = background.filter(ImageFilter.GaussianBlur(8))
    page = np.asarray(gray, dtype=np.float32)
    base = np.maximum(np.asarray(background, dtype=np.float32), 1.0)
    normalized = np.clip(255.0 * page / base, 0, 255).astype("uint8")
    return Image.fromarray(normalized)


def preprocess(image: Image.Image) -> Image.Image:
    """Prepara a página para o OCR: endireita, branqueia o papel, amplia."""
    img = ImageOps.exif_transpose(image).convert("RGB")
    img = _deskew(img)
    gray = _normalize_background(img.convert("L"))
    width, height = gray.size
    if width < 1600:
        scale = 1600 / width
        gray = gray.resize((1600, int(height * scale)), Image.LANCZOS)
    elif width > 3000:
        scale = 3000 / width
        gray = gray.resize((3000, int(height * scale)), Image.LANCZOS)
    gray = gray.filter(ImageFilter.UnsharpMask(radius=2, percent=80, threshold=2))
    return gray.convert("RGB")
