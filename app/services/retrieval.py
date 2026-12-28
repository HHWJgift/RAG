"""混合检索：向量召回 + 关键词/字面召回，归一化后加权融合、阈值过滤与截断。

打分口径：
- 向量分：Qdrant 返回的 cosine 相似度直接 clamp 到 [0, 1]（固定规则，不做 min-max 放大）。
- 关键词分：命中比例 + 命中位置（段首/标题略高），原始分区间 0~0.6，再除以 0.6 归一到 0~1。
- 融合分：score = HYBRID_VECTOR_WEIGHT * 向量归一 + HYBRID_KEYWORD_WEIGHT * 关键词归一。
  仅一路命中时，缺失一路按 0 处理（因此纯关键词上限 0.4、纯向量上限 0.6）。
"""
import re

from qdrant_client.http import models as qm

from app.config import (
    HYBRID_KEYWORD_WEIGHT,
    HYBRID_VECTOR_WEIGHT,
    QDRANT_COLLECTION,
)
from app.services.vector_store import qdrant

_TOKEN_RE = re.compile(r"[\w\u4e00-\u9fff]+")

# 通用停用词：中文 2 字滑窗时剔除，避免“什么/怎么/可以”等泛化词干扰字面召回
KEYWORD_STOPWORDS = {
    "什么", "怎么", "可以", "如何", "是否", "为什么", "哪些", "这个", "那个",
    "我们", "你们", "他们", "以及", "或者", "但是", "因为", "所以", "没有",
    "一个", "进行", "需要", "问题", "回答", "资料", "文档", "关于", "请问",
    "一下", "一些", "时候", "现在", "应该", "能够", "还有", "就是", "不是",
    "还是", "如果", "那么", "这样", "那样", "这些", "那些", "可能", "已经",
    "并且", "而且", "然后", "对于", "由于", "通过", "根据", "按照", "相关",
    "内容", "信息", "情况", "方面", "里面", "来自", "其他", "其中", "以为",
}

# 关键词命中位置：段首/标题前 N 字内的命中加权系数
_KEYWORD_HEAD_CHARS = 60
_KEYWORD_POSITION_BONUS = 0.2
# 关键词原始分上限（归一化前），随后 / 上限 归一到 0~1
_KEYWORD_RAW_MAX = 0.6


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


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
    中文长词补充 2 字滑窗，并剔除通用停用词。"""
    tokens = [token.lower() for token in _TOKEN_RE.findall(question or "")]
    keywords: list[str] = []
    seen: set[str] = set()
    for token in tokens:
        if len(token) < 2:
            continue
        is_cjk = re.fullmatch(r"[\u4e00-\u9fff]+", token) is not None
        candidates: list[str] = []
        if is_cjk and len(token) > 2:
            # 长中文词只保留 2 字滑窗，不再把整句长词当关键词（避免拉低命中比例）
            candidates.extend(token[i:i + 2] for i in range(0, len(token) - 1))
        else:
            candidates.append(token)
            if len(token) > 2 and re.search(r"[\u4e00-\u9fff]", token):
                candidates.extend(token[i:i + 2] for i in range(0, len(token) - 1))
        for candidate in candidates:
            candidate = candidate.lower()
            if len(candidate) < 2:
                continue
            if candidate in KEYWORD_STOPWORDS:
                continue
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
            "vector_score": point.score,
            "source": "vector",
        }
        for point in result.points
    ]


def _keyword_hits(department_id: int, question: str) -> list[dict]:
    keywords = extract_keywords(question)
    if not keywords:
        return []

    hits: list[dict] = []
    scroll_filter = build_base_filter(department_id)
    next_offset = None
    while True:
        records, next_offset = qdrant.scroll(
            collection_name=QDRANT_COLLECTION,
            scroll_filter=scroll_filter,
            limit=256,
            offset=next_offset,
            with_payload=True,
            with_vectors=False,
        )
        if not records:
            break
        for record in records:
            payload = record.payload or {}
            text = str(payload.get("text", "")).lower()
            if not text:
                continue
            matched = [keyword for keyword in keywords if keyword in text]
            if not matched:
                continue
            head = text[:_KEYWORD_HEAD_CHARS]
            head_hits = sum(1 for keyword in matched if keyword in head)
            hit_ratio = len(matched) / len(keywords)
            position_factor = 1.0 + _KEYWORD_POSITION_BONUS * (head_hits / len(matched))
            raw = _KEYWORD_RAW_MAX * _clamp(hit_ratio * position_factor, 0.0, 1.0)
            hits.append({
                "id": record.id,
                "payload": payload,
                "keyword_score": raw,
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
    """向量召回 + 关键词召回 → 各自归一化 → 加权融合 → 排序 →（可选）阈值过滤 → 截断 top_k。"""
    limit = max(1, int(limit))

    vector_hits = _vector_hits(query_vector, department_id, limit * 2)
    keyword_hits = _keyword_hits(department_id, question)

    merged: dict = {}
    for hit in vector_hits:
        vector_norm = _clamp(float(hit.get("vector_score") or 0.0), 0.0, 1.0)
        merged[hit["id"]] = {
            "payload": hit["payload"],
            "vector_norm": vector_norm,
            "keyword_norm": 0.0,
            "source": "vector",
        }
    for hit in keyword_hits:
        keyword_norm = _clamp(float(hit.get("keyword_score") or 0.0) / _KEYWORD_RAW_MAX, 0.0, 1.0)
        if hit["id"] in merged:
            merged[hit["id"]]["keyword_norm"] = keyword_norm
            merged[hit["id"]]["source"] = "hybrid"
        else:
            merged[hit["id"]] = {
                "payload": hit["payload"],
                "vector_norm": 0.0,
                "keyword_norm": keyword_norm,
                "source": "keyword",
            }

    fused = [
        {
            "id": point_id,
            "payload": item["payload"],
            "score": round(
                HYBRID_VECTOR_WEIGHT * item["vector_norm"]
                + HYBRID_KEYWORD_WEIGHT * item["keyword_norm"],
                6,
            ),
            "source": item["source"],
        }
        for point_id, item in merged.items()
    ]

    fused.sort(key=lambda item: item["score"], reverse=True)
    for hit in fused:
        hit["below_threshold"] = hit["score"] < score_threshold
    if apply_threshold:
        fused = [hit for hit in fused if not hit["below_threshold"]]
    return fused[:limit]
