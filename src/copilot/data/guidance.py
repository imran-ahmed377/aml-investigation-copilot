"""Split a FINTRAC guidance page into chunks: one indicator (list item) per chunk.

Generic on purpose: headings set the section, list items and long paragraphs
become chunks. Check the result against the live pages before you embed them.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from bs4 import BeautifulSoup

MIN_ITEM_CHARS = 30
MIN_PARAGRAPH_CHARS = 120


@dataclass(frozen=True)
class GuidanceChunk:
    chunk_id: str
    source_url: str
    title: str
    section: str | None
    text: str


def _chunk_id(url: str, text: str) -> str:
    return hashlib.sha1(f"{url}\n{text}".encode()).hexdigest()[:16]


def chunk_html(html: str, source_url: str) -> list[GuidanceChunk]:
    soup = BeautifulSoup(html, "html.parser")
    h1 = soup.find("h1")
    title = h1.get_text(" ", strip=True) if h1 else source_url
    root = soup.find("main") or soup.body or soup
    section: str | None = None
    chunks: list[GuidanceChunk] = []
    seen: set[str] = set()
    for element in root.find_all(["h2", "h3", "h4", "li", "p"]):
        text = element.get_text(" ", strip=True)
        if element.name in ("h2", "h3", "h4"):
            section = text
            continue
        if element.name == "li" and element.find_parent("li") is not None:
            continue  # nested items are already inside their parent's text
        if element.name == "p" and (
            element.find_parent("li") is not None or len(text) < MIN_PARAGRAPH_CHARS
        ):
            continue
        if len(text) < MIN_ITEM_CHARS or text in seen:
            continue
        seen.add(text)
        chunks.append(
            GuidanceChunk(
                chunk_id=_chunk_id(source_url, text),
                source_url=source_url,
                title=title,
                section=section,
                text=text,
            )
        )
    return chunks
