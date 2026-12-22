import io
import shutil
import time

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app import main
from app.ocr import OcrResult
from tests.conftest import make_page, make_spread


class FakeEngine:
    name = "fake"
    calls = 0

    def available(self):
        return True

    def languages(self):
        return ["por"]

    def recognize(self, image, language="por"):
        FakeEngine.calls += 1
        # Página esquerda/direita distinguíveis pela ordem das chamadas.
        return OcrResult(
            text=f"Capítulo {FakeEngine.calls}\n\nTexto sintético {FakeEngine.calls}.",
            confidence=0.97,
        )


@pytest.fixture()
def client(monkeypatch):
    FakeEngine.calls = 0
    monkeypatch.setattr(main.store, "engine", FakeEngine())
    return TestClient(main.app)


def _png(image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _wait_review(client, job_id):
    for _ in range(100):
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in {"review", "error"}:
            return job
        time.sleep(0.05)
    raise AssertionError("OCR não concluiu a tempo")


def test_fluxo_completo_duas_paginas_e_correcao_manual(client):
    response = client.post(
        "/api/jobs",
        files=[
            ("files", ("aberto.png", _png(make_spread()), "image/png")),
            ("files", ("simples.png", _png(make_page()), "image/png")),
        ],
        data={"title": "Livro Sintético", "author": "Teste", "layout_mode": "auto"},
    )
    assert response.status_code == 200, response.text
    job = response.json()
    assert [p["layout"] for p in job["source_pages"]] == ["spread", "single"]
    assert "image_path" not in job["source_pages"][0]

    # Correção manual: a página simples passa a ser tratada como dupla e volta.
    page_id = job["source_pages"][1]["id"]
    job = client.patch(
        f"/api/jobs/{job['id']}/pages/{page_id}", json={"layout": "spread"}
    ).json()
    assert job["source_pages"][1]["layout"] == "spread"
    job = client.patch(
        f"/api/jobs/{job['id']}/pages/{page_id}", json={"layout": "single"}
    ).json()
    assert job["source_pages"][1]["layout"] == "single"

    client.post(f"/api/jobs/{job['id']}/process")
    job = _wait_review(client, job["id"])
    assert job["status"] == "review", job
    # 1 imagem dupla (esquerda+direita) + 1 simples = 3 páginas de livro.
    assert [p["side"] for p in job["book_pages"]] == ["esquerda", "direita", "única"]
    assert job["book_pages"][0]["chapter"] == "Capítulo 1"

    # Revisão manual do texto antes de exportar.
    client.patch(
        f"/api/jobs/{job['id']}/book-pages/0",
        json={"text": "Texto revisado à mão.", "chapter": "Abertura"},
    )
    job = client.post(f"/api/jobs/{job['id']}/export").json()
    assert job["status"] == "exported"
    epub = client.get(f"/api/jobs/{job['id']}/download/epub")
    assert epub.status_code == 200
    assert epub.content[:2] == b"PK"
    txt = client.get(f"/api/jobs/{job['id']}/download/txt").text
    assert "Texto revisado à mão." in txt


def test_pdf_escaneado_vira_paginas(client):
    spread = make_spread()
    buffer = io.BytesIO()
    spread.save(buffer, format="PDF")
    response = client.post(
        "/api/jobs",
        files=[("files", ("livro.pdf", buffer.getvalue(), "application/pdf"))],
        data={"title": "PDF Sintético", "layout_mode": "auto"},
    )
    assert response.status_code == 200, response.text
    job = response.json()
    assert len(job["source_pages"]) == 1
    assert job["source_pages"][0]["layout"] == "spread"


def test_arquivo_nao_suportado(client):
    response = client.post(
        "/api/jobs",
        files=[("files", ("nota.docx", b"abc", "application/octet-stream"))],
        data={"title": "X"},
    )
    assert response.status_code == 422


@pytest.mark.skipif(
    shutil.which("tesseract") is None, reason="Tesseract não instalado neste ambiente"
)
def test_ocr_real_imagem_sintetica():
    from app.image_ops import preprocess
    from app.ocr import TesseractEngine

    engine = TesseractEngine()
    if "por" not in engine.languages():
        pytest.skip("Pacote de português do Tesseract ausente")
    image = Image.new("RGB", (2200, 600), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=72)
    draw.text(
        (60, 220),
        "Folheia transforma pagina em livro",
        fill="black",
        font=font,
    )
    result = engine.recognize(preprocess(image), "por")
    assert "Folheia" in result.text


def test_descartar_antes_do_ocr_e_na_revisao(client):
    response = client.post(
        "/api/jobs",
        files=[
            ("files", ("orelha.png", _png(make_page()), "image/png")),
            ("files", ("aberto.png", _png(make_spread()), "image/png")),
        ],
        data={"title": "Livro Sintético", "layout_mode": "auto"},
    )
    job = response.json()
    orelha_id = job["source_pages"][0]["id"]

    # Descartar antes do OCR: a orelha nem é lida.
    job = client.patch(
        f"/api/jobs/{job['id']}/pages/{orelha_id}", json={"discarded": True}
    ).json()
    assert job["source_pages"][0]["discarded"] is True
    client.post(f"/api/jobs/{job['id']}/process")
    job = _wait_review(client, job["id"])
    assert [p["side"] for p in job["book_pages"]] == ["esquerda", "direita"]

    # Descartar na revisão: sai do EPUB e do TXT; restaurar traz de volta.
    job = client.patch(
        f"/api/jobs/{job['id']}/book-pages/0",
        json={
            "text": job["book_pages"][0]["text"],
            "chapter": "",
            "discarded": True,
        },
    ).json()
    assert job["book_pages"][0]["discarded"] is True
    job = client.post(f"/api/jobs/{job['id']}/export").json()
    assert job["exports"]["kept_pages"] == 1
    assert job["exports"]["discarded_pages"] == 1
    txt = client.get(f"/api/jobs/{job['id']}/download/txt").text
    assert "Texto sintético 1" not in txt
    assert "Texto sintético 2" in txt

    job = client.patch(
        f"/api/jobs/{job['id']}/book-pages/0",
        json={
            "text": job["book_pages"][0]["text"],
            "chapter": "",
            "discarded": False,
        },
    ).json()
    assert job["book_pages"][0]["discarded"] is False
    job = client.post(f"/api/jobs/{job['id']}/export").json()
    assert job["exports"]["kept_pages"] == 2
    txt = client.get(f"/api/jobs/{job['id']}/download/txt").text
    assert "Texto sintético 1" in txt


def test_tudo_descartado_nao_processa_nem_exporta(client):
    response = client.post(
        "/api/jobs",
        files=[("files", ("simples.png", _png(make_page()), "image/png"))],
        data={"title": "Livro Sintético", "layout_mode": "auto"},
    )
    job = response.json()
    page_id = job["source_pages"][0]["id"]
    client.patch(
        f"/api/jobs/{job['id']}/pages/{page_id}", json={"discarded": True}
    )
    response = client.post(f"/api/jobs/{job['id']}/process")
    assert response.status_code == 422
