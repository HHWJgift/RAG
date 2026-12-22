"""问答审计日志写入。"""
import psycopg2.extras

from app.db import _db_connection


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
) -> None:
    """将一次问答的审计记录写入 PostgreSQL audit_logs 表。"""
    conn = _db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "INSERT INTO audit_logs "
                "(user_id, username, department_id, question, answer, recalled_chunks, "
                "filter_condition, citations, is_refusal, injection_flag, latency_ms, "
                "model_name, config_version) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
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
                ),
            )
        conn.commit()
    finally:
        conn.close()
