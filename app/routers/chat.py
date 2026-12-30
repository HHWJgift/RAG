"""问答路由（混合检索、阈值过滤、拒答/寒暄识别、引用对齐与兜底、问答审计）。"""
import datetime
import re
import time

from fastapi import APIRouter, Depends, HTTPException

from app.config import (
    CONFIG_VERSION,
    HYBRID_KEYWORD_WEIGHT,
    HYBRID_VECTOR_WEIGHT,
    REFUSAL_HINTS,
    SCORE_THRESHOLD,
    SMALLTALK_HINTS,
    SUSPICIOUS_SCORE_FACTOR,
    SYSTEM_PROMPT,
    TOP_K,
)
from app.db import _db_connection
from app.schemas import ChatRequest
from app.security import get_current_user
from app.services.audit import log_audit_failure, write_audit_log
from app.services.embedding import embed_texts
from app.services.graph_rag import (
    build_graph_context,
    build_provenance,
    expand_subgraph,
    find_entities,
)
from app.services.llm import call_chat, current_model_name
from app.services.nl2sql import run_nl2sql
from app.services.retrieval import hybrid_search

router = APIRouter()

_DB_INTENT_RE = re.compile(
    r"有多少|多少|数量|统计|排名|平均|最高|最低|最新|总计|总数|合计|占比|比例|几年|几门|几人|几个|"
    r"求和|汇总|均值|最大值|最小值|人数|共计"
)
_FILE_INTENT_RE = re.compile(r"制度|规定|流程|办法|政策|手册|文件|通知|要求|规范|方案|章程|指南")


def _resolve_qa_mode(qa_mode: str, question: str) -> str:
    """qa_mode 路由：手动 file/db 直接返回；auto 按意图关键词判断（制度/文件类优先 file，聚合计算类 db）。"""
    if qa_mode in ("file", "db"):
        return qa_mode
    text = question or ""
    if _FILE_INTENT_RE.search(text):
        return "file"
    if _DB_INTENT_RE.search(text):
        return "db"
    return "file"

_SHORT_ANSWER_MAX_LEN = 20
_REFUSAL_NORMALIZE_RE = re.compile(r"[\s，。！？!?,.、~～…\-_:：;；\"'“”‘’（）()【】\[\]《》<>]+")

# 短答案包含匹配时排除过于泛化的短词，避免“未找到某条款”被误判
_REFUSAL_SHORT_MATCH_EXCLUDED = {
    "未找到",
    "暂未找到",
    "没有找到",
    "未找到相关",
}

_CITATION_RE = re.compile(r"\[(\d+)\]")

_PUNCT_RE = re.compile(r"[\s，。！？!?,.、~～…\-_:：;；\"'“”‘’]+")


def _normalize_refusal_text(text: str) -> str:
    return _REFUSAL_NORMALIZE_RE.sub("", (text or "").lower())


# 拒答词表来自 app.config.REFUSAL_HINTS（可由环境变量 REFUSAL_HINTS 覆盖，逗号分隔或 JSON）
_EXACT_REFUSAL_TEXTS = {
    _normalize_refusal_text(hint) for hint in REFUSAL_HINTS if _normalize_refusal_text(hint)
}
_REFUSAL_SHORT_PHRASES = tuple(
    _normalize_refusal_text(hint)
    for hint in REFUSAL_HINTS
    if _normalize_refusal_text(hint)
    and _normalize_refusal_text(hint) not in _REFUSAL_SHORT_MATCH_EXCLUDED
)


def _is_refusal_answer(answer: str) -> bool:
    """精确拒答判定（词表来自 REFUSAL_HINTS 配置）：
    1) 去空白/标点后整体等于拒答短句；
    2) 或答案很短（<=20 字）且命中明确拒答短语（不含裸“未找到”）；
    正常长回答里出现“未找到某条款”不会被误判为拒答。
    """
    normalized = _normalize_refusal_text(answer)
    if not normalized:
        return False
    if normalized in _EXACT_REFUSAL_TEXTS:
        return True
    if len(normalized) <= _SHORT_ANSWER_MAX_LEN:
        return any(phrase in normalized for phrase in _REFUSAL_SHORT_PHRASES)
    return False


_LEADING_REFUSAL_PREFIXES = tuple(
    sorted(
        set(REFUSAL_HINTS)
        | {
            "未找到",
            "未找到相关资料",
            "未找到相关信息",
            "未检索到相关内容",
            "暂未检索到相关内容",
            "知识库中未找到",
            "无法根据现有资料回答",
            "无法根据现有资料",
            "根据现有资料无法回答",
            "根据现有资料无法",
            "无法回答",
            "资料不足",
            "不知道",
            "未提及",
        },
        key=len,
        reverse=True,
    )
)
_CLAUSE_SPLIT_RE = re.compile(r"[。！？!?；;\n]|[，,]")
_CONJUNCTION_RE = re.compile(r"^(?:不过|但是|然而|但|只是|另外|此外|同时|而且|且|而)[，,、\s]*")


def _strip_leading_refusal(answer: str) -> tuple[str, bool]:
    """拒答一致性（方案：去掉开头拒答句后按正常回答处理）。

    回答以“未找到 / 无法根据现有资料回答”等拒答句开头时：
    - 若后面还有实质内容，去掉开头拒答句（及转折词）后按正常回答处理；
    - 若去掉后无实质内容（纯拒答），返回空串，由调用方按拒答处理。
    """
    text = (answer or "").strip()
    stripped_any = False
    for _ in range(3):
        prefix = next(
            (p for p in _LEADING_REFUSAL_PREFIXES if p and text.startswith(p)), None
        )
        if not prefix:
            break
        stripped_any = True
        rest = text[len(prefix):]
        match = _CLAUSE_SPLIT_RE.search(rest)
        if match:
            rest = rest[match.end():]
        rest = rest.lstrip(" \t\r\n，,、:：。.!！?？")
        rest = _CONJUNCTION_RE.sub("", rest).strip()
        if not _normalize_refusal_text(rest):
            return "", True
        text = rest
    return text, stripped_any


def _is_chitchat(question: str) -> bool:
    """寒暄/闲聊识别：仅对短句判断，避免误伤“你好，请问报销流程是什么”。"""
    normalized = _PUNCT_RE.sub("", (question or "").lower())
    if not normalized or len(normalized) > 12:
        return False
    for phrase in SMALLTALK_HINTS:
        p = _PUNCT_RE.sub("", phrase.lower())
        if normalized == p:
            return True
        if normalized.startswith(p) and len(normalized) - len(p) <= 2:
            return True
    return False


def _chitchat_answer(question: str) -> str:
    text = (question or "").lower()
    if any(word in text for word in ("谢谢", "感谢", "多谢", "thanks", "thank")):
        return "不客气，还有其他问题可以继续问我。"
    if any(word in text for word in ("再见", "拜拜", "bye")):
        return "再见，有问题随时来问我。"
    return "你好！我是知识库助手，有关文档内容的问题都可以问我。"


def _align_citations(answer: str, source_count: int) -> str:
    """强制引用对齐：删除超出 sources 数量的 [n] 标记（含 [0]）。"""
    def _replace(match: re.Match) -> str:
        index = int(match.group(1))
        if 1 <= index <= source_count:
            return match.group(0)
        return ""

    return _CITATION_RE.sub(_replace, answer or "")


def _extract_citation_indices(answer: str, source_count: int) -> list[int]:
    indices: list[int] = []
    seen: set[int] = set()
    for match in _CITATION_RE.finditer(answer or ""):
        index = int(match.group(1))
        if 1 <= index <= source_count and index not in seen:
            seen.add(index)
            indices.append(index)
    return indices


def _renumber_citations(answer: str, mapping: dict[int, int]) -> str:
    def _replace(match: re.Match) -> str:
        old = int(match.group(1))
        new = mapping.get(old)
        return f"[{new}]" if new is not None else ""

    return _CITATION_RE.sub(_replace, answer or "")


def _overlap_tokens(text: str) -> set[str]:
    tokens: set[str] = set()
    for word in re.findall(r"[a-zA-Z0-9]+", text or ""):
        if len(word) >= 2:
            tokens.add(word.lower())
    for run in re.findall(r"[\u4e00-\u9fff]+", text or ""):
        if len(run) == 1:
            tokens.add(run)
        else:
            tokens.update(run[i:i + 2] for i in range(len(run) - 1))
    return tokens


def _match_sources_by_overlap(answer: str, sources: list[dict]) -> list[int]:
    """正文没有 [n] 时，按回答与片段文本的重合度匹配实际用到的片段编号。"""
    answer_tokens = _overlap_tokens(answer)
    if not answer_tokens:
        return []

    candidates = []
    for index, source in enumerate(sources, start=1):
        tokens = _overlap_tokens(source.get("text", ""))
        if not tokens:
            continue
        matched = len(tokens & answer_tokens)
        if matched <= 0:
            continue
        ratio = matched / len(tokens)
        candidates.append((index, matched, ratio))
    if not candidates:
        return []

    strong = [item for item in candidates if item[1] >= 2 or item[2] >= 0.2]
    if not strong:
        return []

    max_matched = max(item[1] for item in strong)
    min_matched = max(2, max_matched // 2)
    selected = [
        item[0] for item in strong
        if item[1] >= min_matched or item[2] >= 0.5
    ]
    return sorted(set(selected))


def _safe_write_audit(
    *,
    current_user: dict,
    department_id: int,
    question: str,
    answer: str,
    recalled_chunks: list,
    filter_condition: dict,
    citations: list,
    is_refusal: bool,
    started_at: float,
    injection_flag: bool = False,
    retrieval_mode: str = "rag",
    graph_hits=None,
    qa_mode: str = "file",
    nl2sql_query: str | None = None,
    nl2sql_table: str | None = None,
    nl2sql_status: str | None = None,
    nl2sql_error: str | None = None,
) -> None:
    latency_ms = int((time.perf_counter() - started_at) * 1000)
    try:
        write_audit_log(
            user_id=current_user["id"],
            username=current_user["username"],
            department_id=department_id,
            question=question,
            answer=answer,
            recalled_chunks=recalled_chunks,
            filter_condition=filter_condition,
            citations=citations,
            is_refusal=is_refusal,
            latency_ms=latency_ms,
            model_name=current_model_name(),
            config_version=CONFIG_VERSION,
            injection_flag=injection_flag,
            retrieval_mode=retrieval_mode,
            graph_hits=graph_hits,
            qa_mode=qa_mode,
            nl2sql_query=nl2sql_query,
            nl2sql_table=nl2sql_table,
            nl2sql_status=nl2sql_status,
            nl2sql_error=nl2sql_error,
        )
    except Exception as exc:
        log_audit_failure(
            user_id=current_user["id"],
            username=current_user["username"],
            department_id=department_id,
            question=question,
            error=exc,
        )


def _run_graphrag_chat(
    *,
    current_user: dict,
    department_id: int,
    question: str,
    filter_condition: dict,
    scene_id: int | None,
    started_at: float,
) -> dict:
    """GraphRAG 分支：实体识别 → 1~2 跳子图扩展 → 节点属性+关系路径拼上下文 → 现有模型回答。"""
    matched = find_entities(question, department_id, scene_id)
    nodes: list = []
    relations: list = []
    if matched:
        nodes, relations = expand_subgraph(
            [node["id"] for node in matched], department_id, scene_id
        )

    graph_filter_condition = {
        **filter_condition,
        "retrieval_mode": "graphrag",
        "scene_id": scene_id,
    }

    if not matched or not nodes:
        refusal_answer = "图谱中无依据"
        _safe_write_audit(
            current_user=current_user,
            department_id=department_id,
            question=question,
            answer=refusal_answer,
            recalled_chunks=[],
            filter_condition=graph_filter_condition,
            citations=[],
            is_refusal=True,
            started_at=started_at,
            injection_flag=False,
            retrieval_mode="graphrag",
            graph_hits=None,
            qa_mode="file",
        )
        return {
            "answer": refusal_answer,
            "sources": [],
            "graph_provenance": None,
            "retrieval_mode": "graphrag",
            "qa_mode": "file",
            "data_query": None,
            "error_code": None,
            "error_message": None,
        }

    provenance = build_provenance(nodes, relations)
    context = build_graph_context(nodes, relations)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": f"以下为知识图谱检索结果（<doc> 内为资料）：\n<doc>\n{context}\n</doc>",
        },
        {"role": "user", "content": f"问题：{question}"},
    ]

    try:
        answer = call_chat(messages)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"大模型调用失败: {exc}")

    raw_answer = answer if isinstance(answer, str) else str(answer)
    answer, had_refusal_prefix = _strip_leading_refusal(raw_answer)
    if had_refusal_prefix and not _normalize_refusal_text(answer):
        answer = raw_answer
    # 图谱模式不返回 RAG sources，清理模型可能输出的 [n] 引用标记
    answer = _align_citations(answer, 0)
    is_refusal = _is_refusal_answer(answer)

    try:
        conn = _db_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO chat_history (question, answer, user_id, department_id, created_at) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (question, answer, current_user["id"], department_id,
                     datetime.datetime.now(datetime.timezone.utc)),
                )
            conn.commit()
        finally:
            conn.close()
        print("已保存问答记录")
    except Exception as exc:
        print(f"保存问答记录失败: {exc}")

    _safe_write_audit(
        current_user=current_user,
        department_id=department_id,
        question=question,
        answer=answer,
        recalled_chunks=[],
        filter_condition=graph_filter_condition,
        citations=[],
        is_refusal=is_refusal,
        started_at=started_at,
        injection_flag=False,
        retrieval_mode="graphrag",
        graph_hits=provenance,
        qa_mode="file",
    )
    return {
        "answer": answer,
        "sources": [],
        "graph_provenance": provenance,
        "retrieval_mode": "graphrag",
        "qa_mode": "file",
        "data_query": None,
        "error_code": None,
        "error_message": None,
    }


def _run_db_chat(
    *,
    current_user: dict,
    department_id: int,
    question: str,
    filter_condition: dict,
    started_at: float,
    retrieval_mode: str = "rag",
) -> dict:
    """智能问数（db）分支：NL2SQL 结构化结果 + 自然语言总结，失败返回明确错误码。"""
    nl = run_nl2sql(question, department_id)
    status = nl.get("status") or "execution_failed"
    error_code = nl.get("error_code")
    error_message = nl.get("error_message")
    data_query = {
        "columns": nl.get("columns") or [],
        "rows": nl.get("rows") or [],
        "summary": nl.get("summary") or "",
        "table": nl.get("table") or "",
        "sql": nl.get("sql") or "",
        "row_count": int(nl.get("row_count") or 0),
    }
    if nl.get("success"):
        answer = nl.get("summary") or ""
    else:
        answer = nl.get("summary") or error_message or "智能问数执行失败"
    is_refusal = status == "no_result"

    try:
        conn = _db_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO chat_history (question, answer, user_id, department_id, created_at) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (question, answer, current_user["id"], department_id,
                     datetime.datetime.now(datetime.timezone.utc)),
                )
            conn.commit()
        finally:
            conn.close()
    except Exception as exc:
        print(f"保存问答记录失败: {exc}")

    _safe_write_audit(
        current_user=current_user,
        department_id=department_id,
        question=question,
        answer=answer,
        recalled_chunks=[],
        filter_condition=filter_condition,
        citations=[],
        is_refusal=is_refusal,
        started_at=started_at,
        injection_flag=False,
        retrieval_mode=retrieval_mode,
        graph_hits=None,
        qa_mode="db",
        nl2sql_query=nl.get("sql") or None,
        nl2sql_table=nl.get("table") or None,
        nl2sql_status=status,
        nl2sql_error=error_message,
    )
    return {
        "answer": answer,
        "sources": [],
        "graph_provenance": None,
        "retrieval_mode": retrieval_mode,
        "qa_mode": "db",
        "data_query": data_query,
        "error_code": error_code,
        "error_message": error_message,
    }


@router.post("/api/chat")
def chat(request: ChatRequest, current_user: dict = Depends(get_current_user)):
    started_at = time.perf_counter()
    department_id = current_user["department_id"]
    if department_id is None:
        raise HTTPException(status_code=403, detail="当前用户未分配部门，无法问答")

    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="问题不能为空")
    if len(question) > 500:
        raise HTTPException(status_code=400, detail="问题长度不能超过 500 字")

    retrieval_mode = (request.retrieval_mode or "rag").strip().lower()
    if retrieval_mode not in ("rag", "graphrag"):
        raise HTTPException(status_code=400, detail="retrieval_mode 仅支持 rag 或 graphrag")
    scene_id = request.scene_id
    qa_mode_req = (request.qa_mode or "auto").strip().lower()
    if qa_mode_req not in ("auto", "file", "db"):
        raise HTTPException(status_code=400, detail="qa_mode 仅支持 auto / file / db")
    actual_qa_mode = _resolve_qa_mode(qa_mode_req, question)

    limit = max(1, min(request.top_k, TOP_K)) if TOP_K > 0 else max(1, min(request.top_k, 20))
    filter_condition = {
        "department_id": department_id,
        "is_current": True,
        "score_threshold": SCORE_THRESHOLD,
        "top_k": limit,
        "vector_weight": HYBRID_VECTOR_WEIGHT,
        "keyword_weight": HYBRID_KEYWORD_WEIGHT,
    }

    # 智能问数（db）模式：走 NL2SQL，不走向量检索 / GraphRAG
    if actual_qa_mode == "db":
        return _run_db_chat(
            current_user=current_user,
            department_id=department_id,
            question=question,
            filter_condition={**filter_condition, "qa_mode": "db"},
            started_at=started_at,
            retrieval_mode=retrieval_mode,
        )

    # 寒暄/闲聊：直接返回固定寒暄，不检索、不挂 sources、不写引用
    if _is_chitchat(question):
        answer = _chitchat_answer(question)
        _safe_write_audit(
            current_user=current_user,
            department_id=department_id,
            question=question,
            answer=answer,
            recalled_chunks=[],
            filter_condition={**filter_condition, "chitchat": True},
            citations=[],
            is_refusal=False,
            started_at=started_at,
            injection_flag=False,
            retrieval_mode=retrieval_mode,
            graph_hits=None,
            qa_mode="file",
        )
        return {
            "answer": answer,
            "sources": [],
            "graph_provenance": None,
            "retrieval_mode": retrieval_mode,
            "qa_mode": "file",
            "data_query": None,
            "error_code": None,
            "error_message": None,
        }

    # GraphRAG 模式：不走向量检索，按知识图谱实体识别 + 子图扩展回答
    if retrieval_mode == "graphrag":
        return _run_graphrag_chat(
            current_user=current_user,
            department_id=department_id,
            question=question,
            filter_condition=filter_condition,
            scene_id=scene_id,
            started_at=started_at,
        )

    try:
        vectors = embed_texts([question])
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"检索失败: {exc}")

    if not vectors:
        raise HTTPException(
            status_code=503,
            detail="向量服务未返回结果，请检查嵌入模型（Ollama / GLM）是否可用后重试",
        )

    try:
        hits = hybrid_search(
            department_id=department_id,
            query_vector=vectors[0],
            question=question,
            limit=limit,
            score_threshold=SCORE_THRESHOLD,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"检索失败: {exc}")

    # 可疑注入片段：标记 + 降权/隔离（不再整段丢弃，避免误报导致正常文档答不上来）
    suspicious_hits = [
        hit for hit in hits
        if (hit.get("payload") or {}).get("injection_suspected")
    ]
    clean_hits = [
        hit for hit in hits
        if not (hit.get("payload") or {}).get("injection_suspected")
    ]
    for hit in suspicious_hits:
        hit["score"] = float(hit.get("score") or 0.0) * SUSPICIOUS_SCORE_FACTOR

    # 审计口径：只要本次检索召回的 hits 中存在 injection_suspected=true，
    # 无论是否被剔除/是否进入 sources，injection_flag 都记 true；
    # 寒暄（不检索）、无命中、正常无注入问答为 false。
    injection_flag = bool(suspicious_hits)

    # 隔离策略：有正常片段时只用正常片段；全部可疑时降权保留作为兜底，不直接拒答
    hits = clean_hits if clean_hits else suspicious_hits

    # 完全没有任何命中：直接拒答，不调用大模型
    if not hits:
        refusal_answer = "未找到"
        _safe_write_audit(
            current_user=current_user,
            department_id=department_id,
            question=question,
            answer=refusal_answer,
            recalled_chunks=[],
            filter_condition=filter_condition,
            citations=[],
            is_refusal=True,
            started_at=started_at,
            injection_flag=injection_flag,
            retrieval_mode=retrieval_mode,
            graph_hits=None,
            qa_mode="file",
        )
        return {
            "answer": refusal_answer,
            "sources": [],
            "graph_provenance": None,
            "retrieval_mode": retrieval_mode,
            "qa_mode": "file",
            "data_query": None,
            "error_code": None,
            "error_message": None,
        }

    blocks = []
    base_sources = []
    recalled_chunks = []
    for index, hit in enumerate(hits, start=1):
        payload = hit.get("payload") or {}
        text = payload.get("text", "")
        chapter = payload.get("chapter") or ""
        page = payload.get("page") or 0
        block_suspicious = bool(payload.get("injection_suspected"))
        blocks.append(
            f"[{index}] 文件：{payload.get('filename', '未知')}"
            f"（片段 {payload.get('chunk_index', '?')}）\n{text}"
        )
        source = {
            "document_id": payload.get("document_id"),
            "filename": payload.get("filename"),
            "name": payload.get("filename"),
            "chunk_index": payload.get("chunk_index"),
            "chapter": chapter,
            "page": page,
            "timestamp": payload.get("timestamp"),
            "frame_pos": payload.get("frame_pos"),
            "score": hit.get("score"),
            "text": text,
            "source_type": payload.get("source_type") or "upload",
            "source_url": payload.get("source_url"),
            "source_path": payload.get("source_path"),
        }
        base_sources.append(source)
        recalled_chunks.append({
            **source,
            "version": payload.get("version"),
            "is_current": payload.get("is_current"),
            "injection_suspected": block_suspicious,
            "retrieval_source": hit.get("source"),
        })

    context = "\n\n".join(blocks)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"<doc>\n{context}\n</doc>"},
        {"role": "user", "content": f"问题：{question}"},
    ]

    try:
        answer = call_chat(messages)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"大模型调用失败: {exc}")

    # 保证 answer 始终是纯文本字符串，前端无需再做 Markdown 渲染
    raw_answer = answer if isinstance(answer, str) else str(answer)
    # 拒答一致性：去掉开头拒答句；若剩余无实质内容则仍按纯拒答处理（沿用原文）
    answer, had_refusal_prefix = _strip_leading_refusal(raw_answer)
    if had_refusal_prefix and not _normalize_refusal_text(answer):
        answer = raw_answer

    # 引用强制对齐：越界 [n] 直接删除
    answer = _align_citations(answer, len(base_sources))

    is_refusal = _is_refusal_answer(answer)
    final_sources = []
    if is_refusal:
        # 拒答：sources=[]、不写引用、不补 [n]
        answer = _align_citations(answer, 0)
    else:
        cited_indices = _extract_citation_indices(answer, len(base_sources))
        if cited_indices:
            # 仅保留回答真正引用的片段，并同步重编号 [n]
            selected_indices = cited_indices
            mapping = {old: new for new, old in enumerate(selected_indices, start=1)}
            answer = _renumber_citations(answer, mapping)
        else:
            # 正文没有 [n]：按回答与片段重合度匹配，只补实际用到的片段编号
            selected_indices = _match_sources_by_overlap(answer, base_sources)
            if selected_indices:
                answer = answer.rstrip() + " " + "".join(
                    f"[{new}]" for new in range(1, len(selected_indices) + 1)
                )
        final_sources = [base_sources[index - 1] for index in selected_indices]

    try:
        conn = _db_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO chat_history (question, answer, user_id, department_id, created_at) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (question, answer, current_user["id"], department_id,
                     datetime.datetime.now(datetime.timezone.utc)),
                )
            conn.commit()
        finally:
            conn.close()
        print("已保存问答记录")
    except Exception as exc:
        print(f"保存问答记录失败: {exc}")

    _safe_write_audit(
        current_user=current_user,
        department_id=department_id,
        question=question,
        answer=answer,
        recalled_chunks=recalled_chunks,
        filter_condition=filter_condition,
        citations=final_sources,
        is_refusal=is_refusal,
        started_at=started_at,
        injection_flag=injection_flag,
        retrieval_mode=retrieval_mode,
        graph_hits=None,
        qa_mode="file",
    )

    return {
        "answer": answer,
        "sources": final_sources,
        "graph_provenance": None,
        "retrieval_mode": retrieval_mode,
        "qa_mode": "file",
        "data_query": None,
        "error_code": None,
        "error_message": None,
    }
