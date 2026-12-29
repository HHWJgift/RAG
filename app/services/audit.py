"""问答审计日志写入。"""
import datetime
import json

import psycopg2.extras

from app.db import _db_connection


def log_audit_failure(
    *,
    user_id: int,
    username: str,
    department_id: int | None,
    question: str,
    error: Exception,
) -> None:
    """结构化输出审计写入失败日志（标准输出，随容器日志 / docker logs 落盘）。"""
    entry = {
        "event": "audit_write_failed",
        "time": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "user_id": user_id,
        "username": username,
        "department_id": department_id,
        "question": (question or "")[:200],
        "error": str(error),
    }
    # 标准输出：uvicorn 会捕获并写入 stdout，`docker compose logs app` 可见。
    print(json.dumps(entry, ensure_ascii=False), flush=True)


def write_audit_log(
    user_id: int,
    username: str,
    department_id: int | None,
    question: str,
    answer: str,
    recalled_chunks,
    filter_condition,
    citations,
    is_refusal: bool,
    latency_ms: int,
    model_name: str,
    config_version: str,
    injection_flag: bool = False,
    retrieval_mode: str = "rag",
    graph_hits=None,
) -> None:
    """将一次问答的审计记录写入 PostgreSQL audit_logs 表。"""
    conn = _db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "INSERT INTO audit_logs "
                "(user_id, username, department_id, question, answer, recalled_chunks, "
                "filter_condition, citations, is_refusal, injection_flag, latency_ms, "
                "model_name, config_version, retrieval_mode, graph_hits) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    user_id,
                    username,
                    department_id,
                    question,
                    answer,
                    psycopg2.extras.Json(recalled_chunks),
                    psycopg2.extras.Json(filter_condition),
                    psycopg2.extras.Json(citations),
                    is_refusal,
                    injection_flag,
                    latency_ms,
                    model_name,
                    config_version,
                    retrieval_mode,
                    psycopg2.extras.Json(graph_hits) if graph_hits is not None else None,
                ),
            )
        conn.commit()
    finally:
        conn.close()
