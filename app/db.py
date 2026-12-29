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
                    cursor.execute("ALTER TABLE documents ADD COLUMN IF NOT EXISTS version INT DEFAULT 1")
                    cursor.execute("ALTER TABLE documents ADD COLUMN IF NOT EXISTS checksum VARCHAR(64)")
                    cursor.execute("ALTER TABLE documents ADD COLUMN IF NOT EXISTS is_current BOOLEAN DEFAULT TRUE")
                    cursor.execute("ALTER TABLE documents ADD COLUMN IF NOT EXISTS superseded_by VARCHAR(36)")
                    cursor.execute("ALTER TABLE documents ADD COLUMN IF NOT EXISTS injection_suspected BOOLEAN DEFAULT FALSE")
                    cursor.execute("ALTER TABLE documents ADD COLUMN IF NOT EXISTS preview_text TEXT")
                    cursor.execute("ALTER TABLE documents ADD COLUMN IF NOT EXISTS source_type VARCHAR(16) DEFAULT 'upload'")
                    cursor.execute("ALTER TABLE documents ADD COLUMN IF NOT EXISTS source_url TEXT")
                    cursor.execute("ALTER TABLE documents ADD COLUMN IF NOT EXISTS source_path TEXT")
                    cursor.execute("ALTER TABLE documents ADD COLUMN IF NOT EXISTS source_meta JSONB DEFAULT '{}'::jsonb")
                    # ===== 多源数据接入 =====
                    cursor.execute(
                        "CREATE TABLE IF NOT EXISTS data_sources ("
                        "id SERIAL PRIMARY KEY, "
                        "type VARCHAR(16) NOT NULL, "
                        "name VARCHAR(255) NOT NULL, "
                        "config JSONB DEFAULT '{}'::jsonb, "
                        "department_id INT, "
                        "visibility VARCHAR(32) DEFAULT 'department', "
                        "sync_mode VARCHAR(16) DEFAULT 'manual', "
                        "status VARCHAR(16) DEFAULT 'idle', "
                        "last_sync_at TIMESTAMP, "
                        "last_error TEXT, "
                        "created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
                    )
                    cursor.execute(
                        "CREATE TABLE IF NOT EXISTS source_sync_logs ("
                        "id SERIAL PRIMARY KEY, "
                        "source_id INT REFERENCES data_sources(id) ON DELETE CASCADE, "
                        "started_at TIMESTAMP, "
                        "finished_at TIMESTAMP, "
                        "fetched INT DEFAULT 0, "
                        "success_count INT DEFAULT 0, "
                        "fail_count INT DEFAULT 0, "
                        "error TEXT, "
                        "status VARCHAR(16))"
                    )
                    # 确保 users.role 字段可用，并确保测试账号角色正确（users 表由 init.sql 创建）
                    cursor.execute("SELECT to_regclass('public.users')")
                    if cursor.fetchone()[0] is not None:
                        cursor.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS role VARCHAR(50) DEFAULT 'user'")
                        cursor.execute("UPDATE users SET role = 'admin' WHERE username = 'A_user'")
                        cursor.execute("UPDATE users SET role = 'user' WHERE username = 'B_user'")
                    cursor.execute(
                        "CREATE TABLE IF NOT EXISTS chat_history ("
                        "id SERIAL PRIMARY KEY, "
                        "user_id INT, "
                        "department_id INT, "
                        "question TEXT, "
                        "answer TEXT, "
                        "created_at TIMESTAMP)"
                    )
                    cursor.execute("ALTER TABLE chat_history ADD COLUMN IF NOT EXISTS user_id INT")
                    cursor.execute("ALTER TABLE chat_history ADD COLUMN IF NOT EXISTS department_id INT")
                    cursor.execute(
                        "CREATE TABLE IF NOT EXISTS audit_logs ("
                        "id SERIAL PRIMARY KEY, "
                        "user_id INT, "
                        "username VARCHAR(64), "
                        "department_id INT, "
                        "question TEXT, "
                        "answer TEXT, "
                        "recalled_chunks JSONB, "
                        "filter_condition JSONB, "
                        "citations JSONB, "
                        "is_refusal BOOLEAN DEFAULT FALSE, "
                        "injection_flag BOOLEAN DEFAULT FALSE, "
                        "latency_ms INT, "
                        "model_name VARCHAR(64), "
                        "config_version VARCHAR(32), "
                        "created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
                    )
                    cursor.execute("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS injection_flag BOOLEAN DEFAULT FALSE")
                    cursor.execute("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS retrieval_mode VARCHAR(16) DEFAULT 'rag'")
                    cursor.execute("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS graph_hits JSONB")
                    cursor.execute(
                        "CREATE TABLE IF NOT EXISTS tool_call_logs ("
                        "id SERIAL PRIMARY KEY, "
                        "tool_name VARCHAR(64), "
                        "user_id INT, "
                        "username VARCHAR(64), "
                        "department_id INT, "
                        "params_masked JSONB, "
                        "latency_ms INT, "
                        "success BOOLEAN DEFAULT FALSE, "
                        "error TEXT, "
                        "result_summary TEXT, "
                        "created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
                    )
                    # ===== 知识图谱（GraphRAG）存储：使用 PostgreSQL，不额外占用容器内存 =====
                    cursor.execute(
                        "CREATE TABLE IF NOT EXISTS graph_scenes ("
                        "id SERIAL PRIMARY KEY, "
                        "name VARCHAR(255) NOT NULL, "
                        "description TEXT, "
                        "department_id INT, "
                        "created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
                    )
                    cursor.execute(
                        "CREATE TABLE IF NOT EXISTS graph_nodes ("
                        "id SERIAL PRIMARY KEY, "
                        "scene_id INT REFERENCES graph_scenes(id) ON DELETE CASCADE, "
                        "name VARCHAR(255) NOT NULL, "
                        "entity_type VARCHAR(64), "
                        "aliases JSONB DEFAULT '[]'::jsonb, "
                        "properties JSONB DEFAULT '{}'::jsonb, "
                        "source_doc VARCHAR(255), "
                        "department_id INT, "
                        "created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
                    )
                    cursor.execute(
                        "CREATE TABLE IF NOT EXISTS graph_relations ("
                        "id SERIAL PRIMARY KEY, "
                        "scene_id INT REFERENCES graph_scenes(id) ON DELETE CASCADE, "
                        "from_node_id INT REFERENCES graph_nodes(id) ON DELETE CASCADE, "
                        "to_node_id INT REFERENCES graph_nodes(id) ON DELETE CASCADE, "
                        "relation_type VARCHAR(64), "
                        "properties JSONB DEFAULT '{}'::jsonb, "
                        "source_doc VARCHAR(255), "
                        "department_id INT, "
                        "created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
                    )
                    cursor.execute("CREATE INDEX IF NOT EXISTS idx_graph_nodes_dept_scene ON graph_nodes (department_id, scene_id)")
                    cursor.execute("CREATE INDEX IF NOT EXISTS idx_graph_nodes_scene_name ON graph_nodes (scene_id, name)")
                    cursor.execute("CREATE INDEX IF NOT EXISTS idx_graph_relations_dept_scene ON graph_relations (department_id, scene_id)")
                    cursor.execute("CREATE INDEX IF NOT EXISTS idx_graph_relations_from ON graph_relations (from_node_id)")
                    cursor.execute("CREATE INDEX IF NOT EXISTS idx_graph_relations_to ON graph_relations (to_node_id)")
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


def _get_document_department_info(doc_id: str):
    """返回 (文档是否存在, department_id)；department_id 可能为 None（历史孤儿数据）。"""
    conn = _db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT department_id FROM documents WHERE id = %s", (doc_id,))
            row = cursor.fetchone()
            if row is None:
                return False, None
            return True, row[0]
    finally:
        conn.close()


def _get_department_name(department_id: int | None):
    """按部门 ID 查询部门名称；无部门或不存在时返回 None。"""
    if department_id is None:
        return None
    conn = _db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT name FROM departments WHERE id = %s", (department_id,))
            row = cursor.fetchone()
            return row[0] if row else None
    finally:
        conn.close()
