"""文档相关路由：上传、列表、预览、删除。"""
import datetime
import io
import mimetypes
import os
import time
import uuid
from urllib.parse import quote

import psycopg2.extras
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from minio.error import S3Error
from qdrant_client.http import models as qm

from app.config import (
    ALLOWED_UPLOAD_EXTS,
    MAX_UPLOAD_MB,
    MINIO_BUCKET,
    QDRANT_COLLECTION,
)
from app.db import _db_connection, _get_document_department
from app.security import get_current_user
from app.services.embedding import embed_texts
from app.services.parsing import chunk_text, parse_document
from app.services.storage import minio_client
from app.services.vector_store import qdrant
from app.services.versioning import (
    calc_checksum,
    handle_versioning,
    restore_superseded_document,
)

router = APIRouter()


@router.post("/api/documents")
def upload_document(
    files: list[UploadFile] = File(...),
    current_user: dict = Depends(get_current_user),
):
    owner_id = current_user["id"]
    department_id = current_user["department_id"]
    if department_id is None:
        raise HTTPException(status_code=403, detail="当前用户未分配部门，无法上传文档")

    results = []

    for file in files:
        filename = os.path.basename(file.filename or "unnamed")
        superseded_doc_id = None
        try:
            ext = os.path.splitext(filename)[1].lower()
            if ext not in ALLOWED_UPLOAD_EXTS:
                raise ValueError(
                    f"不支持的文件类型 {ext or '(无扩展名)'}，仅支持 .pdf / .docx / .txt / .md"
                )
            data = file.file.read()
            if not data:
                raise ValueError("文件为空")
            if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
                raise ValueError(f"文件超过 {MAX_UPLOAD_MB}MB 限制")

            doc_id = str(uuid.uuid4())
            checksum = calc_checksum(data)
            version_info = handle_versioning(doc_id, filename, department_id, checksum)
            superseded_doc_id = version_info["superseded_doc_id"]

            if version_info["duplicate"]:
                existing = version_info["existing"] or {}
                results.append({
                    "filename": filename,
                    "status": "ok",
                    "document_id": existing.get("id"),
                    "chunks": existing.get("chunk_count"),
                    "size": existing.get("size"),
                    "version": existing.get("version", 1),
                    "is_current": True,
                    "superseded_doc_id": None,
                    "message": "文件内容未变化，未创建新版本",
                })
                continue

            object_name = f"{doc_id}/{filename}"
            content_type = file.content_type or mimetypes.guess_type(filename)[0] or "application/octet-stream"

            try:
                minio_client.put_object(
                    MINIO_BUCKET,
                    object_name,
                    io.BytesIO(data),
                    length=len(data),
                    content_type=content_type,
                )
            except S3Error as exc:
                raise ValueError(f"MinIO 存储失败: {exc}")

            try:
                text = parse_document(filename, data)
                chunks = chunk_text(text)
                if not chunks:
                    raise ValueError("未解析出可用文本")
                vectors = embed_texts(chunks)
                if len(vectors) != len(chunks):
                    raise ValueError("向量数量与切片数量不一致")

                points = [
                    qm.PointStruct(
                        id=str(uuid.uuid4()),
                        vector=vector,
                        payload={
                            "document_id": doc_id,
                            "filename": filename,
                            "department_id": department_id,
                            "version": version_info["version"],
                            "is_current": True,
                            "chapter": "",
                            "page": 0,
                            "chunk_index": index,
                            "text": chunk,
                            "object_name": object_name,
                            "created_at": time.time(),
                        },
                    )
                    for index, (chunk, vector) in enumerate(zip(chunks, vectors))
                ]
                qdrant.upsert(collection_name=QDRANT_COLLECTION, points=points)
            except Exception as exc:
                try:
                    minio_client.remove_object(MINIO_BUCKET, object_name)
                except Exception:
                    pass
                raise ValueError(f"入库失败: {exc}")

            try:
                conn = _db_connection()
                try:
                    with conn.cursor() as cursor:
                        cursor.execute(
                            "INSERT INTO documents "
                            "(id, filename, size, chunk_count, owner_id, department_id, "
                            "version, checksum, is_current, superseded_by, created_at) "
                            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                            (doc_id, filename, len(data), len(chunks), owner_id, department_id,
                             version_info["version"], checksum, True, None,
                             datetime.datetime.now(datetime.timezone.utc)),
                        )
                    conn.commit()
                finally:
                    conn.close()
            except Exception as exc:
                # 事务回滚：数据库写入失败时，删除已写入的 Qdrant 向量与 MinIO 文件
                try:
                    qdrant.delete(
                        collection_name=QDRANT_COLLECTION,
                        points_selector=qm.FilterSelector(
                            filter=qm.Filter(
                                must=[qm.FieldCondition(key="document_id", match=qm.MatchValue(value=doc_id))]
                            )
                        ),
                        wait=True,
                    )
                except Exception as rollback_exc:
                    print(f"回滚 Qdrant 失败: {rollback_exc}")
                try:
                    minio_client.remove_object(MINIO_BUCKET, object_name)
                except Exception as rollback_exc:
                    print(f"回滚 MinIO 失败: {rollback_exc}")
                raise ValueError(f"数据库写入失败，已回滚: {exc}")

            results.append({
                "filename": filename,
                "status": "ok",
                "document_id": doc_id,
                "chunks": len(chunks),
                "size": len(data),
                "version": version_info["version"],
                "is_current": True,
                "superseded_doc_id": superseded_doc_id,
            })
        except Exception as exc:
            if superseded_doc_id:
                try:
                    restore_superseded_document(superseded_doc_id)
                except Exception as restore_exc:
                    print(f"恢复旧版本为当前版本失败: {restore_exc}")
            results.append({
                "filename": filename,
                "status": "error",
                "error": str(exc),
            })

    return results


@router.get("/api/documents")
def list_documents(
    show_all: bool = False,
    current_user: dict = Depends(get_current_user),
):
    department_id = current_user["department_id"]
    if department_id is None:
        raise HTTPException(status_code=403, detail="当前用户未分配部门，无法查看文档列表")

    sql = (
        "SELECT id, filename, size, version, is_current, created_at "
        "FROM documents WHERE department_id = %s"
    )
    if not show_all:
        sql += " AND is_current = TRUE"

    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute(sql, (department_id,))
            rows = [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()

    return [
        {
            "id": row["id"],
            "name": row["filename"],
            "previewText": "",
            "size": row["size"],
            "version": row.get("version"),
            "is_current": row.get("is_current"),
            "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
        }
        for row in rows
    ]


@router.get("/api/documents/{doc_id}")
def preview_document(
    doc_id: str,
    download: bool = False,
    current_user: dict = Depends(get_current_user),
):
    doc_department = _get_document_department(doc_id)
    if doc_department is not None and doc_department != current_user["department_id"]:
        raise HTTPException(status_code=403, detail="无权访问其他部门的文档")

    try:
        objects = list(
            minio_client.list_objects(MINIO_BUCKET, prefix=f"{doc_id}/", recursive=True)
        )
    except S3Error as exc:
        raise HTTPException(status_code=500, detail=f"MinIO 读取失败: {exc}")

    if not objects:
        raise HTTPException(status_code=404, detail="文档不存在")

    obj = objects[0]
    filename = obj.object_name.split("/", 1)[1] if "/" in obj.object_name else obj.object_name
    try:
        response = minio_client.get_object(MINIO_BUCKET, obj.object_name)
        try:
            data = response.read()
        finally:
            response.close()
            response.release_conn()
    except S3Error as exc:
        raise HTTPException(status_code=500, detail=f"MinIO 读取失败: {exc}")

    media_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    disposition = "attachment" if download else "inline"
    headers = {"Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(filename)}"}
    return StreamingResponse(io.BytesIO(data), media_type=media_type, headers=headers)


@router.delete("/api/documents/{doc_id}")
def delete_document(doc_id: str, current_user: dict = Depends(get_current_user)):
    doc_department = _get_document_department(doc_id)
    if doc_department is not None and doc_department != current_user["department_id"]:
        raise HTTPException(status_code=403, detail="无权删除其他部门的文档")

    # ===== 1. Qdrant：先删向量，失败立即报错（保留 DB 记录便于重试） =====
    try:
        qdrant.delete(
            collection_name=QDRANT_COLLECTION,
            points_selector=qm.FilterSelector(
                filter=qm.Filter(
                    must=[qm.FieldCondition(key="document_id", match=qm.MatchValue(value=doc_id))]
                )
            ),
            wait=True,
        )
        print(f"已清理 Qdrant: {doc_id}")
    except Exception as exc:
        print(f"清理 Qdrant 失败: {exc}")
        raise HTTPException(status_code=500, detail=f"删除向量失败: {exc}")

    # ===== 2. MinIO：删除该文档前缀下的所有原始文件，失败立即报错 =====
    removed_files = 0
    try:
        objects = list(minio_client.list_objects(MINIO_BUCKET, prefix=f"{doc_id}/", recursive=True))
        for obj in objects:
            minio_client.remove_object(MINIO_BUCKET, obj.object_name)
            removed_files += 1
        print(f"已清理 MinIO: {doc_id}（{removed_files} 个文件）")
    except S3Error as exc:
        print(f"清理 MinIO 失败: {exc}")
        raise HTTPException(status_code=500, detail=f"删除文件失败: {exc}")

    # ===== 3. PostgreSQL：外部存储清理完成后，最后删元数据 =====
    removed_records = 0
    try:
        conn = _db_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("DELETE FROM documents WHERE id = %s", (doc_id,))
                removed_records = cursor.rowcount
            conn.commit()
        finally:
            conn.close()
        print(f"已清理 PostgreSQL: {doc_id}（{removed_records} 条记录）")
    except Exception as exc:
        print(f"清理 PostgreSQL 失败: {exc}")
        raise HTTPException(status_code=500, detail=f"删除数据库记录失败: {exc}")

    if removed_records == 0 and removed_files == 0:
        raise HTTPException(status_code=404, detail="文档不存在")

    return {"deleted": doc_id, "files": removed_files}
