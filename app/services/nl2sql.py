"""智能问数（NL2SQL）：大模型生成只读 SQL → 安全校验 → 只读连接执行 → 结构化结果与自然语言总结。"""
import datetime
import json
import os
import re
from decimal import Decimal

import httpx
import psycopg2

from app import config as app_config
from app.services.llm import call_chat

DEFAULT_SCHEMA_TEXT = """表 departments(id, name)：部门表，id 部门编号，name 部门名称。
表 majors(id, name, department_id)：专业表，id 专业编号，name 专业名称，department_id 所属部门（关联 departments.id）。
表 classes(id, name, major_id, grade)：班级表，id 班级编号，name 班级名称，major_id 所属专业（关联 majors.id），grade 年级（如 '2026级'）。
表 students(id, name, gender, class_id, enrollment_year)：学生表，id 学生编号，name 姓名，gender 性别（'男'/'女'），class_id 所属班级（关联 classes.id），enrollment_year 入学年份。
表 courses(id, name, credit, teacher)：课程表，id 课程编号，name 课程名称，credit 学分，teacher 任课教师。
表 scores(id, student_id, course_id, score, term)：成绩表，id 记录编号，student_id 学生（关联 students.id），course_id 课程（关联 courses.id），score 分数，term 学期（如 '2026-2027-1'）。"""

_ALLOWED_BIZ_TABLES = {"departments", "majors", "classes", "students", "courses", "scores"}
_FORBIDDEN_KEYWORDS_RE = re.compile(
    r"\b(insert|update|delete|drop|alter|truncate|create|grant|revoke|copy|call|do|merge|replace|"
    r"vacuum|analyze|lock|execute|prepare|deallocate|into)\b",
    re.I,
)
_SYSTEM_SCHEMA_RE = re.compile(r"\b(pg_catalog|information_schema)\b|\bpg_[a-z0-9_]+\b", re.I)
_DANGEROUS_FUNC_RE = re.compile(
    r"\b(pg_sleep|pg_read_file|pg_read_binary_file|pg_ls_dir|dblink|lo_import|lo_export|"
    r"set_config|current_setting)\b",
    re.I,
)


class NL2SQLError(Exception):
    def __init__(self, status: str, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def _sanitize_error_text(text: str) -> str:
    cleaned = re.sub(r"postgres(?:ql)?://\S+", "***", str(text))
    if app_config.NL2SQL_PASSWORD:
        cleaned = cleaned.replace(app_config.NL2SQL_PASSWORD, "***")
    cleaned = " ".join(cleaned.split())
    return cleaned[:200]


def _get_schema_text() -> str:
    if app_config.NL2SQL_SCHEMA_TEXT:
        return app_config.NL2SQL_SCHEMA_TEXT
    if app_config.NL2SQL_SCHEMA_FILE:
        path = app_config.NL2SQL_SCHEMA_FILE
        if not os.path.isfile(path):
            raise NL2SQLError(
                "generation_failed", "NL2SQL_GENERATION_FAILED", f"表结构说明文件不存在: {path}"
            )
        try:
            with open(path, "r", encoding="utf-8") as file:
                content = file.read().strip()
        except OSError as exc:
            raise NL2SQLError(
                "generation_failed", "NL2SQL_GENERATION_FAILED", "读取表结构说明失败"
            )
        if content:
            return content
    return DEFAULT_SCHEMA_TEXT


def _call_sql_model(messages: list[dict]) -> str:
    provider = (app_config.NL2SQL_MODEL_PROVIDER or app_config.CHAT_PROVIDER or "ollama").lower()
    model = app_config.NL2SQL_MODEL
    if not model:
        return call_chat(messages)

    if provider == "deepseek":
        if not app_config.DEEPSEEK_API_KEY:
            raise RuntimeError("CHAT_PROVIDER=deepseek 但未配置 DEEPSEEK_API_KEY")
        with httpx.Client(timeout=300) as client:
            resp = client.post(
                f"{app_config.DEEPSEEK_BASE_URL}/chat/completions",
                headers={"Authorization": f"Bearer {app_config.DEEPSEEK_API_KEY}"},
                json={"model": model, "messages": messages, "temperature": 0},
            )
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]

    with httpx.Client(timeout=300) as client:
        resp = client.post(
            f"{app_config.OLLAMA_BASE_URL}/api/chat",
            json={
                "model": model,
                "messages": messages,
                "stream": False,
                "think": False,
                "options": {"temperature": 0},
            },
        )
        resp.raise_for_status()
        return resp.json().get("message", {}).get("content", "")


def _generate_sql(question: str, schema_text: str) -> str:
    system_prompt = (
        "你是 PostgreSQL 数据分析助手。请根据下面的数据库表结构，把用户问题转换为一条只读 SQL 查询。\n"
        "要求：\n"
        "1. 只输出一条 SELECT 或 WITH 开头的 SQL，不要输出解释、Markdown 代码块或其他文字。\n"
        "2. 禁止 INSERT/UPDATE/DELETE/DROP/ALTER/TRUNCATE/CREATE/GRANT/REVOKE 等写操作；"
        "禁止多语句；禁止访问 pg_catalog、information_schema 及系统表。\n"
        "3. 只能使用下列表与字段；字段含义以说明为准，不要编造字段。\n"
        f"4. 单次查询返回行数尽量控制在 {app_config.NL2SQL_MAX_ROWS} 行以内。\n"
        "5. 数据已按当前用户所属部门做行级隔离，无需手写部门过滤条件。\n\n"
        f"表结构：\n{schema_text}"
    )
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": question},
    ]
    content = _call_sql_model(messages)
    return content if isinstance(content, str) else str(content or "")


def _clean_sql_output(text: str) -> str:
    raw = (text or "").strip()
    fenced = re.search(r"```(?:sql)?\s*([\s\S]*?)```", raw, re.I)
    if fenced:
        raw = fenced.group(1).strip()
    return raw.strip()


def _extract_tables(sql: str) -> list[str]:
    cte_names = {
        match.group(1).lower()
        for match in re.finditer(r"(?i)(?:with|,)\s+([a-zA-Z_][\w]*)\s+as\s*\(", sql)
    }
    tables: list[str] = []
    for match in re.finditer(r'(?i)\b(?:from|join)\s+"?([a-zA-Z_][\w.]*)"?', sql):
        name = match.group(1).strip('"').lower()
        if "." in name:
            name = name.split(".")[-1]
        if name in ("select", "lateral", "only"):
            continue
        if name in cte_names:
            continue
        if name not in tables:
            tables.append(name)
    return tables


def _validate_sql(sql: str) -> tuple[str, list[str]]:
    text = (sql or "").strip()
    if not text:
        raise NL2SQLError("generation_failed", "NL2SQL_GENERATION_FAILED", "SQL 生成失败：未生成 SQL")
    if "--" in text or "/*" in text or "*/" in text:
        raise NL2SQLError("invalid_sql", "NL2SQL_INVALID_SQL", "SQL 不允许包含注释")
    text = text.rstrip().rstrip(";").strip()
    if ";" in text:
        raise NL2SQLError("invalid_sql", "NL2SQL_INVALID_SQL", "只允许执行单条 SQL")
    first = re.match(r"\s*([a-zA-Z]+)", text)
    if not first or first.group(1).lower() not in ("select", "with"):
        raise NL2SQLError("invalid_sql", "NL2SQL_INVALID_SQL", "只允许 SELECT / WITH 只读查询")
    if _FORBIDDEN_KEYWORDS_RE.search(text):
        raise NL2SQLError("invalid_sql", "NL2SQL_INVALID_SQL", "SQL 包含禁止的写操作关键字")
    if _SYSTEM_SCHEMA_RE.search(text):
        raise NL2SQLError("forbidden_table", "NL2SQL_FORBIDDEN_TABLE", "禁止访问系统表/系统 schema")
    if _DANGEROUS_FUNC_RE.search(text):
        raise NL2SQLError("invalid_sql", "NL2SQL_INVALID_SQL", "SQL 包含禁止的函数调用")
    for blocked in app_config.NL2SQL_BLOCKED_TABLES:
        if re.search(rf"\b{re.escape(blocked)}\b", text, re.I):
            raise NL2SQLError(
                "forbidden_table", "NL2SQL_FORBIDDEN_TABLE", f"无权限访问该表: {blocked}"
            )
    tables = _extract_tables(text)
    for table in tables:
        if table not in _ALLOWED_BIZ_TABLES:
            raise NL2SQLError(
                "forbidden_table", "NL2SQL_FORBIDDEN_TABLE", f"无权限访问该表: {table}"
            )
    return text, tables


def _jsonable(value):
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime.datetime, datetime.date, datetime.time)):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False, default=str)
    return str(value)


def _display(value) -> str:
    return "NULL" if value is None else str(value)


def _build_summary(columns: list[str], rows: list[list]) -> str:
    """只基于查询结果生成自然语言总结（不估算、不编造）。"""
    if not rows:
        return "查无结果（0 条）。"

    def fmt(row: list) -> str:
        return "，".join(f"{col}={_display(row[i])}" for i, col in enumerate(columns))

    if len(rows) == 1:
        if len(columns) == 1:
            return f"查询结果：{columns[0]} 为 {_display(rows[0][0])}。"
        return f"查询返回 1 条结果：{fmt(rows[0])}。"
    preview = "；".join(f"第{i}条：{fmt(row)}" for i, row in enumerate(rows[:5], start=1))
    suffix = "…" if len(rows) > 5 else ""
    return f"查询返回 {len(rows)} 条结果：{preview}{suffix}"


def run_nl2sql(question: str, department_id: int | None) -> dict:
    """执行一次 NL2SQL，返回结构化结果（不抛技术异常）。"""

    def make_result(
        success: bool,
        status: str,
        code: str | None,
        message: str | None,
        *,
        columns: list | None = None,
        rows: list | None = None,
        summary: str = "",
        table: str = "",
        sql: str = "",
    ) -> dict:
        rows = rows or []
        return {
            "success": success,
            "status": status,
            "error_code": code,
            "error_message": message,
            "columns": columns or [],
            "rows": rows,
            "row_count": len(rows),
            "summary": summary,
            "table": table,
            "sql": sql,
        }

    if not app_config.NL2SQL_ENABLED:
        return make_result(False, "disabled", "NL2SQL_DISABLED", "智能问数未启用（NL2SQL_ENABLED=false）")
    if department_id is None:
        return make_result(
            False, "forbidden", "NL2SQL_FORBIDDEN", "当前用户未分配部门，无法查询业务数据"
        )

    sql = ""
    try:
        schema_text = _get_schema_text()
        raw = _generate_sql(question, schema_text)
        sql = _clean_sql_output(raw)
        if not sql:
            return make_result(
                False, "generation_failed", "NL2SQL_GENERATION_FAILED", "SQL 生成失败：模型未返回 SQL"
            )
    except NL2SQLError as exc:
        return make_result(False, exc.status, exc.code, exc.message)
    except Exception:
        return make_result(
            False, "generation_failed", "NL2SQL_GENERATION_FAILED", "SQL 生成失败：大模型调用异常"
        )

    try:
        sql, tables = _validate_sql(sql)
    except NL2SQLError as exc:
        return make_result(False, exc.status, exc.code, exc.message, sql=sql)
    table_text = ",".join(tables)

    try:
        conn = psycopg2.connect(
            app_config.NL2SQL_DSN,
            connect_timeout=max(1, int(app_config.NL2SQL_TIMEOUT)),
        )
    except Exception:
        return make_result(
            False,
            "execution_failed",
            "NL2SQL_EXECUTION_FAILED",
            "业务数据库连接失败，请检查 NL2SQL_DSN 配置",
            table=table_text,
            sql=sql,
        )

    columns: list[str] = []
    raw_rows: list = []
    try:
        conn.set_session(readonly=True, autocommit=False)
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT set_config('statement_timeout', %s, true)",
                (str(int(app_config.NL2SQL_TIMEOUT * 1000)),),
            )
            cursor.execute(
                "SELECT set_config('app.department_id', %s, true)", (str(department_id),)
            )
            cursor.execute(sql)
            columns = [desc[0] for desc in cursor.description or []]
            raw_rows = cursor.fetchmany(app_config.NL2SQL_MAX_ROWS + 1)
        conn.rollback()
    except psycopg2.errors.QueryCanceled:
        return make_result(
            False,
            "timeout",
            "NL2SQL_TIMEOUT",
            f"查询超时（超过 {app_config.NL2SQL_TIMEOUT:g} 秒）",
            columns=columns,
            table=table_text,
            sql=sql,
        )
    except psycopg2.errors.InsufficientPrivilege:
        return make_result(
            False, "forbidden_table", "NL2SQL_FORBIDDEN_TABLE", "无权限访问该表",
            table=table_text, sql=sql,
        )
    except psycopg2.errors.UndefinedColumn as exc:
        return make_result(
            False,
            "execution_failed",
            "NL2SQL_EXECUTION_FAILED",
            f"SQL 执行失败：字段不存在（{_sanitize_error_text(exc)}）",
            table=table_text,
            sql=sql,
        )
    except psycopg2.errors.UndefinedTable as exc:
        return make_result(
            False,
            "execution_failed",
            "NL2SQL_EXECUTION_FAILED",
            f"SQL 执行失败：表不存在（{_sanitize_error_text(exc)}）",
            table=table_text,
            sql=sql,
        )
    except psycopg2.errors.SyntaxError as exc:
        return make_result(
            False,
            "execution_failed",
            "NL2SQL_EXECUTION_FAILED",
            "SQL 执行失败：SQL 语法错误",
            table=table_text,
            sql=sql,
        )
    except psycopg2.Error as exc:
        return make_result(
            False,
            "execution_failed",
            "NL2SQL_EXECUTION_FAILED",
            f"SQL 执行失败：{_sanitize_error_text(exc)}",
            table=table_text,
            sql=sql,
        )
    finally:
        try:
            conn.close()
        except Exception:
            pass

    if len(raw_rows) > app_config.NL2SQL_MAX_ROWS:
        return make_result(
            False,
            "too_many_rows",
            "NL2SQL_TOO_MANY_ROWS",
            f"查询结果超过行数上限（最多 {app_config.NL2SQL_MAX_ROWS} 行）",
            columns=columns,
            table=table_text,
            sql=sql,
        )

    rows = [[_jsonable(value) for value in row] for row in raw_rows]
    if not rows:
        return make_result(
            False,
            "no_result",
            "NL2SQL_NO_RESULT",
            "查无结果（0 条）",
            columns=columns,
            rows=[],
            summary="查无结果（0 条）。",
            table=table_text,
            sql=sql,
        )

    summary = _build_summary(columns, rows)
    return make_result(
        True,
        "ok",
        None,
        None,
        columns=columns,
        rows=rows,
        summary=summary,
        table=table_text,
        sql=sql,
    )
