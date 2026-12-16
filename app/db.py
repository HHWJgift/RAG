"""PostgreSQL 连接、初始化与文档归属查询。"""
import time

import psycopg2

from app.config import DB_HOST, DB_NAME, DB_PASSWORD, DB_PORT, DB_USER


def _db_connection():
    return psycopg2.connect(
        host=DB_HOST,
        port=DB_PORT,
        user=DB_USER,
        password=DB_PASSWORD,
        dbname=DB_NAME,
    )


def init_postgres() -> None:
    if not DB_PASSWORD:
        raise RuntimeError(
            "未读取到数据库密码：请确认 .env 中已配置 POSTGRES_PASSWORD，"
            "并执行 docker compose up -d 让 app 容器注入最新环境变量（DB_PASSWORD）。"
        )
    last_error = None
    for attempt in range(1, 6):
        try:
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
                    cursor.execute("ALTER TABLE documents ADD COLUMN IF NOT EXISTS owner_id INT")
                    cursor.execute("ALTER TABLE documents ADD COLUMN IF NOT EXISTS department_id INT")
                    cursor.execute(
                        "CREATE TABLE IF NOT EXISTS chat_history ("
                        "id SERIAL PRIMARY KEY, "
                        "question TEXT, "
                        "answer TEXT, "
                        "created_at TIMESTAMP)"
                    )
                conn.commit()
            finally:
                conn.close()
            return
        except Exception as exc:
            last_error = exc
            print(f"PostgreSQL 初始化失败（第 {attempt}/5 次）: {exc}")
            time.sleep(2)
    raise RuntimeError(f"PostgreSQL 初始化失败，已重试 5 次: {last_error}")


def _get_document_department(doc_id: str):
    """返回文档所属部门；文档不存在或历史数据无部门时返回 None。"""
    conn = _db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT department_id FROM documents WHERE id = %s", (doc_id,))
            row = cursor.fetchone()
            return row[0] if row else None
    finally:
        conn.close()
