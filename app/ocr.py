"""Motores de OCR locais.

Principal: RapidOCR (PP-OCRv5, modelo latino) rodando em ONNX — rede
neural moderna de detecção+reconhecimento, bem mais robusta que o
Tesseract em scan envelhecido/amarelado. Medido no mesmo scan real
(páginas duplas divididas, papel branqueado): palavras reais em
português (dicionário Hunspell pt-BR) 92,5% contra 91,1% do Tesseract,
confiança média 0,99 contra 0,92, e nas páginas iniciais a diferença
foi maior (ex.: 96% contra 76% numa página). O Tesseract continua como
reserva quando o RapidOCR não está instalado.
"""

from __future__ import annotations

import csv
import io
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image


class OcrUnavailable(RuntimeError):
    pass


@dataclass
class OcrResult:
    text: str
    confidence: float | None


class TesseractEngine:
    name = "tesseract"

    def available(self) -> bool:
        return shutil.which("tesseract") is not None

    def languages(self) -> list[str]:
        if not self.available():
            return []
        try:
            out = subprocess.run(
                ["tesseract", "--list-langs"],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return []
        lines = (out.stdout + out.stderr).splitlines()
        return [line.strip() for line in lines[1:] if line.strip()]

    def recognize(self, image: Image.Image, language: str = "por") -> OcrResult:
        if not self.available():
            raise OcrUnavailable(
                "Tesseract não encontrado. Rode com Docker Compose "
                "(docker compose up) ou instale tesseract-ocr e o pacote "
                "de português (tesseract-ocr-por)."
            )
        if language not in self.languages():
            raise OcrUnavailable(
                f"Idioma '{language}' não instalado no Tesseract. "
                "Com Docker Compose ele já vem pronto."
            )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "page.png"
            image.save(path)
            proc = subprocess.run(
                [
                    "tesseract",
                    str(path),
                    "stdout",
                    "-l",
                    language,
                    "--psm",
                    "6",
                    "tsv",
                ],
                capture_output=True,
                text=True,
                timeout=300,
                check=False,
            )
        if proc.returncode != 0:
            raise RuntimeError(f"Tesseract falhou: {proc.stderr.strip()[:300]}")
        return _parse_tsv(proc.stdout)


def _parse_tsv(tsv: str) -> OcrResult:
    """Reconstrói linhas/parágrafos e a confiança média a partir do TSV."""
    reader = csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE)
    lines: dict[tuple, list[str]] = {}
    order: list[tuple] = []
    confidences: list[float] = []
    for row in reader:
        word = (row.get("text") or "").strip()
        if not word:
            continue
        try:
            conf = float(row.get("conf") or -1)
        except ValueError:
            conf = -1
        if conf >= 0:
            confidences.append(conf)
        key = (
            row.get("block_num"),
            row.get("par_num"),
            row.get("line_num"),
        )
        if key not in lines:
            lines[key] = []
            order.append(key)
        lines[key].append(word)

    paragraphs: list[str] = []
    current_par: tuple | None = None
    current_lines: list[str] = []
    for key in order:
        par = key[:2]
        if current_par is not None and par != current_par:
            paragraphs.append("\n".join(current_lines))
            current_lines = []
        current_par = par
        current_lines.append(" ".join(lines[key]))
    if current_lines:
        paragraphs.append("\n".join(current_lines))

    confidence = (
        round(sum(confidences) / len(confidences) / 100, 3) if confidences else None
    )
    return OcrResult(text="\n\n".join(paragraphs), confidence=confidence)


class RapidEngine:
    """PP-OCRv5 latino via RapidOCR/ONNX. Modelos baixam na 1ª execução
    (no Docker já vêm pré-baixados na imagem)."""

    name = "rapidocr-ppocrv5-latin"

    def __init__(self) -> None:
        self._engine = None
        self._error: str | None = None

    def available(self) -> bool:
        try:
            import onnxruntime  # noqa: F401
            import rapidocr  # noqa: F401
        except ImportError:
            return False
        return True

    def languages(self) -> list[str]:
        # O modelo latino cobre português, inglês e espanhol (acentos incluídos).
        return ["por", "eng", "spa"] if self.available() else []

    def _load(self):
        if self._engine is None:
            if self._error:
                raise OcrUnavailable(self._error)
            try:
                from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR

                self._engine = RapidOCR(
                    params={
                        "Rec.lang_type": LangRec.LATIN,
                        "Rec.ocr_version": OCRVersion.PPOCRV5,
                        "Rec.model_type": ModelType.MOBILE,
                        "Det.ocr_version": OCRVersion.PPOCRV5,
                        "Det.model_type": ModelType.MOBILE,
                        # Sem o limite padrão (736), o detector encolhe a
                        # página e perde linhas; 2048 foi o melhor medido.
                        "Det.limit_side_len": 2048,
                        "Global.use_cls": False,
                    }
                )
            except Exception as exc:  # download de modelo, runtime etc.
                self._error = (
                    "Não consegui carregar o RapidOCR "
                    f"({type(exc).__name__}: {exc}). Rode com Docker Compose "
                    "para ele vir pronto, ou instale rapidocr e onnxruntime."
                )
                raise OcrUnavailable(self._error) from exc
        return self._engine

    def recognize(self, image: Image.Image, language: str = "por") -> OcrResult:
        if not self.available():
            raise OcrUnavailable(
                "RapidOCR não instalado. Rode com Docker Compose "
                "(docker compose up) para ele vir pronto."
            )
        import numpy as np

        engine = self._load()
        result = engine(np.asarray(image.convert("RGB")))
        return _rapid_result(result)


def _rapid_result(result) -> OcrResult:
    """Ordena as linhas detectadas (cima→baixo, esquerda→direita) e
    agrupa em parágrafos pelo respiro vertical entre linhas."""
    texts = list(getattr(result, "txts", None) or ())
    scores = list(getattr(result, "scores", None) or ())
    boxes = getattr(result, "boxes", None)
    lines = []
    for index, text in enumerate(texts):
        text = text.strip()
        if not text:
            continue
        if boxes is not None and index < len(boxes):
            box = boxes[index]
            top = min(point[1] for point in box)
            bottom = max(point[1] for point in box)
            left = min(point[0] for point in box)
        else:
            top = bottom = index * 20
            left = 0
        score = scores[index] if index < len(scores) else None
        lines.append((top, left, bottom, text, score))
    # Linhas na mesma altura (diferença menor que metade da altura típica)
    # ordenam pela esquerda; o resto, de cima para baixo.
    lines.sort(key=lambda line: (round(line[0] / 18), line[1]))

    paragraphs: list[list[str]] = []
    previous_bottom: float | None = None
    previous_height = 0.0
    for top, _left, bottom, text, _score in lines:
        height = max(bottom - top, 1.0)
        gap = top - previous_bottom if previous_bottom is not None else 0.0
        if previous_bottom is None or gap > max(previous_height, height) * 0.9:
            paragraphs.append([text])
        else:
            paragraphs[-1].append(text)
        previous_bottom = bottom
        previous_height = height

    confidences = [line[4] for line in lines if line[4] is not None]
    confidence = (
        round(sum(confidences) / len(confidences), 3) if confidences else None
    )
    text = "\n\n".join("\n".join(paragraph) for paragraph in paragraphs)
    return OcrResult(text=text, confidence=confidence)


class FallbackEngine:
    """RapidOCR primeiro; Tesseract de reserva se ele não estiver pronto."""

    def __init__(self) -> None:
        self._rapid = RapidEngine()
        self._tesseract = TesseractEngine()

    @property
    def name(self) -> str:
        return self._rapid.name if self._rapid.available() else self._tesseract.name

    def available(self) -> bool:
        return self._rapid.available() or self._tesseract.available()

    def languages(self) -> list[str]:
        if self._rapid.available():
            return self._rapid.languages()
        return self._tesseract.languages()

    def recognize(self, image: Image.Image, language: str = "por") -> OcrResult:
        if self._rapid.available():
            try:
                return self._rapid.recognize(image, language)
            except OcrUnavailable:
                if not self._tesseract.available():
                    raise
        return self._tesseract.recognize(image, language)


def default_engine() -> FallbackEngine:
    return FallbackEngine()
