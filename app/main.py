"""Folheia — API e interface web num serviço só."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel

from .jobs import JobStore, public_job

BASE = Path(__file__).resolve().parent.parent
MAX_FILE_BYTES = int(os.environ.get("FOLHEIA_MAX_FILE_MB", "150")) * 1024 * 1024

app = FastAPI(title="Folheia", description="OCR de PDF/fotos para EPUB")
store = JobStore()


class LayoutBody(BaseModel):
    layout: str | None = None
    discarded: bool | None = None


class BookPageBody(BaseModel):
    text: str
    chapter: str = ""
    discarded: bool | None = None


def _job_or_404(job_id: str) -> dict:
    job = store.get(job_id)
    if job is None:
        raise HTTPException(404, "Trabalho não encontrado.")
    return job


@app.get("/api/health")
def health() -> dict:
    return {
        "ok": True,
        "ocr_engine": store.engine.name,
        "ocr_available": store.engine.available(),
        "ocr_languages": store.engine.languages(),
    }


@app.post("/api/jobs")
async def create_job(
    files: Annotated[list[UploadFile], File()],
    title: Annotated[str, Form()] = "",
    author: Annotated[str, Form()] = "",
    language: Annotated[str, Form()] = "por",
    layout_mode: Annotated[str, Form()] = "auto",
    use_first_page_as_cover: Annotated[bool, Form()] = True,
) -> dict:
    if layout_mode not in {"auto", "single", "spread"}:
        raise HTTPException(422, "Modo de páginas inválido.")
    payload: list[tuple[str, bytes]] = []
    for upload in files:
        content = await upload.read()
        if len(content) > MAX_FILE_BYTES:
            raise HTTPException(
                413,
                f"{upload.filename} passa do limite de "
                f"{MAX_FILE_BYTES // (1024 * 1024)} MB por arquivo.",
            )
        payload.append((upload.filename or "arquivo", content))
    try:
        job = store.create_job(
            payload, title, author, language, layout_mode, use_first_page_as_cover
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return public_job(job)


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict:
    return public_job(_job_or_404(job_id))


@app.get("/api/jobs/{job_id}/pages/{page_id}/thumbnail")
def thumbnail(job_id: str, page_id: str) -> FileResponse:
    job = _job_or_404(job_id)
    for page in job["source_pages"]:
        if page["id"] == page_id:
            thumb = Path(page["image_path"]).with_suffix(".thumb.jpg")
            if not thumb.exists():
                image = Image.open(page["image_path"]).convert("RGB")
                image.thumbnail((520, 520))
                image.save(thumb, quality=82)
            return FileResponse(thumb, media_type="image/jpeg")
    raise HTTPException(404, "Página não encontrada.")


@app.patch("/api/jobs/{job_id}/pages/{page_id}")
def set_page_layout(job_id: str, page_id: str, body: LayoutBody) -> dict:
    job = _job_or_404(job_id)
    try:
        store.set_page_layout(job, page_id, body.layout, body.discarded)
    except (ValueError, KeyError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return public_job(job)


@app.patch("/api/jobs/{job_id}/layout")
def set_all_layouts(job_id: str, body: LayoutBody) -> dict:
    job = _job_or_404(job_id)
    try:
        store.set_all_layouts(job, body.layout)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return public_job(job)


@app.post("/api/jobs/{job_id}/process")
def process(job_id: str) -> dict:
    job = _job_or_404(job_id)
    try:
        store.start_processing(job)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return public_job(job)


@app.patch("/api/jobs/{job_id}/book-pages/{index}")
def update_book_page(job_id: str, index: int, body: BookPageBody) -> dict:
    job = _job_or_404(job_id)
    try:
        store.update_book_page(job, index, body.text, body.chapter, body.discarded)
    except KeyError as exc:
        raise HTTPException(404, "Página do livro não encontrada.") from exc
    return public_job(job)


@app.post("/api/jobs/{job_id}/export")
def export(job_id: str) -> dict:
    job = _job_or_404(job_id)
    try:
        store.export(job)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return public_job(job)


@app.get("/api/jobs/{job_id}/download/{kind}")
def download(job_id: str, kind: str) -> FileResponse:
    job = _job_or_404(job_id)
    info = job.get("exports", {}).get(kind)
    if not isinstance(info, dict) or not Path(info["path"]).exists():
        raise HTTPException(404, "Arquivo ainda não gerado.")
    media = "application/epub+zip" if kind == "epub" else "text/plain; charset=utf-8"
    return FileResponse(info["path"], media_type=media, filename=info["filename"])


app.mount("/", StaticFiles(directory=BASE / "static", html=True), name="static")
