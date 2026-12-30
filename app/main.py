"""知识库 RAG 后端入口：FastAPI 实例、CORS、lifespan 与认证相关路由。"""
import datetime
import secrets
from contextlib import asynccontextmanager

import httpx
import psycopg2.extras
from fastapi import Cookie, Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response

from app.config import (
    CHAT_PROVIDER,
    COOKIE_SECURE,
    CORS_ORIGINS,
    EMBEDDING_MODEL,
    EMBEDDING_PROVIDER,
    MINIO_BUCKET,
    OLLAMA_BASE_URL,
    SESSION_TTL_DAYS,
)
from app.db import _db_connection, _get_department_name, init_biz_database, init_postgres
from app.routers.admin import router as admin_router
from app.routers.audit import router as audit_router
from app.routers.chat import router as chat_router
from app.routers.documents import cleanup_orphan_documents, router as documents_router
from app.routers.graph import router as graph_router
from app.routers.sources import router as sources_router
from app.routers.tools import router as tools_router
from app.schemas import LoginRequest
from app.security import _verify_password, get_current_user
from app.services.storage import minio_client
from app.services.vector_store import init_with_retry, qdrant


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_with_retry()
    init_postgres()
    cleanup_orphan_documents()
    try:
        init_biz_database()
    except Exception as exc:
        print(f"初始化业务测试库 biz 失败: {exc}")
    try:
        from app.services.sources import start_scheduler

        start_scheduler()
    except Exception as exc:
        print(f"启动数据源定时调度失败: {exc}")
    yield


app = FastAPI(title="RAG Knowledge Base API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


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

    try:
        conn = _db_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT 1")
        finally:
            conn.close()
        status["postgres"] = "ok"
    except Exception as exc:
        status["postgres"] = f"error: {exc}"

    return status


@app.get("/api/health")
def api_health():
    return {"status": "ok"}


@app.post("/api/login")
def login(request: LoginRequest, response: Response):
    username = request.username.strip()
    if not username or not request.password:
        raise HTTPException(status_code=400, detail="用户名和密码不能为空")

    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute(
                "SELECT id, username, password_hash, department_id, role "
                "FROM users WHERE username = %s",
                (username,),
            )
            user = cursor.fetchone()
            if not user or not _verify_password(request.password, user["password_hash"]):
                raise HTTPException(status_code=401, detail="用户名或密码错误")
            user_info = {
                "id": user["id"],
                "username": user["username"],
                "department_id": user["department_id"],
                "department_name": _get_department_name(user["department_id"]) or "",
                "role": user["role"],
            }

            session_id = secrets.token_urlsafe(32)
            now = datetime.datetime.now(datetime.timezone.utc)
            expires_at = now + datetime.timedelta(days=SESSION_TTL_DAYS)
            cursor.execute(
                "INSERT INTO sessions (session_id, user_id, expires_at, created_at) "
                "VALUES (%s, %s, %s, %s)",
                (session_id, user_info["id"], expires_at, now),
            )
        conn.commit()
    finally:
        conn.close()

    response.set_cookie(
        key="session_id",
        value=session_id,
        httponly=True,
        samesite="lax",
        secure=COOKIE_SECURE,
        max_age=SESSION_TTL_DAYS * 24 * 3600,
        path="/",
    )
    return {
        "message": "登录成功",
        "user": user_info,
    }


@app.post("/api/logout")
def logout(
    response: Response,
    session_id: str | None = Cookie(default=None, alias="session_id"),
):
    if session_id:
        conn = _db_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("DELETE FROM sessions WHERE session_id = %s", (session_id,))
            conn.commit()
        finally:
            conn.close()
    response.delete_cookie("session_id", path="/")
    return {"message": "已退出登录"}


@app.get("/api/me")
def me(current_user: dict = Depends(get_current_user)):
    department_id = current_user["department_id"]
    return {
        "id": current_user["id"],
        "username": current_user["username"],
        "department_id": department_id,
        "department_name": _get_department_name(department_id) or "",
        "role": current_user.get("role"),
    }


app.include_router(documents_router)
app.include_router(chat_router)
app.include_router(audit_router)
app.include_router(admin_router)
app.include_router(graph_router)
app.include_router(sources_router)
app.include_router(tools_router)
