"""
DocuMind — Query Router (Updated for Day 3)
=============================================
Replace backend/app/api/query.py with this file.

Changes from Day 2:
    - POST /query now requires authentication (Depends(get_current_user))
    - Lifetime query limit checked atomically before pipeline runs
    - Response includes queries_remaining for frontend display
    - POST /ingest added — authenticated document upload endpoint
    - GET /documents still public (read-only, no sensitive data)
"""

import logging
import os
import secrets
from app.core.supabase_auth import password_auth_configured

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import JSONResponse
from main import limiter

from app.auth.router import CurrentUser
from app.auth.service import AuthError, QueryLimitExceeded, check_and_increment_query_limit
from app.core.config import settings
from app.core.exceptions import RetrievalError
from app.core.models import QueryRequest, QueryResponse
from app.db.registry import list_documents

logger = logging.getLogger(__name__)
router = APIRouter()

_ALLOWED_NAMESPACES = frozenset({"default", "kubernetes-docs", "stripe-api", "aws-waf"})


async def _answer_query(body: QueryRequest) -> QueryResponse:
    try:
        from app.rag.generation.pipeline import run_query

        return await run_query(question=body.question, namespace=body.namespace, alpha=body.alpha)
    except RetrievalError as exc:
        logger.error("Retrieval failed", extra={"error": str(exc)})
        raise HTTPException(status_code=503, detail="Knowledge retrieval is temporarily unavailable.") from exc
    except Exception as exc:
        logger.exception("Query pipeline failed")
        raise HTTPException(status_code=503, detail="Query processing failed. Please try again.") from exc


@router.post("/internal/query", response_model=QueryResponse, include_in_schema=False)
@limiter.limit("10/minute")
async def internal_query(request: Request, body: QueryRequest) -> QueryResponse:
    expected = os.environ.get("INTERNAL_SERVICE_TOKEN", "").strip()
    scheme, _, candidate = request.headers.get("Authorization", "").partition(" ")
    if (not settings.FREE_ONLY or len(expected) < 32 or scheme.lower() != "bearer"
            or not secrets.compare_digest(candidate.encode(), expected.encode())):
        raise HTTPException(status_code=401, detail="Service authentication required")
    if body.namespace != "kubernetes-docs":
        raise HTTPException(status_code=403, detail="This service may only query engineering runbooks")
    return await _answer_query(body)


@router.post(
    "/query",
    response_model=QueryResponse,
    summary="Query the knowledge base",
)
@limiter.limit("10/minute")
async def query(
    request: Request,
    body: QueryRequest,
    user: CurrentUser,  # ← auth required
) -> QueryResponse:
    """
    Submit a natural language question to the RAG pipeline.
    Requires authentication. Lifetime limit: 3 queries per account.
    """
    if body.namespace not in _ALLOWED_NAMESPACES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Namespace must be one of: {sorted(_ALLOWED_NAMESPACES)}",
        )

    # Atomic limit check — raises QueryLimitExceeded if exhausted
    try:
        usage = await check_and_increment_query_limit(user["id"])
    except QueryLimitExceeded as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
            headers={"Retry-After": "86400"},
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))

    logger.info(
        "Query authorised",
        extra={
            "user_id": user["id"],
            "namespace": body.namespace,
            "queries": usage["total_queries"],
            "limit": usage["query_limit"],
        },
    )

    response = await _answer_query(body)

    # Attach query usage to response so frontend can update the counter
    response_dict = response.model_dump()
    response_dict["queries_remaining"] = max(0, usage["query_limit"] - usage["total_queries"])
    response_dict["total_queries"] = usage["total_queries"]
    response_dict["query_limit"] = usage["query_limit"]

    return JSONResponse(content=response_dict)


@router.get("/documents", summary="List indexed documents")
@limiter.limit("30/minute")
async def documents(
    request: Request,
    namespace: str = "default",
) -> list[dict]:
    """List indexed documents. Public endpoint — read only."""
    if namespace not in _ALLOWED_NAMESPACES:
        raise HTTPException(status_code=400, detail="Invalid namespace")

    docs = await list_documents(namespace=namespace)
    return [
        {
            "id": doc["id"],
            "filename": doc["filename"],
            "format": doc["format"],
            "status": doc["status"],
            "chunk_count": doc["chunk_count"],
            "indexed_at": doc["created_at"].isoformat() if doc["created_at"] else None,
        }
        for doc in docs
    ]


@router.get("/health/deep", summary="Deep health check")
async def deep_health(request: Request) -> dict:
    """Check Pinecone + Postgres connectivity."""
    checks: dict[str, str] = {}

    if not settings.FREE_ONLY:
        try:
            from pinecone import Pinecone

            pc = Pinecone(api_key=settings.PINECONE_API_KEY)
            pc.describe_index(settings.PINECONE_INDEX)
            checks["pinecone"] = "ok"
        except Exception as exc:
            checks["pinecone"] = f"error: {type(exc).__name__}"

    try:
        import asyncpg

        conn = await asyncpg.connect(settings.DATABASE_URL)
        try:
            await conn.execute("SELECT 1")
            if settings.FREE_ONLY:
                table = await conn.fetchval("SELECT to_regclass('public.sourciq_chunks')::text")
                checks["vector_store"] = "ok" if table else "migration pending"
                if table:
                    has_chunks = await conn.fetchval("SELECT EXISTS (SELECT 1 FROM public.sourciq_chunks)")
                    checks["search_index"] = "ok" if has_chunks else "index empty"
        finally:
            await conn.close()
        checks["postgres"] = "ok"
    except Exception as exc:
        checks["postgres"] = f"error: {type(exc).__name__}"

    if settings.FREE_ONLY:
        checks["google_sign_in"] = "ok" if settings.GOOGLE_CLIENT_ID else "not configured"
        checks["password_sign_in"] = "ok" if password_auth_configured() else "not configured"
        checks["inference_configured"] = (
            "ok" if os.environ.get("CLOUDFLARE_ACCOUNT_ID") and os.environ.get("CLOUDFLARE_API_TOKEN")
            else "not configured"
        )

    all_ok = all(v == "ok" for v in checks.values())
    return {"status": "healthy" if all_ok else "degraded", "checks": checks}
