import io
import xml.etree.ElementTree as ET
import zipfile

from app.epub import build_epub, build_txt, group_chapters
from app.text_ops import clean_page_text, detect_chapter, remove_repeated_headers


def test_limpeza_hifen_e_numero_pagina():
    text = "— 16 —\nA his-\ntória continua aqui.\n\nOutro parágrafo.\n— 16 —"
    cleaned = clean_page_text(text)
    assert "história continua" in cleaned
    assert "16" not in cleaned
    assert "\n\n" in cleaned


def test_remove_cabecalho_repetido():
    pages = [
        f"MEU LIVRO\n\nTexto da página {i} com conteúdo próprio."
        for i in range(6)
    ]
    cleaned = remove_repeated_headers(pages)
    assert all("MEU LIVRO" not in page for page in cleaned)
    assert all("conteúdo próprio" in page for page in cleaned)


def test_detecta_capitulo():
    chapter, rest = detect_chapter("Capítulo 3\n\nEra uma vez uma página.")
    assert chapter == "Capítulo 3"
    assert rest.startswith("Era uma vez")
    chapter, _ = detect_chapter("Texto comum sem título de capítulo aqui.")
    assert chapter == ""


def _sample_chapters():
    pages = [
        {"chapter": "Capítulo 1", "text": "Primeiro parágrafo.\n\nSegundo."},
        {"chapter": "", "text": "Continuação do capítulo um."},
        {"chapter": "Capítulo 2", "text": "Começo do dois."},
    ]
    return group_chapters(pages, "Livro de Teste")


def test_epub_valido_estrutura():
    chapters = _sample_chapters()
    assert [c.title for c in chapters] == ["Capítulo 1", "Capítulo 2"]
    data = build_epub("Livro de Teste", "Autora", "por", chapters, b"\xff\xd8fake")
    with zipfile.ZipFile(io.BytesIO(data)) as epub:
        names = epub.namelist()
        assert names[0] == "mimetype"
        assert epub.read("mimetype") == b"application/epub+zip"
        assert epub.getinfo("mimetype").compress_type == zipfile.ZIP_STORED
        for name in ["META-INF/container.xml", "OEBPS/content.opf", "OEBPS/nav.xhtml"]:
            ET.fromstring(epub.read(name))  # XML bem-formado
        chapter = epub.read("OEBPS/chapter-001.xhtml").decode()
        assert "Primeiro parágrafo." in chapter
        assert "Continuação do capítulo um." in chapter
        nav = epub.read("OEBPS/nav.xhtml").decode()
        assert "Capítulo 2" in nav


def test_txt_com_capitulos():
    txt = build_txt("Livro de Teste", "Autora", _sample_chapters())
    assert "Capítulo 1" in txt and "Começo do dois." in txt
