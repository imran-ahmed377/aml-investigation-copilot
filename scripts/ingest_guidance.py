"""Fetch FINTRAC guidance, split it into one-indicator chunks, embed and store them.

    python scripts/ingest_guidance.py            # fetch, embed, write to pgvector
    python scripts/ingest_guidance.py --dry-run  # fetch and chunk only; prints a sample

Needs the `data` and `rag` extras. Check the chunks against the live pages: the
chunker is generic, and page layouts change.
"""

from __future__ import annotations

import argparse

import httpx
import psycopg

from copilot.config import get_settings
from copilot.data.guidance import GuidanceChunk, chunk_html
from copilot.data.vectors import vector_literal

# The two FINTRAC (Canada's financial intelligence unit) pages we index: the money laundering
# indicators, and the guidance on suspicious transaction reports (STR).
SOURCES = [
    "https://fintrac-canafe.canada.ca/guidance-directives/transaction-operation/"
    "indicators-indicateurs/fin_mltf-eng",
    "https://fintrac-canafe.canada.ca/guidance-directives/transaction-operation/str-dod/"
    "str-dod-eng",
]


# Download each page and split it into chunks (copilot/data/guidance.py does the splitting).
# raise_for_status() stops with an error if the page could not be loaded (e.g. 404).
def fetch_chunks() -> list[GuidanceChunk]:
    chunks: list[GuidanceChunk] = []
    headers = {"User-Agent": "aml-investigation-copilot (learning project)"}
    with httpx.Client(timeout=30, follow_redirects=True, headers=headers) as client:
        for url in SOURCES:
            response = client.get(url)
            response.raise_for_status()
            page = chunk_html(response.text, url)
            print(f"{len(page):4d} chunks  {url}")
            chunks.extend(page)
    return chunks


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    chunks = fetch_chunks()
    # --dry-run: show the first chunks and stop, so you can check them before embedding.
    if args.dry_run:
        for chunk in chunks[:5]:
            print(f"\n[{chunk.section}] {chunk.text[:200]}")
        return

    # Imported here, not at the top, so --dry-run works without the `rag` extra installed.
    from fastembed import TextEmbedding

    settings = get_settings()
    model = TextEmbedding(model_name=settings.embedding_model)
    # Embed every chunk. passage_embed is for the stored texts; the server uses query_embed for the
    # search text. Some models treat the two differently.
    vectors = list(model.passage_embed([chunk.text for chunk in chunks]))
    with psycopg.connect(settings.database_url) as conn:
        # Replace all stored chunks with the new ones. zip(..., strict=True) fails loudly if there
        # is
        # not exactly one vector per chunk.
        conn.execute("TRUNCATE investigation.guidance_chunks")
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO investigation.guidance_chunks "
                "(chunk_id, source_url, title, section, text, embedding) "
                "VALUES (%s, %s, %s, %s, %s, %s::vector)",
                [
                    (c.chunk_id, c.source_url, c.title, c.section, c.text, vector_literal(v))
                    for c, v in zip(chunks, vectors, strict=True)
                ],
            )
    print(f"Stored {len(chunks)} chunks")


if __name__ == "__main__":
    main()
