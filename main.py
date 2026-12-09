"""知识库 RAG 后端（v0.1）

接口：
  GET    /health                服务健康检查
  POST   /api/documents         上传文档（解析 -> 切片 -> 向量化 -> Qdrant）
  GET    /api/documents         文档列表
  GET    /api/documents/{id}    文档预览/下载
  DELETE /api/documents/{id}    删除文档（MinIO + Qdrant）
  POST   /api/chat              RAG 问答（检索 -> 大模型 -> 答案）

依赖服务（docker compose 内部地址）：
  Qdrant    http://qdrant:6333
  Ollama    http://ollama:11434
  MinIO     minio:9000
"""

import base64
import datetime
import io
import mimetypes
import os
import re
import time
import uuid
from contextlib import asynccontextmanager
from urllib.parse import quote

import httpx
import psycopg2
import psycopg2.extras
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
from markitdown import MarkItDown
from minio import Minio
from minio.error import S3Error
from pydantic import BaseModel
from qdrant_client import QdrantClient
from qdrant_client.http import models as qm

# ===== 基础配置（都可由环境变量覆盖） =====
QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")
QDRANT_COLLECTION = os.getenv("QDRANT_COLLECTION", "documents")

EMBEDDING_PROVIDER = os.getenv("EMBEDDING_PROVIDER", "ollama")  # ollama | glm
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "bge-m3")
EMBEDDING_DIM = int(os.getenv("EMBEDDING_DIM", "1024"))
EMBED_BATCH = int(os.getenv("EMBED_BATCH", "16"))

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
LOCAL_CHAT_MODEL = os.getenv("LOCAL_CHAT_MODEL", "qwen3.5:4b")

CHAT_PROVIDER = os.getenv("CHAT_PROVIDER", "ollama")  # ollama | deepseek
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
DEEPSEEK_CHAT_MODEL = os.getenv("DEEPSEEK_CHAT_MODEL", "deepseek-4.1-flash")

ZHIPU_API_KEY = os.getenv("ZHIPU_API_KEY", "")
GLM_BASE_URL = os.getenv("GLM_BASE_URL", "https://open.bigmodel.cn/api/paas/v4")
GLM_EMBEDDING_MODEL = os.getenv("GLM_EMBEDDING_MODEL", "glm-embedding")

MINIO_ENDPOINT = os.getenv("MINIO_ENDPOINT", "localhost:9000")
MINIO_ACCESS_KEY = os.getenv("MINIO_ACCESS_KEY", "minioadmin")
MINIO_SECRET_KEY = os.getenv("MINIO_SECRET_KEY", "minioadmin123")
MINIO_BUCKET = os.getenv("MINIO_BUCKET", "rag-documents")
MINIO_SECURE = os.getenv("MINIO_SECURE", "false").lower() == "true"

DB_HOST = os.getenv("DB_HOST", "postgres")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_USER = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("POSTGRES_PASSWORD", "rag123456")
DB_NAME = os.getenv("POSTGRES_DB", "rag")

CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "800"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "150"))
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "50"))

TEXT_EXTS = {".txt", ".md", ".markdown", ".csv", ".log"}

qdrant = QdrantClient(url=QDRANT_URL)
minio_client = Minio(
    MINIO_ENDPOINT,
    access_key=MINIO_ACCESS_KEY,
    secret_key=MINIO_SECRET_KEY,
    secure=MINIO_SECURE,
)
markitdown = MarkItDown()


# ===== 初始化 =====
def ensure_bucket() -> None:
    if not minio_client.bucket_exists(MINIO_BUCKET):
        minio_client.make_bucket(MINIO_BUCKET)


def ensure_collection() -> None:
    if not qdrant.collection_exists(QDRANT_COLLECTION):
        qdrant.create_collection(
            collection_name=QDRANT_COLLECTION,
            vectors_config=qm.VectorParams(size=EMBEDDING_DIM, distance=qm.Distance.COSINE),
        )


def _db_connection():
    return psycopg2.connect(
        host=DB_HOST,
        port=DB_PORT,
        user=DB_USER,
        password=DB_PASSWORD,
        dbname=DB_NAME,
    )


def init_postgres() -> None:
    conn = _db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "CREATE TABLE IF NOT EXISTS documents ("
                "id VARCHAR(36) PRIMARY KEY, "
                "filename VARCHAR(255), "
                "size INT, "
                "chunk_count INT, "
                "created_at TIMESTAMP)"
            )
        conn.commit()
    finally:
        conn.close()


def init_with_retry() -> None:
    last_error = None
    for _ in range(30):
        try:
            ensure_bucket()
            ensure_collection()
            return
        except Exception as exc:  # 等 qdrant/minio 就绪
            last_error = exc
            time.sleep(2)
    raise RuntimeError(f"初始化依赖服务失败: {last_error}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_with_retry()
    init_postgres()
    yield


app = FastAPI(title="RAG Knowledge Base API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ===== 向量模型 =====
def embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    if EMBEDDING_PROVIDER.lower() == "glm":
        return _embed_glm(texts)
    return _embed_ollama(texts)


def _embed_ollama(texts: list[str]) -> list[list[float]]:
    vectors: list[list[float]] = []
    for start in range(0, len(texts), EMBED_BATCH):
        batch = texts[start:start + EMBED_BATCH]
        with httpx.Client(timeout=300) as client:
            resp = client.post(
                f"{OLLAMA_BASE_URL}/api/embed",
                json={"model": EMBEDDING_MODEL, "input": batch},
            )
            resp.raise_for_status()
            vectors.extend(resp.json()["embeddings"])
    return vectors


def _embed_glm(texts: list[str]) -> list[list[float]]:
    if not ZHIPU_API_KEY:
        raise RuntimeError("EMBEDDING_PROVIDER=glm 但未配置 ZHIPU_API_KEY")
    vectors: list[list[float]] = []
    headers = {"Authorization": f"Bearer {ZHIPU_API_KEY}"}
    for start in range(0, len(texts), EMBED_BATCH):
        batch = texts[start:start + EMBED_BATCH]
        with httpx.Client(timeout=300) as client:
            resp = client.post(
                f"{GLM_BASE_URL}/embeddings",
                headers=headers,
                json={"model": GLM_EMBEDDING_MODEL, "input": batch},
            )
            resp.raise_for_status()
            items = sorted(resp.json()["data"], key=lambda item: item.get("index", 0))
            vectors.extend(item["embedding"] for item in items)
    return vectors


# ===== 文档解析与切片 =====
def _parse_with_glm_ocr(data: bytes) -> str:
    if not ZHIPU_API_KEY:
        raise RuntimeError("触发智谱 OCR 降级但未配置 ZHIPU_API_KEY")
    base64_str = base64.b64encode(data).decode("utf-8")
    payload = {
        "model": "glm-4.6v-flash",
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "请提取图片中的所有文字并直接返回"},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/jpeg;base64,{base64_str}"},
                    },
                ],
            }
        ],
    }
    headers = {"Authorization": f"Bearer {ZHIPU_API_KEY}"}
    with httpx.Client(timeout=300) as client:
        resp = client.post(
            f"{GLM_BASE_URL}/chat/completions",
            headers=headers,
            json=payload,
        )
        resp.raise_for_status()
        result = resp.json()
        return result["choices"][0]["message"]["content"]


def parse_document(filename: str, data: bytes) -> str:
    ext = os.path.splitext(filename)[1].lower()
    if ext == ".doc":
        raise ValueError("暂不支持老版 .doc 格式，请将文件另存为 .docx 或 .pdf 后重新上传。")
    if ext in TEXT_EXTS:
        for encoding in ("utf-8", "gb18030", "latin-1"):
            try:
                return data.decode(encoding)
            except UnicodeDecodeError:
                continue
        return data.decode("utf-8", errors="ignore")

    result = markitdown.convert_stream(io.BytesIO(data), file_extension=ext)
    text = getattr(result, "text_content", None) or getattr(result, "markdown", None) or ""
    text = str(text)

    if len(text.replace(" ", "")) > 50:
        return text
    if ext in {".pdf", ".png", ".jpg", ".jpeg"}:
        print("检测到疑似扫描件，触发智谱 OCR 降级...")
        return _parse_with_glm_ocr(data)
    return text


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return []

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", text) if p.strip()]
    chunks: list[str] = []
    current = ""

    for para in paragraphs:
        if len(para) <= size:
            if current and len(current) + len(para) + 1 > size:
                chunks.append(current)
                current = (current[-overlap:] + "\n" + para) if overlap else para
            else:
                current = f"{current}\n{para}" if current else para
            continue

        if current:
            chunks.append(current)
            current = ""

        sentences = re.split(r"(?<=[。！？!?；;])", para)
        buf = ""
        for sentence in sentences:
            if not sentence:
                continue
            if buf and len(buf) + len(sentence) > size:
                chunks.append(buf)
                buf = (buf[-overlap:] + sentence) if overlap else sentence
            else:
                buf += sentence
        if buf.strip():
            current = buf

    if current.strip():
        chunks.append(current)

    return [chunk.strip() for chunk in chunks if chunk.strip()]


# ===== 大模型 =====
def call_chat(messages: list[dict]) -> str:
    if CHAT_PROVIDER.lower() == "deepseek":
        if not DEEPSEEK_API_KEY:
            raise RuntimeError("CHAT_PROVIDER=deepseek 但未配置 DEEPSEEK_API_KEY")
        with httpx.Client(timeout=300) as client:
            resp = client.post(
                f"{DEEPSEEK_BASE_URL}/chat/completions",
                headers={"Authorization": f"Bearer {DEEPSEEK_API_KEY}"},
                json={"model": DEEPSEEK_CHAT_MODEL, "messages": messages, "temperature": 0.2},
            )
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]

    with httpx.Client(timeout=600) as client:
        resp = client.post(
            f"{OLLAMA_BASE_URL}/api/chat",
            json={
                "model": LOCAL_CHAT_MODEL,
                "messages": messages,
                "stream": False,
                "think": False,
                "options": {"temperature": 0.2},
            },
        )
        resp.raise_for_status()
        return resp.json().get("message", {}).get("content", "")


# ===== API =====
class ChatRequest(BaseModel):
    question: str
    top_k: int = 5


@app.get("/")
def root():
    return {
        "name": "RAG Knowledge Base API",
        "version": "0.1.0",
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/health")
def health():
    status = {
        "app": "ok",
        "chat_provider": CHAT_PROVIDER,
        "embedding_provider": EMBEDDING_PROVIDER,
        "embedding_model": EMBEDDING_MODEL,
    }
    try:
        qdrant.get_collections()
        status["qdrant"] = "ok"
    except Exception as exc:
        status["qdrant"] = f"error: {exc}"

    try:
        with httpx.Client(timeout=3) as client:
            client.get(f"{OLLAMA_BASE_URL}/api/version").raise_for_status()
        status["ollama"] = "ok"
    except Exception as exc:
        status["ollama"] = f"error: {exc}"

    try:
        status["minio"] = "ok" if minio_client.bucket_exists(MINIO_BUCKET) else "bucket missing"
    except Exception as exc:
        status["minio"] = f"error: {exc}"

    return status


@app.post("/api/documents")
def upload_document(files: list[UploadFile] = File(...)):
    results = []

    for file in files:
        filename = os.path.basename(file.filename or "unnamed")
        try:
            data = file.file.read()
            if not data:
                raise ValueError("文件为空")
            if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
                raise ValueError(f"文件超过 {MAX_UPLOAD_MB}MB 限制")

            doc_id = str(uuid.uuid4())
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

            conn = _db_connection()
            try:
                with conn.cursor() as cursor:
                    cursor.execute(
                        "INSERT INTO documents (id, filename, size, chunk_count, created_at) "
                        "VALUES (%s, %s, %s, %s, %s)",
                        (doc_id, filename, len(data), len(chunks), datetime.datetime.now()),
                    )
                conn.commit()
            finally:
                conn.close()

            results.append({
                "filename": filename,
                "status": "success",
                "document_id": doc_id,
                "chunks": len(chunks),
            })
        except Exception as exc:
            results.append({
                "filename": filename,
                "status": "error",
                "error": str(exc),
            })

    return results


@app.get("/api/documents")
def list_documents():
    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute(
                "SELECT id as document_id, filename, size, chunk_count, created_at FROM documents"
            )
            rows = cursor.fetchall()
    finally:
        conn.close()

    documents = []
    for row in rows:
        row = dict(row)
        if row.get("created_at") is not None:
            row["created_at"] = row["created_at"].isoformat()
        documents.append(row)

    return {"documents": documents}


@app.get("/api/documents/{doc_id}")
def preview_document(doc_id: str, download: bool = False):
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


@app.get("/api/documents/{doc_id}/preview_text")
def preview_document_text(doc_id: str):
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

    try:
        ext = os.path.splitext(filename)[1].lower()
        result = markitdown.convert_stream(io.BytesIO(data), file_extension=ext)
        text = getattr(result, "text_content", None) or getattr(result, "markdown", None) or ""
        text = str(text).strip()
        if not text:
            raise ValueError("未解析出可用文本")
    except Exception:
        text = "该文件暂不支持文本预览，请下载查看"

    return Response(content=text, media_type="text/plain")


@app.delete("/api/documents/{doc_id}")
def delete_document(doc_id: str):
    # ===== 1. PostgreSQL：删除文档元数据记录 =====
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

    # ===== 2. Qdrant：删除该文档的全部向量（wait=True 确保删除真正生效） =====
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

    # ===== 3. MinIO：删除该文档前缀下的所有原始文件 =====
    removed_files = 0
    try:
        objects = list(minio_client.list_objects(MINIO_BUCKET, prefix=f"{doc_id}/", recursive=True))
        for obj in objects:
            minio_client.remove_object(MINIO_BUCKET, obj.object_name)
            removed_files += 1
        print(f"已清理 MinIO: {doc_id}（{removed_files} 个文件）")
    except S3Error as exc:
        print(f"清理 MinIO 失败: {exc}")

    # 数据库和文件都不存在时才视为文档不存在（避免清理完残留数据还报 404）
    if removed_records == 0 and removed_files == 0:
        raise HTTPException(status_code=404, detail="文档不存在")

    return {"deleted": doc_id, "files": removed_files}


@app.post("/api/chat")
def chat(request: ChatRequest):
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="问题不能为空")

    try:
        vector = embed_texts([question])[0]
        result = qdrant.query_points(
            collection_name=QDRANT_COLLECTION,
            query=vector,
            limit=max(1, min(request.top_k, 20)),
            with_payload=True,
        )
        hits = result.points
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"检索失败: {exc}")

    if not hits:
        return {"answer": "知识库中暂未检索到相关内容，请先上传文档。", "sources": []}

    blocks = []
    sources = []
    for index, hit in enumerate(hits, start=1):
        payload = hit.payload or {}
        text = payload.get("text", "")
        blocks.append(
            f"[{index}] 文件：{payload.get('filename', '未知')}"
            f"（片段 {payload.get('chunk_index', '?')}）\n{text}"
        )
        sources.append(
            {
                "document_id": payload.get("document_id"),
                "filename": payload.get("filename"),
                "chunk_index": payload.get("chunk_index"),
                "score": hit.score,
                "text": text,
            }
        )

    context = "\n\n".join(blocks)
    messages = [
        {
            "role": "system",
            "content": "你是一个严谨的知识库问答助手。只根据用户提供的参考资料回答；"
            "资料不足时明确说明不知道，不要编造。使用中文回答，并在引用处标注 [编号]。",
        },
        {
            "role": "user",
            "content": f"参考资料：\n{context}\n\n问题：{question}",
        },
    ]

    try:
        answer = call_chat(messages)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"大模型调用失败: {exc}")

    return {"answer": answer, "sources": sources}
