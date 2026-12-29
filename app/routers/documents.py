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
from fastapi.responses import JSONResponse, Response, StreamingResponse
from minio.error import S3Error
from qdrant_client.http import models as qm

from app.config import (
    ALLOWED_UPLOAD_EXTS,
    AUDIO_VIDEO_EXTS,
    IMAGE_EXTS,
    MAX_UPLOAD_MB,
    MEDIA_MAX_BYTES,
    MINIO_BUCKET,
    QDRANT_COLLECTION,
)
from app.db import _db_connection, _get_document_department_info
from app.security import get_current_user
from app.services.embedding import embed_texts
from app.services.injection import detect_injection
from app.services.parsing import chunk_text, parse_document, transcribe_media
from app.services.storage import minio_client
from app.services.vector_store import qdrant
from app.services.versioning import (
    calc_checksum,
    handle_versioning,
    restore_superseded_document,
)

router = APIRouter()


def _cleanup_single_orphan_document(doc_id: str) -> None:
    """清理孤儿文档（department_id IS NULL）：Qdrant 向量 + MinIO 文件 + PostgreSQL 记录。"""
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
        print(f"已清理孤儿文档 Qdrant: {doc_id}")
    except Exception as exc:
        print(f"清理孤儿文档 Qdrant 失败: {doc_id}: {exc}")

    try:
        objects = list(
            minio_client.list_objects(MINIO_BUCKET, prefix=f"{doc_id}/", recursive=True)
        )
        for obj in objects:
            minio_client.remove_object(MINIO_BUCKET, obj.object_name)
        print(f"已清理孤儿文档 MinIO: {doc_id}（{len(objects)} 个文件）")
    except Exception as exc:
        print(f"清理孤儿文档 MinIO 失败: {doc_id}: {exc}")

    try:
        conn = _db_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("DELETE FROM documents WHERE id = %s", (doc_id,))
            conn.commit()
        finally:
            conn.close()
        print(f"已清理孤儿文档 PostgreSQL: {doc_id}")
    except Exception as exc:
        print(f"清理孤儿文档 PostgreSQL 失败: {doc_id}: {exc}")


def cleanup_orphan_documents() -> None:
    """启动时清理所有 department_id IS NULL 的孤儿文档。"""
    try:
        conn = _db_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT id FROM documents WHERE department_id IS NULL")
                rows = cursor.fetchall()
        finally:
            conn.close()
    except Exception as exc:
        print(f"查询孤儿文档失败: {exc}")
        return

    for row in rows:
        _cleanup_single_orphan_document(row[0])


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
                    f"不支持的文件类型 {ext or '(无扩展名)'}，仅支持 .pdf / .docx / .txt / .md、"
                    "图片(.jpg/.jpeg/.png/.webp)、音视频(.mp3/.wav/.m4a/.mp4/.mov)"
                )
            data = file.file.read()
            if not data:
                raise ValueError("文件为空")
            if ext in AUDIO_VIDEO_EXTS or ext in IMAGE_EXTS:
                if len(data) > MEDIA_MAX_BYTES:
                    raise ValueError(f"媒体文件超过大小限制（最大 {MEDIA_MAX_BYTES} 字节）")
            elif len(data) > MAX_UPLOAD_MB * 1024 * 1024:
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
                    "source_type": existing.get("source_type") or "upload",
                    "source_url": existing.get("source_url"),
                    "source_path": existing.get("source_path"),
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
                if ext in AUDIO_VIDEO_EXTS:
                    chunk_items = transcribe_media(filename, data)
                    chunks = [item["text"] for item in chunk_items]
                    chunk_metas = [
                        {"timestamp": item.get("timestamp"), "frame_pos": item.get("frame_pos")}
                        for item in chunk_items
                    ]
                    text = "\n\n".join(chunks)
                else:
                    text = parse_document(filename, data)
                    chunks = chunk_text(text)
                    chunk_metas = [{} for _ in chunks]
                if not chunks:
                    raise ValueError("未解析出可用文本")
                preview_text = text[:300]
                injection_flags = [detect_injection(chunk, filename) for chunk in chunks]
                document_injection_suspected = any(injection_flags)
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
                            "timestamp": chunk_metas[index].get("timestamp"),
                            "frame_pos": chunk_metas[index].get("frame_pos"),
                            "chunk_index": index,
                            "text": chunk,
                            "object_name": object_name,
                            "created_at": time.time(),
                            "injection_suspected": injection_flags[index],
                            "source_type": "upload",
                            "source_url": None,
                            "source_path": None,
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
                            "version, checksum, is_current, superseded_by, injection_suspected, "
                            "preview_text, source_type, source_url, source_path, source_meta, created_at) "
                            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                            (doc_id, filename, len(data), len(chunks), owner_id, department_id,
                             version_info["version"], checksum, True, None,
                             document_injection_suspected, preview_text,
                             "upload", None, None, psycopg2.extras.Json({"ext": ext}),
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

            # 新版本全部成功后，再删除旧版本向量（先成功再删旧向量：失败时旧版仍可检索）
            if superseded_doc_id:
                try:
                    qdrant.delete(
                        collection_name=QDRANT_COLLECTION,
                        points_selector=qm.FilterSelector(
                            filter=qm.Filter(
                                must=[qm.FieldCondition(
                                    key="document_id",
                                    match=qm.MatchValue(value=superseded_doc_id),
                                )]
                            )
                        ),
                        wait=True,
                    )
                except Exception as delete_exc:
                    print(f"删除旧版本 Qdrant 向量失败: {superseded_doc_id}: {delete_exc}")

            results.append({
                "filename": filename,
                "status": "ok",
                "document_id": doc_id,
                "chunks": len(chunks),
                "size": len(data),
                "version": version_info["version"],
                "is_current": True,
                "superseded_doc_id": superseded_doc_id,
                "source_type": "upload",
                "source_url": None,
                "source_path": None,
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

    # 全部失败时返回非 2xx，避免前端误判成功；部分失败时保持 200 并在列表中带 error 项
    if results and not any(item.get("status") == "ok" for item in results):
        return JSONResponse(status_code=400, content=results)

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
        "SELECT id, filename, size, version, is_current, preview_text, "
        "source_type, source_url, source_path, source_meta, created_at "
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
            "previewText": row.get("preview_text") or "",
            "size": row["size"],
            "version": row.get("version"),
            "is_current": row.get("is_current"),
            "source_type": row.get("source_type") or "upload",
            "source_url": row.get("source_url"),
            "source_path": row.get("source_path"),
            "source_meta": row.get("source_meta") or {},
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
    exists, doc_department = _get_document_department_info(doc_id)
    if not exists:
        raise HTTPException(status_code=404, detail="文档不存在")
    if doc_department is None or doc_department != current_user["department_id"]:
        if doc_department is None:
            _cleanup_single_orphan_document(doc_id)
            raise HTTPException(status_code=403, detail="无权访问该文档")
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


@router.get("/api/documents/{doc_id}/preview_text")
def preview_document_text(doc_id: str, current_user: dict = Depends(get_current_user)):
    """在线文本预览：docx（及 txt/md）用 MarkItDown 解析为纯文本返回；PDF/图片仍走原文件流接口。"""
    exists, doc_department = _get_document_department_info(doc_id)
    if not exists:
        raise HTTPException(status_code=404, detail="文档不存在")
    if doc_department is None:
        _cleanup_single_orphan_document(doc_id)
        raise HTTPException(status_code=403, detail="无权访问该文档")
    if doc_department != current_user["department_id"]:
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
    ext = os.path.splitext(filename)[1].lower()
    if ext not in {".docx", ".txt", ".md", ".markdown"}:
        raise HTTPException(
            status_code=400,
            detail="该文件格式不支持文本预览，请使用原文件流接口 /api/documents/{doc_id} 预览或下载",
        )

    try:
        response = minio_client.get_object(MINIO_BUCKET, obj.object_name)
        try:
            data = response.read()
        finally:
            response.close()
            response.release_conn()
    except S3Error as exc:
        raise HTTPException(status_code=500, detail=f"MinIO 读取失败: {exc}")

    try:
        text = parse_document(filename, data)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"文档文本解析失败: {exc}")

    if not text or not text.strip():
        raise HTTPException(status_code=422, detail="文档文本解析结果为空")

    return Response(content=text, media_type="text/plain")


def _index_previous_version(
    doc_id: str,
    filename: str,
    department_id: int,
    version: int,
    source_type: str | None = None,
    source_url: str | None = None,
    source_path: str | None = None,
) -> dict:
    """删除当前版本后恢复旧版本索引：读 MinIO 原文件 → 解析/切片/检测注入/向量化 → Qdrant。"""
    objects = list(minio_client.list_objects(MINIO_BUCKET, prefix=f"{doc_id}/", recursive=True))
    if not objects:
        raise ValueError("原文件不存在")
    obj = objects[0]
    stored_name = obj.object_name.split("/", 1)[1] if "/" in obj.object_name else obj.object_name
    try:
        response = minio_client.get_object(MINIO_BUCKET, obj.object_name)
        try:
            data = response.read()
        finally:
            response.close()
            response.release_conn()
    except S3Error as exc:
        raise ValueError(f"MinIO 读取失败: {exc}")

    ext = os.path.splitext(stored_name)[1].lower()
    if ext in AUDIO_VIDEO_EXTS:
        chunk_items = transcribe_media(stored_name, data)
        chunks = [item["text"] for item in chunk_items]
        chunk_metas = [
            {"timestamp": item.get("timestamp"), "frame_pos": item.get("frame_pos")}
            for item in chunk_items
        ]
        text = "\n\n".join(chunks)
    else:
        text = parse_document(stored_name, data)
        chunks = chunk_text(text)
        chunk_metas = [{} for _ in chunks]
    if not chunks:
        raise ValueError("未解析出可用文本")
    preview_text = text[:300]
    injection_flags = [detect_injection(chunk, stored_name) for chunk in chunks]
    document_injection_suspected = any(injection_flags)
    vectors = embed_texts(chunks)
    if len(vectors) != len(chunks):
        raise ValueError("向量数量与切片数量不一致")

    qdrant.delete(
        collection_name=QDRANT_COLLECTION,
        points_selector=qm.FilterSelector(
            filter=qm.Filter(
                must=[qm.FieldCondition(key="document_id", match=qm.MatchValue(value=doc_id))]
            )
        ),
        wait=True,
    )
    points = [
        qm.PointStruct(
            id=str(uuid.uuid4()),
            vector=vector,
            payload={
                "document_id": doc_id,
                "filename": stored_name,
                "department_id": department_id,
                "version": version,
                "is_current": True,
                "chapter": "",
                "page": 0,
                "timestamp": chunk_metas[index].get("timestamp"),
                "frame_pos": chunk_metas[index].get("frame_pos"),
                "chunk_index": index,
                "text": chunk,
                "object_name": obj.object_name,
                "created_at": time.time(),
                "injection_suspected": injection_flags[index],
                "source_type": source_type or "upload",
                "source_url": source_url,
                "source_path": source_path,
            },
        )
        for index, (chunk, vector) in enumerate(zip(chunks, vectors))
    ]
    qdrant.upsert(collection_name=QDRANT_COLLECTION, points=points)

    conn = _db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "UPDATE documents SET chunk_count = %s, injection_suspected = %s, "
                "preview_text = %s WHERE id = %s",
                (len(chunks), document_injection_suspected, preview_text, doc_id),
            )
        conn.commit()
    finally:
        conn.close()

    return {
        "chunk_count": len(chunks),
        "injection_suspected": document_injection_suspected,
    }


@router.delete("/api/documents/{doc_id}")
def delete_document(doc_id: str, current_user: dict = Depends(get_current_user)):
    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute(
                "SELECT id, filename, department_id, version, is_current "
                "FROM documents WHERE id = %s",
                (doc_id,),
            )
            row = cursor.fetchone()
            doc_info = dict(row) if row else None
    finally:
        conn.close()

    if not doc_info:
        raise HTTPException(status_code=404, detail="文档不存在")

    is_admin = current_user.get("role") == "admin"
    doc_department = doc_info.get("department_id")
    if doc_department is None:
        _cleanup_single_orphan_document(doc_id)
        raise HTTPException(status_code=403, detail="无权删除该文档")
    if not is_admin and doc_department != current_user["department_id"]:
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

    response = {"deleted": doc_id, "files": removed_files}

    # ===== 4. 删除的是当前版本：恢复最大 version 的旧版为当前版本并重建索引 =====
    if doc_info.get("is_current"):
        conn = _db_connection()
        try:
            with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
                cursor.execute(
                    "SELECT id, filename, department_id, version, source_type, source_url, source_path "
                    "FROM documents WHERE department_id = %s AND filename = %s AND id <> %s "
                    "ORDER BY version DESC LIMIT 1",
                    (doc_department, doc_info["filename"], doc_id),
                )
                prev_row = cursor.fetchone()
                previous_doc = dict(prev_row) if prev_row else None
        finally:
            conn.close()

        if previous_doc is None:
            response["restored_document_id"] = None
            response["restored_version"] = None
            response["message"] = "已删除当前版本，该文件已无可用旧版本"
            return response

        try:
            restored = _index_previous_version(
                previous_doc["id"],
                previous_doc["filename"],
                doc_department,
                int(previous_doc.get("version") or 1),
                previous_doc.get("source_type"),
                previous_doc.get("source_url"),
                previous_doc.get("source_path"),
            )
        except Exception as exc:
            print(f"恢复旧版本文档索引失败: {previous_doc['id']}: {exc}")
            response["restored_document_id"] = None
            response["restored_version"] = None
            response["message"] = f"已删除当前版本，但恢复旧版本索引失败: {exc}"
            return response

        conn = _db_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "UPDATE documents SET is_current = FALSE "
                    "WHERE department_id = %s AND filename = %s",
                    (doc_department, doc_info["filename"]),
                )
                cursor.execute(
                    "UPDATE documents SET is_current = TRUE, superseded_by = NULL WHERE id = %s",
                    (previous_doc["id"],),
                )
            conn.commit()
        finally:
            conn.close()

        response["restored_document_id"] = previous_doc["id"]
        response["restored_version"] = previous_doc.get("version")
        response["restored_chunks"] = restored.get("chunk_count")
        response["message"] = f"已删除当前版本，并恢复 v{previous_doc.get('version')} 为当前版本"
        return response

    response["message"] = "已删除历史版本"
    return response
