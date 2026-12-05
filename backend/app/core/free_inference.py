"""Cloudflare Workers AI calls for the free deployment."""

import math
import os
import re

import httpx

GENERATION_MODEL = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
EMBEDDING_MODEL = "@cf/baai/bge-base-en-v1.5"
RERANKING_MODEL = "@cf/baai/bge-reranker-base"
EMBEDDING_DIMENSIONS = 768


class FreeInferenceError(RuntimeError):
    pass


def _run(model: str, payload: dict) -> dict:
    if model not in {GENERATION_MODEL, EMBEDDING_MODEL, RERANKING_MODEL}:
        raise FreeInferenceError("Model is outside the free deployment allowlist")
    account = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if not re.fullmatch(r"[a-fA-F0-9]{32}", account) or not token:
        raise FreeInferenceError("Cloudflare account credentials are required")
    try:
        response = httpx.post(
            f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{model}",
            headers={"Authorization": f"Bearer {token}"},
            json=payload,
            timeout=35,
            follow_redirects=False,
        )
        if response.status_code == 429:
            raise FreeInferenceError("Free inference quota or rate limit reached")
        if not response.is_success:
            raise FreeInferenceError(f"Free inference unavailable (HTTP {response.status_code})")
        body = response.json()
    except (httpx.HTTPError, ValueError):
        raise FreeInferenceError("Free inference transport or response failure") from None
    if not isinstance(body, dict) or body.get("success") is not True or not isinstance(body.get("result"), dict):
        raise FreeInferenceError("Free inference returned an invalid response")
    return body["result"]


def generate(system: str, prompt: str) -> str:
    result = _run(GENERATION_MODEL, {"messages": [
        {"role": "system", "content": system}, {"role": "user", "content": prompt},
    ], "max_tokens": 1024, "temperature": 0.2, "stream": False})
    answer = result.get("response")
    if not isinstance(answer, str) or not answer.strip():
        raise FreeInferenceError("Free inference returned an empty answer")
    return answer


def embed(texts: list[str]) -> list[list[float]]:
    if not 1 <= len(texts) <= 64 or not all(text.strip() for text in texts):
        raise ValueError("Embedding requires between 1 and 64 non-empty texts")
    vectors = _run(EMBEDDING_MODEL, {"text": texts, "pooling": "mean"}).get("data")
    if not isinstance(vectors, list) or len(vectors) != len(texts):
        raise FreeInferenceError("Free inference returned the wrong embedding count")
    for vector in vectors:
        if not isinstance(vector, list) or len(vector) != EMBEDDING_DIMENSIONS or not all(
            type(value) in (int, float) and math.isfinite(value) for value in vector
        ) or not any(vector):
            raise FreeInferenceError("Free inference returned an invalid embedding")
    return vectors


def rerank(query: str, documents: list[str], top_k: int) -> list[tuple[int, float]]:
    result = _run(RERANKING_MODEL, {"query": query, "top_k": top_k,
                                  "contexts": [{"text": text} for text in documents]}).get("response")
    if not isinstance(result, list) or not result:
        raise FreeInferenceError("Free inference returned no reranking results")
    seen = set()
    scores = []
    for row in result:
        if not isinstance(row, dict):
            raise FreeInferenceError("Free inference returned an invalid reranking result")
        index, score = row.get("id"), row.get("score")
        if type(index) is not int or not 0 <= index < len(documents) or index in seen:
            raise FreeInferenceError("Free inference returned an invalid context index")
        if type(score) not in (int, float) or not math.isfinite(score):
            raise FreeInferenceError("Free inference returned an invalid reranking score")
        seen.add(index)
        scale = math.exp(-abs(score))
        scores.append((index, (1 if score >= 0 else scale) / (1 + scale)))
    return sorted(scores, key=lambda item: (-item[1], item[0]))[:top_k]
