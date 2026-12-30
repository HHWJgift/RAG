"""PostgreSQL 连接、初始化与文档归属查询。"""
import time

import psycopg2
import psycopg2.sql

from app.config import (
    DB_HOST,
    DB_NAME,
    DB_PASSWORD,
    DB_PORT,
    DB_USER,
    NL2SQL_DB_NAME,
    NL2SQL_PASSWORD,
    NL2SQL_USER,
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
                    cursor.execute("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS qa_mode VARCHAR(8) DEFAULT 'file'")
                    cursor.execute("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS nl2sql_query TEXT")
                    cursor.execute("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS nl2sql_table VARCHAR(255)")
                    cursor.execute("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS nl2sql_status VARCHAR(32)")
                    cursor.execute("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS nl2sql_error TEXT")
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


# ===== 智能问数：业务测试库 biz 幂等初始化 =====
_BIZ_TABLES = ("departments", "majors", "classes", "students", "courses", "scores")


def _seed_biz_rows(cursor, table: str, columns: tuple[str, ...], rows: list[tuple]) -> None:
    columns_sql = ", ".join(columns)
    placeholders = ", ".join(["%s"] * len(columns))
    for row in rows:
        cursor.execute(
            f"INSERT INTO {table} ({columns_sql}) VALUES ({placeholders}) "
            "ON CONFLICT (id) DO NOTHING",
            row,
        )


def init_biz_database() -> None:
    """幂等初始化业务测试库 biz：只读账号、测试表、测试数据、部门 RLS 隔离。"""
    from psycopg2 import sql as pgsql

    admin_conn = psycopg2.connect(
        host=DB_HOST,
        port=DB_PORT,
        user=DB_USER,
        password=DB_PASSWORD,
        dbname="postgres",
    )
    admin_conn.autocommit = True
    try:
        with admin_conn.cursor() as cursor:
            cursor.execute("SELECT 1 FROM pg_database WHERE datname = %s", (NL2SQL_DB_NAME,))
            if not cursor.fetchone():
                cursor.execute(
                    pgsql.SQL("CREATE DATABASE {}").format(pgsql.Identifier(NL2SQL_DB_NAME))
                )
            cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (NL2SQL_USER,))
            if not cursor.fetchone():
                cursor.execute(
                    pgsql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                        pgsql.Identifier(NL2SQL_USER), pgsql.Literal(NL2SQL_PASSWORD)
                    )
                )
            else:
                cursor.execute(
                    pgsql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {}").format(
                        pgsql.Identifier(NL2SQL_USER), pgsql.Literal(NL2SQL_PASSWORD)
                    )
                )
            cursor.execute(
                pgsql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(
                    pgsql.Identifier(NL2SQL_USER)
                )
            )
            cursor.execute(
                pgsql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                    pgsql.Identifier(NL2SQL_DB_NAME), pgsql.Identifier(NL2SQL_USER)
                )
            )
    finally:
        admin_conn.close()

    conn = psycopg2.connect(
        host=DB_HOST,
        port=DB_PORT,
        user=DB_USER,
        password=DB_PASSWORD,
        dbname=NL2SQL_DB_NAME,
    )
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "CREATE TABLE IF NOT EXISTS departments (id SERIAL PRIMARY KEY, name TEXT)"
            )
            cursor.execute(
                "CREATE TABLE IF NOT EXISTS majors (id SERIAL PRIMARY KEY, name TEXT, department_id INT)"
            )
            cursor.execute(
                "CREATE TABLE IF NOT EXISTS classes (id SERIAL PRIMARY KEY, name TEXT, major_id INT, grade TEXT)"
            )
            cursor.execute(
                "CREATE TABLE IF NOT EXISTS students "
                "(id SERIAL PRIMARY KEY, name TEXT, gender TEXT, class_id INT, enrollment_year INT)"
            )
            cursor.execute(
                "CREATE TABLE IF NOT EXISTS courses "
                "(id SERIAL PRIMARY KEY, name TEXT, credit INT, teacher TEXT)"
            )
            cursor.execute(
                "CREATE TABLE IF NOT EXISTS scores "
                "(id SERIAL PRIMARY KEY, student_id INT, course_id INT, score INT, term TEXT)"
            )

            _seed_biz_rows(
                cursor, "departments", ("id", "name"),
                [(1, "A部门"), (2, "B部门")],
            )
            _seed_biz_rows(
                cursor, "majors", ("id", "name", "department_id"),
                [
                    (1, "软件技术", 1),
                    (2, "大数据技术", 1),
                    (3, "电子商务", 2),
                    (4, "会计", 2),
                ],
            )
            _seed_biz_rows(
                cursor, "classes", ("id", "name", "major_id", "grade"),
                [
                    (1, "软件2601", 1, "2026级"),
                    (2, "软件2602", 1, "2026级"),
                    (3, "大数据2601", 2, "2026级"),
                    (4, "电商2601", 3, "2026级"),
                    (5, "会计2501", 4, "2025级"),
                ],
            )
            _seed_biz_rows(
                cursor, "students", ("id", "name", "gender", "class_id", "enrollment_year"),
                [
                    (1, "张伟", "男", 1, 2026),
                    (2, "李娜", "女", 1, 2026),
                    (3, "王强", "男", 1, 2026),
                    (4, "刘洋", "男", 1, 2026),
                    (5, "陈静", "女", 1, 2026),
                    (6, "赵磊", "男", 2, 2026),
                    (7, "孙丽", "女", 2, 2026),
                    (8, "周涛", "男", 2, 2026),
                    (9, "吴敏", "女", 3, 2026),
                    (10, "郑浩", "男", 3, 2026),
                    (11, "王芳", "女", 4, 2026),
                    (12, "李军", "男", 4, 2026),
                    (13, "张敏", "女", 5, 2025),
                    (14, "刘强", "男", 5, 2025),
                ],
            )
            _seed_biz_rows(
                cursor, "courses", ("id", "name", "credit", "teacher"),
                [
                    (1, "高等数学", 4, "王老师"),
                    (2, "程序设计基础", 4, "李老师"),
                    (3, "数据库原理", 3, "张老师"),
                    (4, "电子商务概论", 3, "赵老师"),
                    (5, "会计基础", 3, "孙老师"),
                ],
            )
            _seed_biz_rows(
                cursor, "scores", ("id", "student_id", "course_id", "score", "term"),
                [
                    (1, 1, 1, 88, "2026-2027-1"),
                    (2, 1, 2, 92, "2026-2027-1"),
                    (3, 2, 1, 79, "2026-2027-1"),
                    (4, 2, 2, 85, "2026-2027-1"),
                    (5, 3, 1, 91, "2026-2027-1"),
                    (6, 3, 3, 86, "2026-2027-1"),
                    (7, 4, 1, 73, "2026-2027-1"),
                    (8, 5, 2, 95, "2026-2027-1"),
                    (9, 6, 1, 82, "2026-2027-1"),
                    (10, 7, 2, 88, "2026-2027-1"),
                    (11, 8, 3, 90, "2026-2027-1"),
                    (12, 9, 1, 77, "2026-2027-1"),
                    (13, 10, 3, 84, "2026-2027-1"),
                    (14, 11, 4, 89, "2026-2027-1"),
                    (15, 12, 4, 76, "2026-2027-1"),
                    (16, 13, 5, 93, "2025-2026-2"),
                    (17, 14, 5, 81, "2025-2026-2"),
                ],
            )
            for table in _BIZ_TABLES:
                cursor.execute(
                    f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                    f"COALESCE((SELECT MAX(id) FROM {table}), 1))"
                )

            department_expr = "NULLIF(current_setting('app.department_id', true), '')::int"
            rls_specs = [
                (
                    "departments",
                    f"CREATE POLICY dept_scope ON departments FOR SELECT USING (id = {department_expr})",
                ),
                (
                    "majors",
                    f"CREATE POLICY dept_scope ON majors FOR SELECT USING (department_id = {department_expr})",
                ),
                (
                    "classes",
                    "CREATE POLICY dept_scope ON classes FOR SELECT USING (major_id IN ("
                    f"SELECT id FROM majors WHERE department_id = {department_expr}))",
                ),
                (
                    "students",
                    "CREATE POLICY dept_scope ON students FOR SELECT USING (class_id IN ("
                    "SELECT c.id FROM classes c JOIN majors m ON c.major_id = m.id "
                    f"WHERE m.department_id = {department_expr}))",
                ),
                (
                    "scores",
                    "CREATE POLICY dept_scope ON scores FOR SELECT USING (student_id IN ("
                    "SELECT s.id FROM students s JOIN classes c ON s.class_id = c.id "
                    "JOIN majors m ON c.major_id = m.id "
                    f"WHERE m.department_id = {department_expr}))",
                ),
            ]
            for table, policy_sql in rls_specs:
                cursor.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
                cursor.execute(f"DROP POLICY IF EXISTS dept_scope ON {table}")
                cursor.execute(policy_sql)

            # 只读权限：仅 CONNECT / USAGE / SELECT
            ident_user = pgsql.Identifier(NL2SQL_USER)
            cursor.execute(pgsql.SQL("REVOKE ALL ON SCHEMA public FROM {}").format(ident_user))
            cursor.execute(pgsql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(ident_user))
            cursor.execute(
                pgsql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {}").format(ident_user)
            )
            cursor.execute(
                pgsql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA public TO {}").format(ident_user)
            )
            cursor.execute(
                pgsql.SQL(
                    "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO {}"
                ).format(ident_user)
            )
        conn.commit()
    finally:
        conn.close()
