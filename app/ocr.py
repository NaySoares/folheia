"""Motor de OCR: Tesseract (pronto, leve, roda local) com português."""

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
