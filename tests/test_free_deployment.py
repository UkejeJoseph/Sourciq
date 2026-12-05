from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core import free_inference


def test_free_inference_rejects_quota_error_without_fallback(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a" * 32)
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "test-token")
    with patch.object(httpx, "post", return_value=httpx.Response(429)) as post:
        with pytest.raises(free_inference.FreeInferenceError, match="quota"):
            free_inference.generate("Answer from citations", "Example question")
    post.assert_called_once()
    assert post.call_args.args[0].endswith(free_inference.GENERATION_MODEL)


def test_reranking_normalizes_logit_scores():
    rows = {"response": [{"id": 0, "score": -1000}, {"id": 1, "score": 1000}]}
    with patch.object(free_inference, "_run", return_value=rows):
        assert free_inference.rerank("query", ["irrelevant", "relevant"], 2) == [(1, 1.0), (0, 0.0)]


def test_internal_query_requires_token_and_limits_namespace(monkeypatch):
    from app.core.config import settings
    from app.core.models import QueryResponse
    from main import app

    token = "test-service-token-for-local-checks-only"
    monkeypatch.setenv("INTERNAL_SERVICE_TOKEN", token)
    monkeypatch.setattr(settings, "FREE_ONLY", True)
    answer = QueryResponse(answer="Example", citations=[], confidence_score=0.0,
                           confidence_label="low", chunks_used=0, namespace="kubernetes-docs", response_ms=1)
    allowed = {"question": "What is a rollout?", "namespace": "kubernetes-docs"}
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(app) as client, patch("app.api.query._answer_query", new=AsyncMock(return_value=answer)) as pipeline:
        assert client.post("/api/internal/query", json=allowed).status_code == 401
        assert client.post("/api/internal/query", json={**allowed, "namespace": "default"}, headers=headers).status_code == 403
        pipeline.assert_not_awaited()
        response = client.post("/api/internal/query", json=allowed, headers=headers)
        assert response.status_code == 200
        assert response.json()["namespace"] == "kubernetes-docs"
        pipeline.assert_awaited_once()
