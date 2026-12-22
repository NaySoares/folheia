"""Qualidade do OCR em página envelhecida com texto conhecido.

O teste que faltava: os sintéticos de fundo branco passavam enquanto o
scan real envelhecido saía ilegível. Aqui a página é amarelada, com
sombra de lombada e leve inclinação, e a acurácia de palavras tem piso.
"""

import re
import unicodedata
from collections import Counter

import pytest

from app.image_ops import preprocess, split_spread
from app.ocr import RapidEngine, TesseractEngine
from tests.conftest import TEXTO_SINTETICO, make_aged_text_spread


def _words(text: str) -> list[str]:
    normalized = unicodedata.normalize("NFC", text).lower()
    return re.findall(r"[a-zà-öø-ÿ]+", normalized)


def _word_accuracy(reference: str, got: str) -> float:
    ref, out = _words(reference), _words(got)
    exact = sum((Counter(ref) & Counter(out)).values())
    return exact / max(len(ref), 1)


def _run_spread(engine) -> str:
    left, right = split_spread(make_aged_text_spread())
    return (
        engine.recognize(preprocess(left), "por").text
        + "\n"
        + engine.recognize(preprocess(right), "por").text
    )


@pytest.mark.skipif(
    not RapidEngine().available(), reason="RapidOCR não instalado neste ambiente"
)
def test_rapidocr_pagina_envelhecida_legivel():
    accuracy = _word_accuracy(TEXTO_SINTETICO * 2, _run_spread(RapidEngine()))
    assert accuracy >= 0.90, f"acurácia de palavras {accuracy:.1%}"


@pytest.mark.skipif(
    not TesseractEngine().available(),
    reason="Tesseract não instalado neste ambiente",
)
def test_tesseract_reserva_pagina_envelhecida_legivel():
    engine = TesseractEngine()
    if "por" not in engine.languages():
        pytest.skip("Pacote de português do Tesseract ausente")
    accuracy = _word_accuracy(TEXTO_SINTETICO * 2, _run_spread(engine))
    assert accuracy >= 0.85, f"acurácia de palavras {accuracy:.1%}"
