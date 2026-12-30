"""管理员审计查询接口（仅 role=admin 可访问）。"""
import csv
import io
import json
from datetime import datetime

import psycopg2.extras
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.db import _db_connection
from app.security import get_current_user

router = APIRouter()


def require_admin(current_user: dict = Depends(get_current_user)) -> dict:
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="需要管理员权限")
    return current_user


def _parse_time(value: str | None, field_name: str) -> datetime | None:
    if not value:
        return None
    try:
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        return datetime.fromisoformat(text)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"{field_name} 时间格式错误，请使用 ISO 格式，例如 2026-01-01T00:00:00",
        )


def _parse_department_id(value: str | None) -> int | None:
    """department_id 为空字符串时按“未传”处理；非数字返回 400。"""
    if value is None or value.strip() == "":
        return None
    try:
        return int(value.strip())
    except ValueError:
        raise HTTPException(status_code=400, detail="department_id 参数格式错误，应为整数")


def _build_audit_where(
    username: str | None,
    department_id: int | None,
    is_refusal: bool | None,
    start_time: str | None,
    end_time: str | None,
):
    conditions = []
    params = []
    if username:
        conditions.append("username ILIKE %s")
        params.append(f"%{username}%")
    if department_id is not None:
        conditions.append("department_id = %s")
        params.append(department_id)
    if is_refusal is not None:
        conditions.append("is_refusal = %s")
        params.append(is_refusal)
    start_dt = _parse_time(start_time, "start_time")
    end_dt = _parse_time(end_time, "end_time")
    if start_dt is not None:
        conditions.append("created_at >= %s")
        params.append(start_dt)
    if end_dt is not None:
        conditions.append("created_at <= %s")
        params.append(end_dt)
    where_sql = (" WHERE " + " AND ".join(conditions)) if conditions else ""
    return where_sql, params


@router.get("/api/admin/audits")
def list_audits(
    username: str | None = None,
    department_id: str | None = None,
    is_refusal: bool | None = None,
    start_time: str | None = None,
    end_time: str | None = None,
    page: int = 1,
    page_size: int = 20,
    _admin: dict = Depends(require_admin),
):
    page = max(1, page)
    page_size = max(1, min(page_size, 100))
    department_id_value = _parse_department_id(department_id)
    where_sql, params = _build_audit_where(
        username, department_id_value, is_refusal, start_time, end_time
    )

    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute(f"SELECT COUNT(*) AS total FROM audit_logs{where_sql}", params)
            total = cursor.fetchone()["total"]
            cursor.execute(
                "SELECT id, user_id, username, department_id, question, answer, "
                "is_refusal, injection_flag, retrieval_mode, graph_hits, latency_ms, "
                "model_name, config_version, "
                "qa_mode, nl2sql_query, nl2sql_table, nl2sql_status, nl2sql_error, created_at "
                f"FROM audit_logs{where_sql} "
                "ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s",
                params + [page_size, (page - 1) * page_size],
            )
            rows = [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()

    items = []
    for item in rows:
        if item.get("created_at") is not None:
            item["created_at"] = item["created_at"].isoformat()
        items.append(item)

    return {"total": total, "page": page, "page_size": page_size, "items": items}


@router.get("/api/admin/audits/export")
def export_audits(
    username: str | None = None,
    department_id: str | None = None,
    is_refusal: bool | None = None,
    start_time: str | None = None,
    end_time: str | None = None,
    _admin: dict = Depends(require_admin),
):
    department_id_value = _parse_department_id(department_id)
    where_sql, params = _build_audit_where(
        username, department_id_value, is_refusal, start_time, end_time
    )

    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute(
                "SELECT id, user_id, username, department_id, question, answer, recalled_chunks, "
                "filter_condition, citations, is_refusal, injection_flag, retrieval_mode, graph_hits, "
                "latency_ms, model_name, "
                "config_version, qa_mode, nl2sql_query, nl2sql_table, nl2sql_status, nl2sql_error, "
                f"created_at FROM audit_logs{where_sql} ORDER BY created_at DESC, id DESC",
                params,
            )
            rows = [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        "id", "user_id", "username", "department_id", "question", "answer",
        "recalled_chunks", "filter_condition", "citations", "is_refusal", "injection_flag",
        "retrieval_mode", "graph_hits",
        "latency_ms", "model_name", "config_version",
        "qa_mode", "nl2sql_query", "nl2sql_table", "nl2sql_status", "nl2sql_error",
        "created_at",
    ])
    for row in rows:
        writer.writerow([
            row["id"],
            row["user_id"],
            row["username"],
            row["department_id"],
            row["question"],
            row["answer"],
            json.dumps(row["recalled_chunks"], ensure_ascii=False),
            json.dumps(row["filter_condition"], ensure_ascii=False),
            json.dumps(row["citations"], ensure_ascii=False),
            row["is_refusal"],
            row["injection_flag"],
            row.get("retrieval_mode"),
            json.dumps(row.get("graph_hits"), ensure_ascii=False)
            if row.get("graph_hits") is not None
            else "",
            row["latency_ms"],
            row["model_name"],
            row["config_version"],
            row.get("qa_mode"),
            row.get("nl2sql_query"),
            row.get("nl2sql_table"),
            row.get("nl2sql_status"),
            row.get("nl2sql_error"),
            row["created_at"].isoformat() if row["created_at"] else "",
        ])

    headers = {"Content-Disposition": "attachment; filename=audit_logs.csv"}
    return StreamingResponse(iter(["\ufeff" + buffer.getvalue()]), media_type="text/csv", headers=headers)


@router.get("/api/admin/audits/{audit_id}")
def get_audit_detail(audit_id: int, _admin: dict = Depends(require_admin)):
    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute(
                "SELECT id, user_id, username, department_id, question, answer, recalled_chunks, "
                "filter_condition, citations, is_refusal, injection_flag, retrieval_mode, graph_hits, "
                "latency_ms, model_name, "
                "config_version, qa_mode, nl2sql_query, nl2sql_table, nl2sql_status, nl2sql_error, "
                "created_at FROM audit_logs WHERE id = %s",
                (audit_id,),
            )
            row = cursor.fetchone()
            item = dict(row) if row else None
    finally:
        conn.close()

    if not item:
        raise HTTPException(status_code=404, detail="审计记录不存在")

    if item.get("created_at") is not None:
        item["created_at"] = item["created_at"].isoformat()
    return item
