"""Trabalhos de conversão: upload, análise, OCR, revisão e exportação."""

from __future__ import annotations

import io
import json
import os
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pymupdf
from PIL import Image, ImageOps

from .epub import build_epub, build_txt, group_chapters, make_cover
from .image_ops import analyze_layout, preprocess, split_spread
from .ocr import OcrUnavailable, default_engine
from .text_ops import clean_page_text, detect_chapter, remove_repeated_headers

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}
MAX_PAGES = 1000


def data_dir() -> Path:
    return Path(os.environ.get("FOLHEIA_DATA", "data")).resolve()


class JobStore:
    def __init__(self, engine=None) -> None:
        self.engine = engine or default_engine()
        self.jobs: dict[str, dict] = {}
        self.lock = threading.Lock()
        self._load_existing()

    # ---------- persistência ----------
    def _job_dir(self, job_id: str) -> Path:
        return data_dir() / "jobs" / job_id

    def _save(self, job: dict) -> None:
        directory = self._job_dir(job["id"])
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "job.json").write_text(
            json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def _load_existing(self) -> None:
        base = data_dir() / "jobs"
        if not base.exists():
            return
        for path in base.glob("*/job.json"):
            try:
                job = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if job.get("status") == "processing":
                job["status"] = "error"
                job["error"] = "Processamento interrompido. Rode o OCR de novo."
            self.jobs[job["id"]] = job

    def get(self, job_id: str) -> dict | None:
        return self.jobs.get(job_id)

    # ---------- criação / análise ----------
    def create_job(
        self,
        files: list[tuple[str, bytes]],
        title: str,
        author: str,
        language: str,
        layout_mode: str,
        use_first_page_as_cover: bool,
    ) -> dict:
        job_id = uuid.uuid4().hex[:12]
        directory = self._job_dir(job_id)
        pages_dir = directory / "source-pages"
        pages_dir.mkdir(parents=True, exist_ok=True)

        source_pages: list[dict] = []
        for filename, content in files:
            suffix = Path(filename).suffix.lower()
            if suffix == ".pdf":
                images = self._pdf_to_images(content, filename)
            elif suffix in IMAGE_SUFFIXES:
                images = [(filename, self._open_image(content, filename))]
            else:
                raise ValueError(
                    f"Arquivo não suportado: {filename}. "
                    "Envie PDF ou imagens (JPG, PNG, WEBP, TIFF)."
                )
            for source_name, image in images:
                if len(source_pages) >= MAX_PAGES:
                    raise ValueError(f"Limite de {MAX_PAGES} páginas por livro.")
                index = len(source_pages)
                page_id = f"p{index + 1:04d}"
                image_path = pages_dir / f"{page_id}.jpg"
                image.convert("RGB").save(image_path, quality=90)
                decision = analyze_layout(image)
                layout = (
                    decision.layout if layout_mode == "auto" else layout_mode
                )
                source_pages.append(
                    {
                        "id": page_id,
                        "index": index,
                        "source_name": source_name,
                        "width": image.width,
                        "height": image.height,
                        "detected_layout": decision.layout,
                        "layout": layout,
                        "confidence": decision.confidence,
                        "reason": decision.reason,
                        "discarded": False,
                        "image_path": str(image_path),
                    }
                )
        if not source_pages:
            raise ValueError("Nenhuma página encontrada nos arquivos enviados.")

        job = {
            "id": job_id,
            "title": title.strip() or "Livro sem título",
            "author": author.strip(),
            "language": language,
            "layout_mode": layout_mode,
            "use_first_page_as_cover": use_first_page_as_cover,
            "status": "analyzed",  # analyzed -> processing -> review -> exported
            "progress": 0,
            "message": "Páginas analisadas. Confira uma/duas páginas e rode o OCR.",
            "error": "",
            "created_at": datetime.now(UTC).isoformat(),
            "source_pages": source_pages,
            "book_pages": [],
            "exports": {},
        }
        with self.lock:
            self.jobs[job_id] = job
            self._save(job)
        return job

    def _pdf_to_images(self, content: bytes, filename: str):
        try:
            document = pymupdf.open(stream=content, filetype="pdf")
        except Exception as exc:  # PDF corrompido/protegido
            raise ValueError(f"Não consegui abrir o PDF {filename}: {exc}") from exc
        images = []
        for number, page in enumerate(document, start=1):
            pixmap = page.get_pixmap(dpi=250)
            image = Image.open(io.BytesIO(pixmap.tobytes("png")))
            images.append((f"{filename} — página {number}", image))
        return images

    def _open_image(self, content: bytes, filename: str) -> Image.Image:
        try:
            image = Image.open(io.BytesIO(content))
            image.load()
        except Exception as exc:
            raise ValueError(f"Não consegui abrir a imagem {filename}.") from exc
        return ImageOps.exif_transpose(image)

    # ---------- correção manual ----------
    def set_page_layout(
        self,
        job: dict,
        page_id: str,
        layout: str | None = None,
        discarded: bool | None = None,
    ) -> dict:
        if layout is not None and layout not in {"single", "spread"}:
            raise ValueError("Layout deve ser 'single' ou 'spread'.")
        for page in job["source_pages"]:
            if page["id"] == page_id:
                if layout is not None:
                    page["layout"] = layout
                if discarded is not None:
                    page["discarded"] = discarded
                self._save(job)
                return page
        raise KeyError(page_id)

    def set_all_layouts(self, job: dict, layout: str) -> None:
        if layout not in {"single", "spread", "auto"}:
            raise ValueError("Layout inválido.")
        for page in job["source_pages"]:
            page["layout"] = page["detected_layout"] if layout == "auto" else layout
        job["layout_mode"] = layout
        self._save(job)

    # ---------- OCR ----------
    def start_processing(self, job: dict) -> None:
        if job["status"] == "processing":
            return
        if all(p.get("discarded") for p in job["source_pages"]):
            raise ValueError(
                "Todas as páginas estão descartadas. Restaure pelo menos uma "
                "para rodar o OCR."
            )
        job["status"] = "processing"
        job["progress"] = 0
        job["error"] = ""
        job["message"] = "Lendo as páginas…"
        self._save(job)
        thread = threading.Thread(target=self._process, args=(job,), daemon=True)
        thread.start()

    def _process(self, job: dict) -> None:
        try:
            book_pages: list[dict] = []
            active = [p for p in job["source_pages"] if not p.get("discarded")]
            total = len(active)
            for done, source in enumerate(active, start=1):
                image = Image.open(source["image_path"])
                if source["layout"] == "spread":
                    left, right = split_spread(image)
                    halves = [("esquerda", left), ("direita", right)]
                else:
                    halves = [("única", image)]
                for side, half in halves:
                    result = self.engine.recognize(
                        preprocess(half), job["language"]
                    )
                    book_pages.append(
                        {
                            "index": len(book_pages),
                            "source_page_id": source["id"],
                            "source_name": source["source_name"],
                            "side": side,
                            "text": clean_page_text(result.text),
                            "chapter": "",
                            "confidence": result.confidence,
                            "discarded": False,
                        }
                    )
                job["progress"] = round(done / total * 100)
                job["message"] = f"Lendo as páginas… {done} de {total}"
                self._save(job)

            texts = remove_repeated_headers([p["text"] for p in book_pages])
            for page, text in zip(book_pages, texts):
                chapter, rest = detect_chapter(text)
                page["chapter"] = chapter
                page["text"] = rest
            job["book_pages"] = book_pages
            job["status"] = "review"
            job["progress"] = 100
            job["message"] = (
                f"OCR concluído: {len(book_pages)} páginas de livro. "
                "Revise o texto e baixe o EPUB."
            )
        except (OcrUnavailable, RuntimeError, ValueError) as exc:
            job["status"] = "error"
            job["error"] = str(exc)
            job["message"] = "O OCR não conseguiu concluir."
        self._save(job)

    # ---------- revisão / exportação ----------
    def update_book_page(
        self,
        job: dict,
        index: int,
        text: str,
        chapter: str,
        discarded: bool | None = None,
    ) -> dict:
        for page in job["book_pages"]:
            if page["index"] == index:
                page["text"] = text
                page["chapter"] = chapter.strip()
                if discarded is not None:
                    page["discarded"] = discarded
                self._save(job)
                return page
        raise KeyError(index)

    def export(self, job: dict) -> dict:
        if not job["book_pages"]:
            raise ValueError("Rode o OCR antes de exportar.")
        kept = [p for p in job["book_pages"] if not p.get("discarded")]
        if not kept:
            raise ValueError(
                "Todas as páginas estão descartadas. Restaure pelo menos uma "
                "para gerar o EPUB."
            )
        chapters = group_chapters(kept, job["title"])
        cover = self._cover_bytes(job)
        directory = self._job_dir(job["id"])
        epub_bytes = build_epub(
            job["title"], job["author"], job["language"], chapters, cover
        )
        txt = build_txt(job["title"], job["author"], chapters)
        safe = "".join(
            ch if ch.isalnum() or ch in " -_" else "-" for ch in job["title"]
        ).strip() or "livro"
        epub_path = directory / f"{safe}.epub"
        txt_path = directory / f"{safe}.txt"
        epub_path.write_bytes(epub_bytes)
        txt_path.write_text(txt, encoding="utf-8")
        job["exports"] = {
            "epub": {"filename": epub_path.name, "path": str(epub_path)},
            "txt": {"filename": txt_path.name, "path": str(txt_path)},
            "chapters": [c.title for c in chapters],
            "kept_pages": len(kept),
            "discarded_pages": len(job["book_pages"]) - len(kept),
        }
        job["status"] = "exported"
        job["message"] = "EPUB e TXT prontos para baixar."
        self._save(job)
        return job["exports"]

    def _cover_bytes(self, job: dict) -> bytes:
        candidates = [p for p in job["source_pages"] if not p.get("discarded")]
        if job.get("use_first_page_as_cover") and candidates:
            first = candidates[0]
            image = Image.open(first["image_path"]).convert("RGB")
            if first["layout"] == "spread":
                # Num livro aberto a capa da frente fica à direita.
                image = split_spread(image)[1]
            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=88)
            return buffer.getvalue()
        return make_cover(job["title"], job["author"])


def public_job(job: dict) -> dict:
    """Versão do trabalho sem caminhos internos do servidor."""
    return {
        **{k: v for k, v in job.items() if k not in {"source_pages", "exports"}},
        "source_pages": [
            {k: v for k, v in page.items() if k != "image_path"}
            for page in job["source_pages"]
        ],
        "exports": {
            key: ({"filename": value["filename"]} if isinstance(value, dict) and "filename" in value else value)
            for key, value in job.get("exports", {}).items()
        },
    }
