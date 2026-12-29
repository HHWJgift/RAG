"""统一接入流水线：解析 → 切片 → 注入检测 → 向量化 → Qdrant → PostgreSQL（含来源字段）。

支持 text / bytes 输入；支持 source_type、source_url / source_path、department_id、page/timestamp。
同一来源（source_type + source_url/source_path）已存在文档时更新原文档（不重复入库）。
"""
import datetime
import hashlib
import io
import mimetypes
import time
import uuid

import psycopg2.extras
from minio.error import S3Error
from qdrant_client.http import models as qm

from app.config import (
    AUDIO_VIDEO_EXTS,
    CHUNK_SIZE,
    MINIO_BUCKET,
    QDRANT_COLLECTION,
)
from app.db import _db_connection
from app.services.embedding import embed_texts
from app.services.injection import detect_injection
from app.services.parsing import chunk_text, parse_document, transcribe_media
from app.services.storage import minio_client
from app.services.vector_store import qdrant


def find_existing_document(
    department_id: int,
    source_type: str,
    source_url: str | None = None,
    source_path: str | None = None,
) -> dict | None:
    """按来源查已入库的当前文档（用于来源更新去重）。"""
    if not source_url and not source_path:
        return None
    conditions = ["department_id = %s", "source_type = %s", "is_current = TRUE"]
    params: list = [department_id, source_type]
    if source_url:
        conditions.append("source_url = %s")
        params.append(source_url)
    else:
        conditions.append("source_path = %s")
        params.append(source_path)

    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute(
                "SELECT id, filename, version, checksum, source_type, source_url, source_path, source_meta "
                f"FROM documents WHERE {' AND '.join(conditions)} ORDER BY id DESC LIMIT 1",
                params,
            )
            row = cursor.fetchone()
            return dict(row) if row else None
    finally:
        conn.close()


def ingest_content(
    *,
    department_id: int,
    filename: str,
    owner_id: int | None = None,
    data: bytes | None = None,
    text: str | None = None,
    chunks: list[str] | None = None,
    chunk_metas: list[dict] | None = None,
    preview_text: str | None = None,
    source_type: str = "upload",
    source_url: str | None = None,
    source_path: str | None = None,
    source_meta: dict | None = None,
    existing_doc: dict | None = None,
    store_minio: bool = True,
) -> dict:
    """统一接入流水线（支持 text / bytes）。

    返回 {document_id, filename, chunks, size, version, is_current, source_type,
          source_url, source_path, injection_suspected, updated}
    """
    if data is None and text is None and chunks is None:
        raise ValueError("缺少可接入内容（data / text / chunks 至少提供一项）")

    audio_chunks: list[dict] = []
    if chunks is None:
        if data is not None and text is None:
            ext = "." + filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
            if ext in AUDIO_VIDEO_EXTS:
                audio_chunks = transcribe_media(filename, data)
                chunks = [item["text"] for item in audio_chunks]
                chunk_metas = [
                    {"timestamp": item.get("timestamp"), "frame_pos": item.get("frame_pos")}
                    for item in audio_chunks
                ]
                text = "\n\n".join(chunks)
            else:
                text = parse_document(filename, data)
        if text is None:
            text = ""
        if chunks is None:
            chunks = chunk_text(text)

    if not chunks:
        raise ValueError("未解析出可用文本")

    chunk_metas = chunk_metas or [{} for _ in chunks]
    if len(chunk_metas) != len(chunks):
        chunk_metas = [{} for _ in chunks]
    if preview_text is None:
        preview_text = (text or "\n\n".join(chunks))[:300]

    injection_flags = [detect_injection(chunk, filename) for chunk in chunks]
    document_injection_suspected = any(injection_flags)

    vectors = embed_texts(chunks)
    if len(vectors) != len(chunks):
        raise ValueError("向量数量与切片数量不一致")

    effective_data = data if data is not None else (text or "\n\n".join(chunks)).encode("utf-8")
    source_meta = source_meta or {}

    doc_id = existing_doc["id"] if existing_doc else str(uuid.uuid4())
    if existing_doc and existing_doc.get("filename"):
        filename = existing_doc["filename"]
    version = int(existing_doc.get("version") or 1) if existing_doc else 1
    checksum = hashlib.sha256(effective_data).hexdigest()

    object_name = f"{doc_id}/{filename}"
    if store_minio:
        content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        try:
            minio_client.put_object(
                MINIO_BUCKET,
                object_name,
                io.BytesIO(effective_data),
                length=len(effective_data),
                content_type=content_type,
            )
        except S3Error as exc:
            raise ValueError(f"MinIO 存储失败: {exc}")

    points = [
        qm.PointStruct(
            id=str(uuid.uuid4()),
            vector=vector,
            payload={
                "document_id": doc_id,
                "filename": filename,
                "department_id": department_id,
                "version": version,
                "is_current": True,
                "chapter": "",
                "page": int(chunk_metas[index].get("page") or 0),
                "timestamp": chunk_metas[index].get("timestamp"),
                "frame_pos": chunk_metas[index].get("frame_pos"),
                "chunk_index": index,
                "text": chunk,
                "object_name": object_name if store_minio else None,
                "created_at": time.time(),
                "injection_suspected": injection_flags[index],
                "source_type": source_type,
                "source_url": source_url,
                "source_path": source_path,
            },
        )
        for index, (chunk, vector) in enumerate(zip(chunks, vectors))
    ]

    try:
        if existing_doc:
            qdrant.delete(
                collection_name=QDRANT_COLLECTION,
                points_selector=qm.FilterSelector(
                    filter=qm.Filter(
                        must=[qm.FieldCondition(key="document_id", match=qm.MatchValue(value=doc_id))]
                    )
                ),
                wait=True,
            )
        qdrant.upsert(collection_name=QDRANT_COLLECTION, points=points)

        conn = _db_connection()
        try:
            with conn.cursor() as cursor:
                if existing_doc:
                    cursor.execute(
                        "UPDATE documents SET filename = %s, size = %s, chunk_count = %s, "
                        "version = %s, checksum = %s, is_current = TRUE, superseded_by = NULL, "
                        "injection_suspected = %s, preview_text = %s, source_type = %s, "
                        "source_url = %s, source_path = %s, source_meta = %s, created_at = %s "
                        "WHERE id = %s",
                        (
                            filename,
                            len(effective_data),
                            len(chunks),
                            version,
                            checksum,
                            document_injection_suspected,
                            preview_text,
                            source_type,
                            source_url,
                            source_path,
                            psycopg2.extras.Json(source_meta),
                            datetime.datetime.now(datetime.timezone.utc),
                            doc_id,
                        ),
                    )
                    cursor.execute(
                        "UPDATE documents SET is_current = FALSE WHERE department_id = %s "
                        "AND filename = %s AND id <> %s AND is_current = TRUE",
                        (department_id, filename, doc_id),
                    )
                else:
                    cursor.execute(
                        "INSERT INTO documents "
                        "(id, filename, size, chunk_count, owner_id, department_id, version, checksum, "
                        "is_current, superseded_by, injection_suspected, preview_text, created_at, "
                        "source_type, source_url, source_path, source_meta) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (
                            doc_id,
                            filename,
                            len(effective_data),
                            len(chunks),
                            owner_id,
                            department_id,
                            version,
                            checksum,
                            True,
                            None,
                            document_injection_suspected,
                            preview_text,
                            datetime.datetime.now(datetime.timezone.utc),
                            source_type,
                            source_url,
                            source_path,
                            psycopg2.extras.Json(source_meta),
                        ),
                    )
            conn.commit()
        finally:
            conn.close()
    except Exception:
        # 回滚：删除已写入的 Qdrant 向量（新文档同时清理 MinIO 对象）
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
        except Exception:
            pass
        if not existing_doc and store_minio:
            try:
                minio_client.remove_object(MINIO_BUCKET, object_name)
            except Exception:
                pass
        raise

    return {
        "document_id": doc_id,
        "filename": filename,
        "chunks": len(chunks),
        "size": len(effective_data),
        "version": version,
        "is_current": True,
        "source_type": source_type,
        "source_url": source_url,
        "source_path": source_path,
        "injection_suspected": document_injection_suspected,
        "updated": bool(existing_doc),
    }
