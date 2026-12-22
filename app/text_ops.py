"""Limpeza do texto do OCR e detecção de capítulos."""

from __future__ import annotations

import re
from collections import Counter

_PAGE_NUMBER = re.compile(r"^[-–—\s]*\d{1,4}[-–—\s]*$")
_CHAPTER = re.compile(
    r"^(cap[ií]tulo|parte|livro)\s+([0-9]+|[ivxlcdm]+)\b.*$",
    re.IGNORECASE,
)
_ROMAN_ONLY = re.compile(r"^[IVXLCDM]{1,7}$")


def _is_page_number(line: str) -> bool:
    return bool(_PAGE_NUMBER.match(line.strip()))


def clean_page_text(text: str) -> str:
    """Limpeza de uma página: hífen de fim de linha, espaços, nº de página."""
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").split("\n")]
    # Remove número de página solto no topo/rodapé.
    while lines and (not lines[0].strip() or _is_page_number(lines[0])):
        lines.pop(0)
    while lines and (not lines[-1].strip() or _is_page_number(lines[-1])):
        lines.pop()

    paragraphs: list[str] = []
    current: list[str] = []
    for raw in lines:
        line = re.sub(r"\s+", " ", raw).strip()
        if not line:
            if current:
                paragraphs.append(" ".join(current))
                current = []
            continue
        if _is_page_number(line):
            continue
        if current and current[-1].endswith("-") and line[:1].islower():
            # Palavra quebrada na virada da linha: "his-" + "tória".
            current[-1] = current[-1][:-1] + line
        else:
            current.append(line)
    if current:
        paragraphs.append(" ".join(current))
    return "\n\n".join(p.strip() for p in paragraphs if p.strip())


def remove_repeated_headers(pages: list[str]) -> list[str]:
    """Remove cabeçalho/rodapé repetido (título do livro, nome do autor)
    quando a mesma primeira/última linha aparece em muitas páginas."""
    if len(pages) < 4:
        return pages

    def edge_lines(index: int) -> Counter:
        counter: Counter = Counter()
        for page in pages:
            lines = [line.strip() for line in page.split("\n") if line.strip()]
            if lines:
                counter[lines[index]] += 1
        return counter

    threshold = max(3, int(len(pages) * 0.4))
    repeated = {
        line
        for counter in (edge_lines(0), edge_lines(-1))
        for line, count in counter.items()
        if count >= threshold and len(line) <= 80
    }
    if not repeated:
        return pages

    cleaned = []
    for page in pages:
        lines = page.split("\n")
        while lines and lines[0].strip() in repeated:
            lines.pop(0)
            while lines and not lines[0].strip():
                lines.pop(0)
        while lines and lines[-1].strip() in repeated:
            lines.pop()
            while lines and not lines[-1].strip():
                lines.pop()
        cleaned.append("\n".join(lines).strip())
    return cleaned


def detect_chapter(text: str) -> tuple[str, str]:
    """Se a página abre um capítulo, devolve (título, texto sem o título).

    Reconhece "Capítulo 3", "Parte II" e título curto em maiúsculas ou
    numeral romano isolado na primeira linha.
    """
    lines = text.split("\n")
    first = next((line.strip() for line in lines if line.strip()), "")
    if not first or len(first) > 90:
        return "", text
    is_chapter = bool(_CHAPTER.match(first)) or bool(_ROMAN_ONLY.match(first))
    is_caps_title = (
        first == first.upper()
        and any(ch.isalpha() for ch in first)
        and len(first.split()) <= 8
    )
    if not (is_chapter or is_caps_title):
        return "", text
    rest = text.split(first, 1)[1].lstrip("\n ")
    # Um título em maiúsculas só vira capítulo se houver texto depois.
    if is_caps_title and not is_chapter and not rest:
        return "", text
    title = first.title() if first == first.upper() else first
    return title, rest
