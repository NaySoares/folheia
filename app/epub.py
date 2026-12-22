"""Montagem do EPUB (estrutura padrão, sem dependência extra) e do TXT."""

from __future__ import annotations

import html
import io
import uuid
import zipfile
from dataclasses import dataclass, field

from PIL import Image, ImageDraw


@dataclass
class Chapter:
    title: str
    paragraphs: list[str] = field(default_factory=list)


def group_chapters(book_pages: list[dict], book_title: str) -> list[Chapter]:
    chapters: list[Chapter] = []
    current: Chapter | None = None
    for page in book_pages:
        chapter_title = (page.get("chapter") or "").strip()
        if chapter_title or current is None:
            current = Chapter(title=chapter_title or book_title or "Início")
            chapters.append(current)
        text = (page.get("text") or "").strip()
        if text:
            current.paragraphs.extend(
                p.strip() for p in text.split("\n\n") if p.strip()
            )
    return [c for c in chapters if c.paragraphs] or [
        Chapter(title=book_title or "Livro", paragraphs=["(sem texto)"])
    ]


def make_cover(title: str, author: str) -> bytes:
    image = Image.new("RGB", (1200, 1800), (23, 61, 45))
    draw = ImageDraw.Draw(image)
    draw.rectangle([60, 60, 1140, 1740], outline=(214, 230, 218), width=4)
    # Quebra o título em linhas curtas com a fonte padrão ampliada via resize.
    words, lines, line = (title or "Livro").split(), [], ""
    for word in words:
        if len(line) + len(word) + 1 > 18 and line:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    if line:
        lines.append(line)
    text_layer = Image.new("RGBA", (560, 840), (0, 0, 0, 0))
    layer_draw = ImageDraw.Draw(text_layer)
    y = 180
    for item in lines[:6]:
        layer_draw.text((40, y), item, fill=(255, 255, 255, 255))
        y += 28
    if author:
        layer_draw.text((40, 760), author, fill=(214, 230, 218, 255))
    text_layer = text_layer.resize((1120, 1680), Image.NEAREST)
    image.paste(text_layer, (40, 60), text_layer)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=88)
    return buffer.getvalue()


def build_epub(
    title: str,
    author: str,
    language: str,
    chapters: list[Chapter],
    cover_jpeg: bytes | None = None,
) -> bytes:
    book_id = f"urn:uuid:{uuid.uuid4()}"
    lang = {"por": "pt-BR", "eng": "en", "spa": "es"}.get(language, "pt-BR")
    safe_title = html.escape(title or "Livro")
    safe_author = html.escape(author or "Autor desconhecido")

    chapter_files = []
    for index, chapter in enumerate(chapters, start=1):
        filename = f"chapter-{index:03d}.xhtml"
        paragraphs = "\n".join(
            f"    <p>{html.escape(p)}</p>" for p in chapter.paragraphs
        )
        content = f"""<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" lang="{lang}">
  <head><title>{html.escape(chapter.title)}</title></head>
  <body>
    <h1>{html.escape(chapter.title)}</h1>
{paragraphs}
  </body>
</html>
"""
        chapter_files.append((filename, chapter.title, content))

    manifest_items = "\n".join(
        f'    <item id="chap{ i }" href="{name}" media-type="application/xhtml+xml"/>'
        for i, (name, _, _) in enumerate(chapter_files, start=1)
    )
    spine_items = "\n".join(
        f'    <itemref idref="chap{i}"/>'
        for i in range(1, len(chapter_files) + 1)
    )
    cover_meta = ""
    cover_item = ""
    if cover_jpeg:
        cover_meta = '    <meta name="cover" content="cover-image"/>\n'
        cover_item = (
            '    <item id="cover-image" href="cover.jpg" '
            'media-type="image/jpeg" properties="cover-image"/>\n'
        )

    opf = f"""<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" unique-identifier="bookid" version="3.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="bookid">{book_id}</dc:identifier>
    <dc:title>{safe_title}</dc:title>
    <dc:creator>{safe_author}</dc:creator>
    <dc:language>{lang}</dc:language>
{cover_meta}    <meta property="dcterms:modified">2026-01-01T00:00:00Z</meta>
  </metadata>
  <manifest>
    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
{cover_item}{manifest_items}
  </manifest>
  <spine>
{spine_items}
  </spine>
</package>
"""
    nav_links = "\n".join(
        f'        <li><a href="{name}">{html.escape(chapter_title)}</a></li>'
        for name, chapter_title, _ in chapter_files
    )
    nav = f"""<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="{lang}">
  <head><title>Sumário</title></head>
  <body>
    <nav epub:type="toc">
      <h1>Sumário</h1>
      <ol>
{nav_links}
      </ol>
    </nav>
  </body>
</html>
"""
    container = """<?xml version="1.0" encoding="utf-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
"""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as epub:
        # O mimetype precisa ser o primeiro arquivo e sem compressão.
        epub.writestr(
            zipfile.ZipInfo("mimetype"),
            "application/epub+zip",
            compress_type=zipfile.ZIP_STORED,
        )
        epub.writestr("META-INF/container.xml", container, zipfile.ZIP_DEFLATED)
        epub.writestr("OEBPS/content.opf", opf, zipfile.ZIP_DEFLATED)
        epub.writestr("OEBPS/nav.xhtml", nav, zipfile.ZIP_DEFLATED)
        if cover_jpeg:
            epub.writestr("OEBPS/cover.jpg", cover_jpeg, zipfile.ZIP_DEFLATED)
        for name, _, content in chapter_files:
            epub.writestr(f"OEBPS/{name}", content, zipfile.ZIP_DEFLATED)
    return buffer.getvalue()


def build_txt(title: str, author: str, chapters: list[Chapter]) -> str:
    parts = [title or "Livro"]
    if author:
        parts.append(author)
    for chapter in chapters:
        parts.append(f"\n\n{chapter.title}\n")
        parts.extend(chapter.paragraphs)
    return "\n\n".join(parts).strip() + "\n"
