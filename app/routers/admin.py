"""管理员接口：文档总览、索引重建、检索调试、用户管理。"""
import time
import uuid

import psycopg2.extras
from fastapi import APIRouter, Depends, HTTPException
from minio.error import S3Error
from pydantic import BaseModel
from qdrant_client.http import models as qm

from app.config import AUDIO_VIDEO_EXTS, MINIO_BUCKET, QDRANT_COLLECTION, SCORE_THRESHOLD
from app.db import _db_connection
from app.routers.audit import require_admin
from app.services.embedding import embed_texts
from app.services.graph_rag import build_provenance, expand_subgraph, find_entities
from app.services.injection import detect_injection
from app.services.parsing import chunk_text, parse_document, transcribe_media
from app.services.retrieval import hybrid_search
from app.services.storage import minio_client
from app.services.vector_store import qdrant

router = APIRouter()


class ReindexRequest(BaseModel):
    document_id: str | None = None


class RetrievalDebugRequest(BaseModel):
    question: str
    top_k: int = 5
    department_id: int | None = None
    retrieval_mode: str = "rag"  # rag | graphrag
    scene_id: int | None = None


class UserUpdateRequest(BaseModel):
    role: str | None = None
    department_id: int | None = None


def _parse_optional_int(value: str | None, field_name: str) -> int | None:
    """查询参数为空字符串时按“未传”处理；非数字返回 400。"""
    if value is None or value.strip() == "":
        return None
    try:
        return int(value.strip())
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{field_name} 参数格式错误，应为整数")


@router.get("/api/admin/documents")
def admin_list_documents(
    department_id: str | None = None,
    keyword: str | None = None,
    page: int = 1,
    page_size: int = 20,
    _admin: dict = Depends(require_admin),
):
    page = max(1, page)
    page_size = max(1, min(page_size, 100))
    department_id_value = _parse_optional_int(department_id, "department_id")

    conditions = []
    params = []
    if department_id_value is not None:
        conditions.append("d.department_id = %s")
        params.append(department_id_value)
    if keyword:
        conditions.append("d.filename ILIKE %s")
        params.append(f"%{keyword}%")
    where_sql = (" WHERE " + " AND ".join(conditions)) if conditions else ""

    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute(f"SELECT COUNT(*) AS total FROM documents d{where_sql}", params)
            total = cursor.fetchone()["total"]
            cursor.execute(
                "SELECT d.id, d.filename, d.department_id, dep.name AS department_name, "
                "d.owner_id, u.username AS uploader, d.version, d.is_current, d.chunk_count, "
                "d.injection_suspected, d.source_type, d.source_url, d.source_path, d.created_at "
                "FROM documents d "
                "LEFT JOIN departments dep ON dep.id = d.department_id "
                "LEFT JOIN users u ON u.id = d.owner_id"
                f"{where_sql} ORDER BY d.created_at DESC, d.id DESC LIMIT %s OFFSET %s",
                params + [page_size, (page - 1) * page_size],
            )
            rows = [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()

    items = []
    for row in rows:
        chunk_count = row.get("chunk_count") or 0
        items.append({
            "id": row["id"],
            "filename": row["filename"],
            "department_id": row["department_id"],
            "department_name": row.get("department_name"),
            "owner_id": row.get("owner_id"),
            "uploader": row.get("uploader"),
            "version": row.get("version"),
            "is_current": row.get("is_current"),
            "chunk_count": chunk_count,
            "status": "indexed" if chunk_count > 0 else "pending",
            "injection_suspected": bool(row.get("injection_suspected")),
            "source_type": row.get("source_type") or "upload",
            "source_url": row.get("source_url"),
            "source_path": row.get("source_path"),
            "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
        })

    return {"total": total, "page": page, "page_size": page_size, "items": items}


def _get_document_for_reindex(doc_id: str):
    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute(
                "SELECT id, filename, department_id, version, is_current, source_type, source_url, source_path "
                "FROM documents WHERE id = %s",
                (doc_id,),
            )
            row = cursor.fetchone()
            return dict(row) if row else None
    finally:
        conn.close()


def _reindex_document(
    doc: dict,
    is_current_override: bool | None = None,
    extra_delete_doc_ids: list[str] | None = None,
) -> dict:
    doc_id = doc["id"]
    try:
        objects = list(
            minio_client.list_objects(MINIO_BUCKET, prefix=f"{doc_id}/", recursive=True)
        )
    except S3Error as exc:
        raise ValueError(f"MinIO 读取失败: {exc}")
    if not objects:
        raise ValueError("原文件不存在")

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
        raise ValueError(f"MinIO 读取失败: {exc}")

    ext = "." + filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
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

    department_id = doc.get("department_id")
    version = doc.get("version") or 1
    is_current = bool(doc.get("is_current")) if is_current_override is None else is_current_override

    delete_ids = [doc_id] + [
        other_id for other_id in (extra_delete_doc_ids or []) if other_id != doc_id
    ]
    for target_doc_id in delete_ids:
        qdrant.delete(
            collection_name=QDRANT_COLLECTION,
            points_selector=qm.FilterSelector(
                filter=qm.Filter(
                    must=[
                        qm.FieldCondition(
                            key="document_id",
                            match=qm.MatchValue(value=target_doc_id),
                        )
                    ]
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
                "filename": filename,
                "department_id": department_id,
                "version": version,
                "is_current": is_current,
                "chapter": "",
                "page": 0,
                "timestamp": chunk_metas[index].get("timestamp"),
                "frame_pos": chunk_metas[index].get("frame_pos"),
                "chunk_index": index,
                "text": chunk,
                "object_name": obj.object_name,
                "created_at": time.time(),
                "injection_suspected": injection_flags[index],
                "source_type": doc.get("source_type") or "upload",
                "source_url": doc.get("source_url"),
                "source_path": doc.get("source_path"),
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
        "document_id": doc_id,
        "filename": filename,
        "status": "ok",
        "chunks": len(chunks),
        "injection_suspected": document_injection_suspected,
    }


@router.post("/api/admin/reindex")
def admin_reindex(
    request: ReindexRequest | None = None,
    _admin: dict = Depends(require_admin),
):
    document_id = request.document_id if request else None

    if document_id is not None:
        document_id = document_id.strip()
        if not document_id:
            raise HTTPException(status_code=400, detail="参数错误：document_id 不能为空字符串")
        doc = _get_document_for_reindex(document_id)
        if not doc:
            raise HTTPException(status_code=404, detail="文档不存在")
        docs = [doc]
    else:
        conn = _db_connection()
        try:
            with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
                cursor.execute(
                    "SELECT id, filename, department_id, version, is_current "
                    "FROM documents WHERE is_current = TRUE"
                )
                docs = [dict(row) for row in cursor.fetchall()]
        finally:
            conn.close()

    results = []
    success = 0
    failed = 0
    for doc in docs:
        try:
            results.append(_reindex_document(doc))
            success += 1
        except Exception as exc:
            failed += 1
            results.append({
                "document_id": doc.get("id"),
                "filename": doc.get("filename"),
                "status": "error",
                "error": str(exc),
            })

    return {
        "total": len(docs),
        "success": success,
        "failed": failed,
        "results": results,
        # 兼容别名（与接口约定表示例字段对齐）
        "reindexed": success,
        "message": "重建完成",
    }


@router.post("/api/admin/documents/{doc_id}/restore")
def admin_restore_document(doc_id: str, _admin: dict = Depends(require_admin)):
    doc = _get_document_for_reindex(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在")

    department_id = doc.get("department_id")
    if department_id is None:
        raise HTTPException(status_code=400, detail="该文档未归属部门，无法恢复")

    filename = doc["filename"]

    # 同部门同文件名的其他版本
    conn = _db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT id FROM documents "
                "WHERE department_id = %s AND filename = %s AND id <> %s",
                (department_id, filename, doc_id),
            )
            other_doc_ids = [row[0] for row in cursor.fetchall()]
    finally:
        conn.close()

    # 从 MinIO 读取该版本原文件，重新解析、检测注入、向量化；
    # 并清理该文件名其他版本及自身的旧向量后写入 Qdrant（is_current=true）
    try:
        result = _reindex_document(
            doc,
            is_current_override=True,
            extra_delete_doc_ids=other_doc_ids,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"恢复失败: {exc}")

    # 版本状态切换：其他当前版本置为非当前，目标文档恢复为当前版本
    conn = _db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "UPDATE documents SET is_current = FALSE, superseded_by = %s "
                "WHERE department_id = %s AND filename = %s AND id <> %s AND is_current = TRUE",
                (doc_id, department_id, filename, doc_id),
            )
            cursor.execute(
                "UPDATE documents SET is_current = TRUE, superseded_by = NULL WHERE id = %s",
                (doc_id,),
            )
        conn.commit()
    finally:
        conn.close()

    return {
        "message": "已恢复为当前版本",
        "document_id": doc_id,
        "filename": filename,
        "department_id": department_id,
        "version": doc.get("version"),
        "is_current": True,
        "superseded_by": None,
        "chunk_count": result.get("chunks"),
        "injection_suspected": result.get("injection_suspected"),
    }


@router.post("/api/admin/injection/rescan")
def admin_rescan_injection(_admin: dict = Depends(require_admin)):
    """按新的检测规则重扫存量文档：重算 Qdrant payload 与 documents.injection_suspected。"""
    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute("SELECT id, filename FROM documents")
            docs = [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()

    results = []
    updated = 0
    flagged = 0

    for doc in docs:
        doc_id = doc["id"]
        filename = doc["filename"] or ""
        doc_flagged = False
        scanned = 0
        try:
            next_offset = None
            while True:
                records, next_offset = qdrant.scroll(
                    collection_name=QDRANT_COLLECTION,
                    scroll_filter=qm.Filter(
                        must=[
                            qm.FieldCondition(
                                key="document_id",
                                match=qm.MatchValue(value=doc_id),
                            )
                        ]
                    ),
                    limit=256,
                    offset=next_offset,
                    with_payload=True,
                    with_vectors=False,
                )
                if not records:
                    break
                for record in records:
                    scanned += 1
                    payload = record.payload or {}
                    suspected = detect_injection(payload.get("text", ""), filename)
                    if suspected:
                        doc_flagged = True
                    if bool(payload.get("injection_suspected")) != suspected:
                        qdrant.set_payload(
                            collection_name=QDRANT_COLLECTION,
                            payload={"injection_suspected": suspected},
                            points=[record.id],
                            wait=True,
                        )
                if next_offset is None:
                    break

            conn = _db_connection()
            try:
                with conn.cursor() as cursor:
                    cursor.execute(
                        "UPDATE documents SET injection_suspected = %s WHERE id = %s",
                        (doc_flagged, doc_id),
                    )
                conn.commit()
            finally:
                conn.close()

            updated += 1
            if doc_flagged:
                flagged += 1
            results.append({
                "document_id": doc_id,
                "filename": filename,
                "points_scanned": scanned,
                "injection_suspected": doc_flagged,
                "status": "ok",
            })
        except Exception as exc:
            results.append({
                "document_id": doc_id,
                "filename": filename,
                "status": "error",
                "error": str(exc),
            })

    return {
        "total": len(docs),
        "updated": updated,
        "flagged": flagged,
        "results": results,
        # 兼容别名（与接口约定表示例字段对齐）
        "scanned_documents": updated,
        "suspicious_documents": flagged,
        "message": "重扫完成",
    }


@router.post("/api/admin/retrieval/debug")
def admin_retrieval_debug(
    request: RetrievalDebugRequest,
    current_user: dict = Depends(require_admin),
):
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="问题不能为空")

    # 管理员可指定其他部门调试；不传默认本部门
    department_id = (
        request.department_id
        if request.department_id is not None
        else current_user["department_id"]
    )
    if department_id is None:
        raise HTTPException(status_code=403, detail="当前用户未分配部门，无法检索")

    retrieval_mode = (request.retrieval_mode or "rag").strip().lower()
    if retrieval_mode not in ("rag", "graphrag"):
        raise HTTPException(status_code=400, detail="retrieval_mode 仅支持 rag 或 graphrag")

    if retrieval_mode == "graphrag":
        matched = find_entities(question, department_id, request.scene_id)
        nodes: list = []
        relations: list = []
        if matched:
            nodes, relations = expand_subgraph(
                [node["id"] for node in matched], department_id, request.scene_id
            )
        provenance = build_provenance(nodes, relations) if nodes else {"nodes": [], "relations": []}
        return {
            "question": question,
            "department_id": department_id,
            "retrieval_mode": "graphrag",
            "scene_id": request.scene_id,
            "graph_hits": {
                "nodes": provenance.get("nodes", []),
                "relations": provenance.get("relations", []),
            },
        }

    top_k = max(1, min(request.top_k, 20))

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
            limit=top_k,
            score_threshold=SCORE_THRESHOLD,
            apply_threshold=False,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"检索失败: {exc}")

    items = []
    for hit in hits:
        payload = hit.get("payload") or {}
        items.append({
            "document_id": payload.get("document_id"),
            "filename": payload.get("filename"),
            "chunk_index": payload.get("chunk_index"),
            "chapter": payload.get("chapter") or "",
            "page": payload.get("page") or 0,
            "timestamp": payload.get("timestamp"),
            "frame_pos": payload.get("frame_pos"),
            "score": hit.get("score"),
            "text": payload.get("text", ""),
            "source_type": payload.get("source_type") or "upload",
            "source_url": payload.get("source_url"),
            "source_path": payload.get("source_path"),
            "below_threshold": bool(hit.get("below_threshold")),
            "injection_suspected": bool(payload.get("injection_suspected")),
            "source": hit.get("source"),
        })

    return {
        "question": question,
        "department_id": department_id,
        "retrieval_mode": "rag",
        "top_k": top_k,
        "score_threshold": SCORE_THRESHOLD,
        "hits": items,
    }


@router.get("/api/admin/departments")
def admin_list_departments(_admin: dict = Depends(require_admin)):
    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute("SELECT id, name FROM departments ORDER BY id")
            rows = [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()

    return {"total": len(rows), "items": rows}


@router.get("/api/admin/users")
def admin_list_users(_admin: dict = Depends(require_admin)):
    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute(
                "SELECT u.id, u.username, u.role, u.department_id, d.name AS department_name "
                "FROM users u LEFT JOIN departments d ON d.id = u.department_id "
                "ORDER BY u.id"
            )
            rows = [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()

    return {"total": len(rows), "items": rows}


@router.patch("/api/admin/users/{user_id}")
def admin_update_user(
    user_id: int,
    request: UserUpdateRequest,
    current_user: dict = Depends(require_admin),
):
    if user_id == current_user["id"]:
        raise HTTPException(status_code=403, detail="不能修改自己的角色或部门")
    if request.role is None and request.department_id is None:
        raise HTTPException(status_code=400, detail="没有需要更新的字段")
    if request.role is not None and request.role not in ("admin", "user"):
        raise HTTPException(status_code=400, detail="角色只能是 admin 或 user")

    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute("SELECT id FROM users WHERE id = %s", (user_id,))
            if not cursor.fetchone():
                raise HTTPException(status_code=404, detail="用户不存在")

            if request.department_id is not None:
                cursor.execute("SELECT id FROM departments WHERE id = %s", (request.department_id,))
                if not cursor.fetchone():
                    raise HTTPException(status_code=400, detail="部门不存在")

            fields = []
            params = []
            if request.role is not None:
                fields.append("role = %s")
                params.append(request.role)
            if request.department_id is not None:
                fields.append("department_id = %s")
                params.append(request.department_id)
            params.append(user_id)
            cursor.execute(f"UPDATE users SET {', '.join(fields)} WHERE id = %s", params)

            cursor.execute(
                "SELECT u.id, u.username, u.role, u.department_id, d.name AS department_name "
                "FROM users u LEFT JOIN departments d ON d.id = u.department_id WHERE u.id = %s",
                (user_id,),
            )
            user = dict(cursor.fetchone())
        conn.commit()
    finally:
        conn.close()

    return {"message": "更新成功", "user": user}
