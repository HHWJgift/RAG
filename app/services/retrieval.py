"""混合检索：向量召回 + 关键词/字面召回，合并去重、排序并做阈值过滤。"""
import re

from qdrant_client.http import models as qm

from app.config import QDRANT_COLLECTION
from app.services.vector_store import qdrant

_TOKEN_RE = re.compile(r"[\w\u4e00-\u9fff]+")


def build_base_filter(department_id: int) -> qm.Filter:
    """部门隔离 + 仅当前版本 的基础过滤条件。"""
    return qm.Filter(
        must=[
            qm.FieldCondition(key="department_id", match=qm.MatchValue(value=department_id)),
            qm.FieldCondition(key="is_current", match=qm.MatchValue(value=True)),
        ]
    )


def extract_keywords(question: str) -> list[str]:
    """从问题中提取关键词：按空白/标点切分，保留长度 >= 2 的片段；
    中文长词额外补充 2 字滑窗，提升字面召回率。"""
    tokens = [token.lower() for token in _TOKEN_RE.findall(question or "")]
    keywords: list[str] = []
    seen: set[str] = set()
    for token in tokens:
        if len(token) < 2:
            continue
        candidates = [token]
        if len(token) > 2 and re.search(r"[\u4e00-\u9fff]", token):
            candidates.extend(token[i:i + 2] for i in range(0, len(token) - 1))
        for candidate in candidates:
            if candidate not in seen:
                seen.add(candidate)
                keywords.append(candidate)
    return keywords


def _vector_hits(query_vector: list[float], department_id: int, limit: int) -> list[dict]:
    result = qdrant.query_points(
        collection_name=QDRANT_COLLECTION,
        query=query_vector,
        query_filter=build_base_filter(department_id),
        limit=limit,
        with_payload=True,
    )
    return [
        {
            "id": point.id,
            "payload": point.payload or {},
            "score": point.score,
            "source": "vector",
        }
        for point in result.points
    ]


def _keyword_hits(department_id: int, question: str, max_points: int = 1000) -> list[dict]:
    keywords = extract_keywords(question)
    if not keywords:
        return []

    hits: list[dict] = []
    scroll_filter = build_base_filter(department_id)
    next_offset = None
    scanned = 0
    while scanned < max_points:
        records, next_offset = qdrant.scroll(
            collection_name=QDRANT_COLLECTION,
            scroll_filter=scroll_filter,
            limit=min(256, max_points - scanned),
            offset=next_offset,
            with_payload=True,
            with_vectors=False,
        )
        if not records:
            break
        for record in records:
            scanned += 1
            payload = record.payload or {}
            text = str(payload.get("text", "")).lower()
            if not text:
                continue
            matched = [keyword for keyword in keywords if keyword in text]
            if not matched:
                continue
            score = 0.5 + 0.5 * (len(matched) / len(keywords))
            hits.append({
                "id": record.id,
                "payload": payload,
                "score": score,
                "source": "keyword",
            })
        if next_offset is None:
            break
    return hits


def hybrid_search(
    department_id: int,
    query_vector: list[float],
    question: str,
    limit: int,
    score_threshold: float,
    apply_threshold: bool = True,
) -> list[dict]:
    """向量召回 + 关键词召回 → 按 point id 合并去重 → 取最高分排序 →（可选）阈值过滤 → 截断 top_k。"""
    limit = max(1, int(limit))
    candidates: dict = {}

    for hit in _vector_hits(query_vector, department_id, limit * 2):
        candidates[hit["id"]] = hit

    for hit in _keyword_hits(department_id, question):
        existing = candidates.get(hit["id"])
        if existing is None:
            candidates[hit["id"]] = hit
        else:
            existing["score"] = max(existing["score"], hit["score"])
            existing["source"] = "hybrid"

    merged = sorted(candidates.values(), key=lambda item: item["score"], reverse=True)
    for hit in merged:
        hit["below_threshold"] = hit["score"] < score_threshold
    if apply_threshold:
        merged = [hit for hit in merged if not hit["below_threshold"]]
    return merged[:limit]
