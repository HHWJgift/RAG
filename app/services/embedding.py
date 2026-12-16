"""向量化模型调用。"""
import httpx

from app.config import (
    EMBED_BATCH,
    EMBEDDING_MODEL,
    EMBEDDING_PROVIDER,
    GLM_BASE_URL,
    GLM_EMBEDDING_MODEL,
    OLLAMA_BASE_URL,
    ZHIPU_API_KEY,
)


def embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    if EMBEDDING_PROVIDER.lower() == "glm":
        return _embed_glm(texts)
    return _embed_ollama(texts)


def _embed_ollama(texts: list[str]) -> list[list[float]]:
    vectors: list[list[float]] = []
    for start in range(0, len(texts), EMBED_BATCH):
        batch = texts[start:start + EMBED_BATCH]
        with httpx.Client(timeout=300) as client:
            resp = client.post(
                f"{OLLAMA_BASE_URL}/api/embed",
                json={"model": EMBEDDING_MODEL, "input": batch},
            )
            resp.raise_for_status()
            vectors.extend(resp.json()["embeddings"])
    return vectors


def _embed_glm(texts: list[str]) -> list[list[float]]:
    if not ZHIPU_API_KEY:
        raise RuntimeError("EMBEDDING_PROVIDER=glm 但未配置 ZHIPU_API_KEY")
    vectors: list[list[float]] = []
    headers = {"Authorization": f"Bearer {ZHIPU_API_KEY}"}
    for start in range(0, len(texts), EMBED_BATCH):
        batch = texts[start:start + EMBED_BATCH]
        with httpx.Client(timeout=300) as client:
            resp = client.post(
                f"{GLM_BASE_URL}/embeddings",
                headers=headers,
                json={"model": GLM_EMBEDDING_MODEL, "input": batch},
            )
            resp.raise_for_status()
            items = sorted(resp.json()["data"], key=lambda item: item.get("index", 0))
            vectors.extend(item["embedding"] for item in items)
    return vectors
