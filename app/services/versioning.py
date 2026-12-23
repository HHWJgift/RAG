"""文档版本管理：校验和计算、当前版本查询与升版处理。"""
import hashlib

import psycopg2.extras
from qdrant_client.http import models as qm

from app.config import QDRANT_COLLECTION
from app.db import _db_connection
from app.services.vector_store import qdrant


def calc_checksum(data: bytes) -> str:
    """计算文件内容的 sha256 校验和。"""
    return hashlib.sha256(data).hexdigest()


def _get_current_document(department_id: int, filename: str) -> dict | None:
    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute(
                "SELECT id, filename, size, chunk_count, version, checksum, is_current, superseded_by "
                "FROM documents "
                "WHERE department_id = %s AND filename = %s AND is_current = TRUE "
                "ORDER BY version DESC LIMIT 1",
                (department_id, filename),
            )
            row = cursor.fetchone()
            return dict(row) if row else None
    finally:
        conn.close()


def _get_max_version(department_id: int, filename: str) -> int:
    """同部门 + 同文件名的历史最大版本号（没有记录时为 0）。"""
    conn = _db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT COALESCE(MAX(version), 0) FROM documents "
                "WHERE department_id = %s AND filename = %s",
                (department_id, filename),
            )
            row = cursor.fetchone()
            return int(row[0] or 0) if row else 0
    finally:
        conn.close()


def _delete_document_vectors(doc_id: str) -> None:
    qdrant.delete(
        collection_name=QDRANT_COLLECTION,
        points_selector=qm.FilterSelector(
            filter=qm.Filter(
                must=[qm.FieldCondition(key="document_id", match=qm.MatchValue(value=doc_id))]
            )
        ),
        wait=True,
    )


def handle_versioning(doc_id: str, filename: str, department_id: int, checksum: str) -> dict:
    """根据 department_id + filename 判断版本走向。

    - 无当前文档：新版本号 = 同部门同文件名的 MAX(version) + 1（无历史时为 1）；
    - 当前文档 checksum 相同：不升版，返回已有文档信息（duplicate=True）；
    - checksum 不同：旧文档标记 is_current=False、superseded_by=新 doc_id，
      删除旧文档在 Qdrant 中的全部向量；
      新版本号 = 同部门同文件名的 MAX(version) + 1（避免恢复旧版后再上传重号）。

    返回：
      {
        "duplicate": bool,
        "existing": dict | None,
        "version": int,
        "is_current": bool,
        "superseded_doc_id": str | None,
      }
    """
    current = _get_current_document(department_id, filename)
    max_version = _get_max_version(department_id, filename)

    if current is None:
        return {
            "duplicate": False,
            "existing": None,
            "version": max_version + 1,
            "is_current": True,
            "superseded_doc_id": None,
        }

    if current.get("checksum") == checksum:
        return {
            "duplicate": True,
            "existing": current,
            "version": int(current.get("version") or 1),
            "is_current": True,
            "superseded_doc_id": None,
        }

    new_version = max_version + 1
    old_doc_id = current["id"]

    conn = _db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "UPDATE documents SET is_current = FALSE, superseded_by = %s WHERE id = %s",
                (doc_id, old_doc_id),
            )
        conn.commit()
    finally:
        conn.close()

    try:
        _delete_document_vectors(old_doc_id)
    except Exception as exc:
        print(f"删除旧版本 Qdrant 向量失败: {old_doc_id}: {exc}")

    return {
        "duplicate": False,
        "existing": None,
        "version": new_version,
        "is_current": True,
        "superseded_doc_id": old_doc_id,
    }


def restore_superseded_document(old_doc_id: str) -> None:
    """新版本入库失败时的补偿：把被替代的旧文档恢复为当前版本。"""
    conn = _db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "UPDATE documents SET is_current = TRUE, superseded_by = NULL WHERE id = %s",
                (old_doc_id,),
            )
        conn.commit()
    finally:
        conn.close()
