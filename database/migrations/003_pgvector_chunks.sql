-- Sourciq's free deployment stores citation text and embeddings together.
-- Requires 001_initial.sql and Cloudflare BGE Base's 768-dimensional embeddings.
BEGIN;

CREATE SCHEMA IF NOT EXISTS extensions;
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;

CREATE TABLE IF NOT EXISTS public.sourciq_chunks (
    chunk_id     varchar(36) PRIMARY KEY,
    doc_id       varchar(36) NOT NULL REFERENCES public.documents(id) ON DELETE CASCADE,
    chunk_index  integer NOT NULL CHECK (chunk_index >= 0),
    body         text NOT NULL CHECK (length(body) > 0),
    source_file  text NOT NULL,
    heading_path text NOT NULL DEFAULT '',
    page         integer NOT NULL DEFAULT 0 CHECK (page >= 0),
    citation     text NOT NULL,
    embedding    extensions.vector(768) NOT NULL,
    body_search  tsvector GENERATED ALWAYS AS (to_tsvector('english', body)) STORED,
    UNIQUE (doc_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS sourciq_chunks_body_search_idx
    ON public.sourciq_chunks USING gin (body_search);

ALTER TABLE public.sourciq_chunks ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.sourciq_chunks FROM PUBLIC;

COMMIT;
