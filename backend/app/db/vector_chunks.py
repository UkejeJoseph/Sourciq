"""Postgres storage and search for Sourciq's free deployment."""

import math

from app.core.models import DocumentChunk, RetrievedChunk
from app.core.free_inference import EMBEDDING_DIMENSIONS
from app.db.registry import get_connection


def _vector_parameter(embedding: list[float]) -> str:
    if len(embedding) != EMBEDDING_DIMENSIONS or not all(map(math.isfinite, embedding)):
        raise ValueError("Expected a finite 768-dimensional embedding")
    if not any(embedding):
        raise ValueError("Cosine similarity requires a nonzero embedding")
    return "[" + ",".join(map(str, embedding)) + "]"


async def replace_document_chunks(
    doc_id: str,
    chunks: list[DocumentChunk],
    embeddings: list[list[float]],
) -> None:
    if not chunks or len(chunks) != len(embeddings):
        raise ValueError("Each document chunk requires an embedding")
    rows = []
    for chunk, embedding in zip(chunks, embeddings, strict=True):
        metadata = chunk.metadata
        if metadata.doc_id != doc_id:
            raise ValueError("All chunks must belong to the document being replaced")
        rows.append((chunk.chunk_id, doc_id, metadata.chunk_index, chunk.text,
                     metadata.source_file, metadata.heading_path, metadata.page,
                     chunk.citation_string(), _vector_parameter(embedding)))

    connection = await get_connection()
    try:
        async with connection.transaction():
            document = await connection.fetchval(
                "SELECT id FROM public.documents WHERE id = $1 FOR UPDATE", doc_id
            )
            if document is None:
                raise ValueError("Register the document before indexing its chunks")
            await connection.execute("DELETE FROM public.sourciq_chunks WHERE doc_id = $1", doc_id)
            await connection.executemany(
                """
                INSERT INTO public.sourciq_chunks
                  (chunk_id, doc_id, chunk_index, body, source_file, heading_path, page, citation, embedding)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9::text::extensions.vector)
                """,
                rows,
            )
    finally:
        await connection.close()


async def search_document_chunks(
    query: str,
    embedding: list[float],
    namespace: str,
    top_k: int,
    alpha: float,
    filter_doc_ids: list[str] | None = None,
) -> list[RetrievedChunk]:
    if not 0 <= alpha <= 1 or not 1 <= top_k <= 20:
        raise ValueError("Invalid retrieval weight or result limit")
    vector = _vector_parameter(embedding)
    connection = await get_connection()
    try:
        rows = await connection.fetch(
            """
            WITH query_terms AS (SELECT websearch_to_tsquery('english', $1) AS terms)
            SELECT c.chunk_id, c.doc_id, c.chunk_index, c.body AS text, c.source_file,
                   c.heading_path, c.page, c.citation,
                   $4::double precision * (1 - (c.embedding OPERATOR(extensions.<=>) $2::text::extensions.vector) / 2)
                   + (1 - $4::double precision) * ts_rank_cd(c.body_search, q.terms, 32) AS score
            FROM public.sourciq_chunks AS c
            JOIN public.documents AS d ON d.id = c.doc_id
            CROSS JOIN query_terms AS q
            WHERE d.namespace = $3 AND d.status = 'complete'
              AND ($6::varchar[] IS NULL OR c.doc_id = ANY($6::varchar[]))
              AND ($4::double precision > 0 OR c.body_search @@ q.terms)
            ORDER BY score DESC, c.chunk_id
            LIMIT $5
            """,
            query, vector, namespace, alpha, top_k, filter_doc_ids,
        )
        return [RetrievedChunk.model_validate(dict(row)) for row in rows]
    finally:
        await connection.close()
