"""多源数据接入：data_sources CRUD、web/ftp/db/api 同步、后台任务与定时调度。"""
import datetime
import ftplib
import hashlib
import json
import os
import re
import threading
import time

import httpx
import psycopg2
import psycopg2.extras

from app import config as app_config
from app.db import _db_connection
from app.services.ingest import find_existing_document, ingest_content
from app.services.tools.registry import mask_text
from app.services.tools.web_extract import extract_url

SOURCE_TYPES = {"local", "web", "ftp", "db", "api"}
SYNC_MODES = {"manual", "schedule"}

_SENSITIVE_KEY_RE = re.compile(
    r"(password|passwd|pwd|token|secret|api[_-]?key|apikey|authorization|credential|cookie|webhook)",
    re.I,
)
_ENV_TEMPLATE_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_FORBIDDEN_SQL_RE = re.compile(
    r"\b(insert|update|delete|drop|alter|create|truncate|grant|revoke|copy|call|do|merge|replace|vacuum|analyze|lock|execute)\b",
    re.I,
)


class SourceNotFound(Exception):
    pass


class SourceForbidden(Exception):
    pass


class SourceBusy(Exception):
    pass


class SourceConfigError(ValueError):
    pass


# ===== 配置脱敏 =====
def _mask_config(value):
    if isinstance(value, dict):
        masked = {}
        for key, item in value.items():
            lower = str(key).lower()
            if _SENSITIVE_KEY_RE.search(lower) and not lower.endswith("_env"):
                masked[key] = "***"
            else:
                masked[key] = _mask_config(item)
        return masked
    if isinstance(value, list):
        return [_mask_config(item) for item in value]
    if isinstance(value, str):
        return mask_text(value, max_len=2000)
    return value


def _collect_sensitive_values(value) -> list[str]:
    values: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            lower = str(key).lower()
            if isinstance(item, str) and not lower.endswith("_env") and _SENSITIVE_KEY_RE.search(lower):
                if item:
                    values.append(item)
                    if item.lower().startswith("bearer "):
                        token = item.split(" ", 1)[1].strip()
                        if token:
                            values.append(token)
            else:
                values.extend(_collect_sensitive_values(item))
    elif isinstance(value, list):
        for item in value:
            values.extend(_collect_sensitive_values(item))
    return values


def _sanitize_error(error, config=None) -> str:
    text = str(error)
    if config:
        for secret in _collect_sensitive_values(config):
            if secret and secret in text:
                text = text.replace(secret, "***")
    return mask_text(text, max_len=500)


def _resolve_env_templates(value):
    if isinstance(value, str):
        def _replace(match):
            name = match.group(1)
            env_value = os.getenv(name)
            if env_value is None:
                raise SourceConfigError(f"缺少环境变量: {name}")
            return env_value

        return _ENV_TEMPLATE_RE.sub(_replace, value)
    if isinstance(value, dict):
        return {key: _resolve_env_templates(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_resolve_env_templates(item) for item in value]
    return value


def _get_secret(config: dict, key: str):
    env_name = config.get(f"{key}_env")
    if env_name:
        env_value = os.getenv(str(env_name))
        if not env_value:
            raise ValueError(f"缺少环境变量: {env_name}（用于 {key}）")
        return env_value
    raw = config.get(key)
    if raw in (None, ""):
        return None
    return str(_resolve_env_templates(str(raw)))


# ===== CRUD =====
def _serialize_source(row) -> dict:
    item = dict(row)
    item["config"] = _mask_config(item.get("config") or {})
    for field in ("last_sync_at", "created_at"):
        if item.get(field) is not None:
            item[field] = item[field].isoformat()
    return item


def _get_source_row(source_id: int) -> dict | None:
    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute("SELECT * FROM data_sources WHERE id = %s", (source_id,))
            row = cursor.fetchone()
            return dict(row) if row else None
    finally:
        conn.close()


def get_source(department_id: int, source_id: int) -> dict:
    row = _get_source_row(source_id)
    if row is None:
        raise SourceNotFound("数据源不存在")
    if row.get("department_id") != department_id:
        raise SourceForbidden("无权访问其他部门的数据源")
    return row


def list_sources(department_id: int) -> dict:
    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute(
                "SELECT * FROM data_sources WHERE department_id = %s ORDER BY id",
                (department_id,),
            )
            rows = [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()
    items = [_serialize_source(row) for row in rows]
    return {"total": len(items), "items": items}


def create_source(department_id: int, payload: dict) -> dict:
    source_type = str(payload.get("type") or "").strip().lower()
    if source_type not in SOURCE_TYPES:
        raise ValueError("type 仅支持 local / web / ftp / db / api")
    name = str(payload.get("name") or "").strip()
    if not name:
        raise ValueError("name 不能为空")
    config = payload.get("config") or {}
    if not isinstance(config, dict):
        raise ValueError("config 必须为 JSON 对象")
    visibility = str(payload.get("visibility") or "department").strip()[:32]
    sync_mode = str(payload.get("sync_mode") or "manual").strip().lower()
    if sync_mode not in SYNC_MODES:
        raise ValueError("sync_mode 仅支持 manual 或 schedule")

    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute(
                "INSERT INTO data_sources (type, name, config, department_id, visibility, sync_mode, status) "
                "VALUES (%s, %s, %s, %s, %s, %s, 'idle') RETURNING *",
                (
                    source_type,
                    name,
                    psycopg2.extras.Json(config),
                    department_id,
                    visibility,
                    sync_mode,
                ),
            )
            row = dict(cursor.fetchone())
        conn.commit()
    finally:
        conn.close()
    result = _serialize_source(row)
    result["message"] = "创建成功"
    return result


def update_source(department_id: int, source_id: int, payload: dict) -> dict:
    get_source(department_id, source_id)
    fields = []
    params: list = []
    if "name" in payload and payload["name"] is not None:
        name = str(payload["name"]).strip()
        if not name:
            raise ValueError("name 不能为空")
        fields.append("name = %s")
        params.append(name)
    if "config" in payload and payload["config"] is not None:
        if not isinstance(payload["config"], dict):
            raise ValueError("config 必须为 JSON 对象")
        fields.append("config = %s")
        params.append(psycopg2.extras.Json(payload["config"]))
    if "visibility" in payload and payload["visibility"] is not None:
        fields.append("visibility = %s")
        params.append(str(payload["visibility"]).strip()[:32])
    if "sync_mode" in payload and payload["sync_mode"] is not None:
        sync_mode = str(payload["sync_mode"]).strip().lower()
        if sync_mode not in SYNC_MODES:
            raise ValueError("sync_mode 仅支持 manual 或 schedule")
        fields.append("sync_mode = %s")
        params.append(sync_mode)
    if not fields:
        raise ValueError("没有需要更新的字段")

    params.extend([source_id, department_id])
    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute(
                f"UPDATE data_sources SET {', '.join(fields)} WHERE id = %s AND department_id = %s RETURNING *",
                params,
            )
            row = dict(cursor.fetchone())
        conn.commit()
    finally:
        conn.close()
    result = _serialize_source(row)
    result["message"] = "更新成功"
    return result


def delete_source(department_id: int, source_id: int) -> dict:
    get_source(department_id, source_id)
    conn = _db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "DELETE FROM data_sources WHERE id = %s AND department_id = %s",
                (source_id, department_id),
            )
        conn.commit()
    finally:
        conn.close()
    return {"deleted": source_id, "message": "删除成功"}


def list_sync_logs(department_id: int, source_id: int, limit: int = 50) -> dict:
    get_source(department_id, source_id)
    limit = max(1, min(int(limit or 50), 200))
    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute(
                "SELECT id, source_id, started_at, finished_at, fetched, success_count, fail_count, error, status "
                "FROM source_sync_logs WHERE source_id = %s ORDER BY id DESC LIMIT %s",
                (source_id, limit),
            )
            rows = [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()
    items = []
    for row in rows:
        for field in ("started_at", "finished_at"):
            if row.get(field) is not None:
                row[field] = row[field].isoformat()
        items.append(row)
    return {"total": len(items), "items": items}


# ===== 同步实现 =====
def _safe_error(config, exc) -> str:
    return _sanitize_error(exc, config)


def _sync_web(source: dict, owner_id: int | None) -> dict:
    department_id = source["department_id"]
    config = source.get("config") or {}
    resolved = _resolve_env_templates(config)
    urls = resolved.get("urls")
    if urls is None and resolved.get("url"):
        urls = [resolved.get("url")]
    if not isinstance(urls, list) or not urls:
        raise ValueError("web 数据源缺少 urls 配置")
    limit = int(resolved.get("max_urls") or app_config.SOURCE_SYNC_MAX_ITEMS)
    urls = [str(url).strip() for url in urls[:limit] if str(url).strip()]

    fetched = success = fail = 0
    errors: list[str] = []
    for url in urls:
        fetched += 1
        try:
            extracted = extract_url(url)
            text = (extracted.get("text") or "").strip()
            if not text:
                raise ValueError("网页正文为空")
            title = extracted.get("title") or ""
            existing = find_existing_document(department_id, "web", source_url=url)
            checksum = hashlib.sha256(text.encode("utf-8")).hexdigest()
            if existing and existing.get("checksum") == checksum:
                success += 1
                continue
            safe_title = re.sub(r"[^\w\-.]+", "_", title).strip("_")[:60] or "webpage"
            filename = existing["filename"] if existing else f"{safe_title}_{checksum[:8]}.txt"
            ingest_content(
                department_id=department_id,
                owner_id=owner_id,
                filename=filename,
                data=text.encode("utf-8"),
                source_type="web",
                source_url=url,
                source_path=None,
                source_meta={"title": title, "url": url},
                existing_doc=existing,
            )
            success += 1
        except Exception as exc:
            fail += 1
            errors.append(f"{url}: {_safe_error(resolved, exc)}")

    return {
        "fetched": fetched,
        "success_count": success,
        "fail_count": fail,
        "error": "; ".join(errors)[:1000] or None,
    }


def _ftp_walk(ftp: ftplib.FTP, root: str, limit: int) -> list[dict]:
    entries: list[dict] = []

    def _walk(path: str) -> None:
        if len(entries) >= limit:
            return
        try:
            items = list(ftp.mlsd(path))
        except Exception:
            try:
                names = ftp.nlst(path)
            except Exception:
                return
            for full in names:
                if len(entries) >= limit:
                    return
                name = str(full).rsplit("/", 1)[-1]
                if name in ("", ".", ".."):
                    continue
                size = 0
                modify = ""
                try:
                    size = int(ftp.size(full) or 0)
                except Exception:
                    pass
                try:
                    response = ftp.sendcmd(f"MDTM {full}")
                    modify = response.split()[-1] if response else ""
                except Exception:
                    pass
                entries.append({"name": name, "path": str(full), "size": size, "modify": modify})
            return
        for name, facts in items:
            if len(entries) >= limit:
                return
            if name in (".", ".."):
                continue
            full = f"{path.rstrip('/')}/{name}"
            typ = str(facts.get("type") or "").lower()
            if typ == "dir":
                _walk(full)
            else:
                try:
                    size = int(facts.get("size") or 0)
                except (TypeError, ValueError):
                    size = 0
                entries.append({
                    "name": name,
                    "path": full,
                    "size": size,
                    "modify": str(facts.get("modify") or ""),
                })

    _walk(root)
    return entries


def _sync_ftp(source: dict, owner_id: int | None) -> dict:
    department_id = source["department_id"]
    config = source.get("config") or {}
    resolved = _resolve_env_templates(config)
    host = str(resolved.get("host") or "").strip()
    if not host:
        raise ValueError("ftp 数据源缺少 host")
    port = int(resolved.get("port") or 21)
    directory = str(resolved.get("directory") or resolved.get("dir") or "/")
    username = str(resolved.get("username") or resolved.get("user") or "anonymous")
    password = _get_secret(config, "password") or ""
    limit = int(resolved.get("max_files") or app_config.SOURCE_SYNC_MAX_ITEMS)

    ftp = ftplib.FTP()
    ftp.connect(host, port, timeout=app_config.SOURCE_FTP_TIMEOUT)
    ftp.login(username, password)
    ftp.set_pasv(True)

    fetched = success = fail = 0
    errors: list[str] = []
    try:
        files = _ftp_walk(ftp, directory, limit)
        for file_info in files:
            fetched += 1
            path = file_info["path"]
            name = file_info["name"]
            size = file_info["size"]
            modify = file_info["modify"]
            try:
                existing = find_existing_document(department_id, "ftp", source_path=path)
                if existing:
                    meta = existing.get("source_meta") or {}
                    if str(meta.get("size")) == str(size) and str(meta.get("mtime") or "") == str(modify):
                        success += 1  # 路径+大小+修改时间未变：跳过增量
                        continue
                if size and size > app_config.SOURCE_FILE_MAX_BYTES:
                    raise ValueError(f"文件超过大小限制（最大 {app_config.SOURCE_FILE_MAX_BYTES} 字节）")
                buffer: list[bytes] = []
                ftp.retrbinary(f"RETR {path}", buffer.append)
                data = b"".join(buffer)
                if len(data) > app_config.SOURCE_FILE_MAX_BYTES:
                    raise ValueError(f"文件超过大小限制（最大 {app_config.SOURCE_FILE_MAX_BYTES} 字节）")
                ingest_content(
                    department_id=department_id,
                    owner_id=owner_id,
                    filename=existing["filename"] if existing else name,
                    data=data,
                    source_type="ftp",
                    source_url=None,
                    source_path=path,
                    source_meta={"size": size, "mtime": modify},
                    existing_doc=existing,
                )
                success += 1
            except Exception as exc:
                fail += 1
                errors.append(f"{path}: {_safe_error(resolved, exc)}")
    finally:
        try:
            ftp.quit()
        except Exception:
            try:
                ftp.close()
            except Exception:
                pass

    return {
        "fetched": fetched,
        "success_count": success,
        "fail_count": fail,
        "error": "; ".join(errors)[:1000] or None,
    }


def _assert_readonly_sql(sql: str) -> str:
    text = (sql or "").strip().rstrip(";").strip()
    if not text:
        raise ValueError("query 不能为空")
    if ";" in text:
        raise ValueError("只允许单条只读 SQL")
    parts = text.split()
    if not parts or parts[0].lower() not in ("select", "with"):
        raise ValueError("只允许 SELECT / WITH 只读查询")
    if _FORBIDDEN_SQL_RE.search(text):
        raise ValueError("SQL 包含写操作关键字，仅允许只读查询")
    return text


def _format_cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, default=str)
    if isinstance(value, (datetime.datetime, datetime.date, datetime.time)):
        return value.isoformat()
    return str(value)


def _sync_db(source: dict, owner_id: int | None) -> dict:
    department_id = source["department_id"]
    config = source.get("config") or {}
    resolved = _resolve_env_templates(config)
    query = str(resolved.get("query") or "").strip()
    table = str(resolved.get("table") or resolved.get("view") or "").strip()
    if not query and not table:
        raise ValueError("db 数据源需要配置 query 或 table/view")

    if query:
        sql_text = _assert_readonly_sql(query)
        source_label = "query"
    else:
        parts = table.split(".")
        if not all(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", part) for part in parts):
            raise ValueError("table/view 名称不合法")
        sql_text = "SELECT * FROM " + ".".join(f'"{part}"' for part in parts)
        source_label = table

    conn_kwargs: dict = {"connect_timeout": app_config.SOURCE_DB_TIMEOUT}
    if resolved.get("dsn"):
        conn_kwargs["dsn"] = str(resolved["dsn"])
    else:
        if resolved.get("host"):
            conn_kwargs["host"] = str(resolved["host"])
        if resolved.get("port"):
            conn_kwargs["port"] = int(resolved["port"])
        dbname = resolved.get("database") or resolved.get("dbname")
        if dbname:
            conn_kwargs["dbname"] = str(dbname)
        user = resolved.get("user") or resolved.get("username")
        if user:
            conn_kwargs["user"] = str(user)
        password = _get_secret(config, "password")
        if password:
            conn_kwargs["password"] = password

    conn = psycopg2.connect(**conn_kwargs)
    fetched = success = fail = 0
    errors: list[str] = []
    try:
        conn.set_session(readonly=True, autocommit=True)
        with conn.cursor() as cursor:
            cursor.execute(sql_text)
            columns = [desc[0] for desc in cursor.description or []]
            max_rows = app_config.SOURCE_DB_MAX_ROWS
            rows = cursor.fetchmany(max_rows + 1)
            truncated = len(rows) > max_rows
            rows = rows[:max_rows]
    finally:
        conn.close()

    for index, row in enumerate(rows, start=1):
        fetched += 1
        try:
            text = "\n".join(
                f"{column}: {_format_cell(value)}"
                for column, value in zip(columns, row)
                if value is not None
            ).strip()
            if not text:
                raise ValueError("行内容为空")
            source_path = f"source-{source['id']}/{source_label}/row-{index}"
            existing = find_existing_document(department_id, "db", source_path=source_path)
            safe_label = re.sub(r"[^\w\-.]+", "_", source_label)[:40] or "db"
            filename = existing["filename"] if existing else f"{safe_label}_row_{index}.txt"
            ingest_content(
                department_id=department_id,
                owner_id=owner_id,
                filename=filename,
                text=text,
                source_type="db",
                source_url=None,
                source_path=source_path,
                source_meta={"table": source_label, "row_index": index},
                existing_doc=existing,
            )
            success += 1
        except Exception as exc:
            fail += 1
            errors.append(f"row {index}: {_safe_error(resolved, exc)}")

    if truncated:
        errors.append(f"查询结果超过行数上限 {app_config.SOURCE_DB_MAX_ROWS}，已截断")
    return {
        "fetched": fetched,
        "success_count": success,
        "fail_count": fail,
        "error": "; ".join(errors)[:1000] or None,
    }


def _get_by_path(obj, path):
    if path is None:
        return obj
    current = obj
    for part in str(path).replace("[", ".").replace("]", "").split("."):
        if part == "":
            continue
        if isinstance(current, list):
            try:
                current = current[int(part)]
            except (IndexError, ValueError):
                return None
        elif isinstance(current, dict):
            current = current.get(part)
        else:
            return None
        if current is None:
            return None
    return current


def _extract_item_text(item, text_field) -> str:
    if text_field:
        value = _get_by_path(item, text_field)
        if value is None:
            raise ValueError(f"未找到文本字段: {text_field}")
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        for key in ("text", "content", "body", "summary"):
            if isinstance(item.get(key), str) and item[key].strip():
                return item[key]
    return json.dumps(item, ensure_ascii=False, default=str)


def _sync_api(source: dict, owner_id: int | None) -> dict:
    department_id = source["department_id"]
    config = source.get("config") or {}
    resolved = _resolve_env_templates(config)
    url = str(resolved.get("url") or "").strip()
    if not url:
        raise ValueError("api 数据源缺少 url")
    method = str(resolved.get("method") or "GET").strip().upper()
    if method not in ("GET", "POST"):
        raise ValueError("method 仅支持 GET / POST")
    headers = resolved.get("headers") or {}
    params = dict(resolved.get("params") or {})
    pagination = resolved.get("pagination") or {}
    items_path = resolved.get("items_path")
    text_field = resolved.get("text_field")
    url_field = resolved.get("url_field")
    max_pages = int(pagination.get("max_pages") or app_config.SOURCE_API_MAX_PAGES)
    page_param = pagination.get("param") or "page"
    size_param = pagination.get("size_param")
    page_size = pagination.get("size")
    start_page = int(pagination.get("start") or 1)
    total_pages = max_pages if pagination else 1

    fetched = success = fail = 0
    errors: list[str] = []

    for page in range(start_page, start_page + total_pages):
        request_params = dict(params)
        if pagination:
            request_params[page_param] = page
            if size_param and page_size is not None:
                request_params[size_param] = page_size
        try:
            with httpx.Client(timeout=app_config.SOURCE_API_TIMEOUT) as client:
                if method == "GET":
                    resp = client.request(method, url, headers=headers, params=request_params)
                else:
                    resp = client.request(method, url, headers=headers, json=request_params)
        except httpx.TimeoutException:
            raise ValueError("API 请求超时")
        except Exception:
            raise ValueError("API 请求失败，请检查 URL 与网络")
        if resp.status_code >= 400:
            raise ValueError(f"API 返回错误（HTTP {resp.status_code}）")
        try:
            data = resp.json()
        except Exception:
            raise ValueError("API 返回非 JSON 响应")

        items = _get_by_path(data, items_path) if items_path else None
        if items is None:
            if isinstance(data, list):
                items = data
            elif isinstance(data, dict):
                for key in ("items", "data", "records", "list", "results"):
                    if isinstance(data.get(key), list):
                        items = data[key]
                        break
                if items is None:
                    items = [data]
            else:
                items = [data]
        if not isinstance(items, list):
            items = [items]
        if not items:
            break

        for index, item in enumerate(items, start=1):
            fetched += 1
            try:
                text = _extract_item_text(item, text_field).strip()
                if not text:
                    raise ValueError("提取文本为空")
                item_url = None
                if url_field:
                    item_url = _get_by_path(item, url_field)
                source_key = str(item_url) if item_url else f"{url}#page{page}-item{index}"
                existing = find_existing_document(department_id, "api", source_url=source_key)
                checksum = hashlib.sha256(text.encode("utf-8")).hexdigest()
                if existing and existing.get("checksum") == checksum:
                    success += 1
                    continue
                filename = (
                    existing["filename"]
                    if existing
                    else f"api_{hashlib.sha256(source_key.encode('utf-8')).hexdigest()[:10]}.txt"
                )
                ingest_content(
                    department_id=department_id,
                    owner_id=owner_id,
                    filename=filename,
                    data=text.encode("utf-8"),
                    source_type="api",
                    source_url=source_key,
                    source_path=None,
                    source_meta={"page": page, "item_index": index},
                    existing_doc=existing,
                )
                success += 1
            except Exception as exc:
                fail += 1
                errors.append(f"page {page} item {index}: {_safe_error(resolved, exc)}")

        if not pagination:
            break
        if page_size and len(items) < int(page_size):
            break

    return {
        "fetched": fetched,
        "success_count": success,
        "fail_count": fail,
        "error": "; ".join(errors)[:1000] or None,
    }


def _dispatch_sync(source: dict, owner_id: int | None) -> dict:
    stype = source.get("type")
    if stype == "web":
        return _sync_web(source, owner_id)
    if stype == "ftp":
        return _sync_ftp(source, owner_id)
    if stype == "db":
        return _sync_db(source, owner_id)
    if stype == "api":
        return _sync_api(source, owner_id)
    if stype == "local":
        raise ValueError("local 类型数据源请通过上传接口导入，无需远程同步")
    raise ValueError(f"不支持的数据源类型: {stype}")


def _finish_sync(
    source_id: int,
    log_id: int | None,
    started_at: datetime.datetime,
    finished_at: datetime.datetime,
    fetched: int,
    success_count: int,
    fail_count: int,
    error_text: str | None,
    status: str,
) -> None:
    conn = _db_connection()
    try:
        with conn.cursor() as cursor:
            if log_id is not None:
                cursor.execute(
                    "UPDATE source_sync_logs SET finished_at = %s, fetched = %s, success_count = %s, "
                    "fail_count = %s, error = %s, status = %s WHERE id = %s",
                    (finished_at, fetched, success_count, fail_count, error_text, status, log_id),
                )
            cursor.execute(
                "UPDATE data_sources SET status = %s, last_sync_at = %s, last_error = %s WHERE id = %s",
                (status, finished_at, error_text, source_id),
            )
        conn.commit()
    finally:
        conn.close()


def _sync_worker(source_id: int, department_id: int, owner_id: int | None) -> None:
    started_at = datetime.datetime.now(datetime.timezone.utc)
    log_id = None
    source = None
    try:
        source = _get_source_row(source_id)
        conn = _db_connection()
        try:
            with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
                cursor.execute(
                    "INSERT INTO source_sync_logs (source_id, started_at, status) "
                    "VALUES (%s, %s, 'running') RETURNING id",
                    (source_id, started_at),
                )
                log_id = cursor.fetchone()["id"]
            conn.commit()
        finally:
            conn.close()

        result = _dispatch_sync(source, owner_id)
        finished_at = datetime.datetime.now(datetime.timezone.utc)
        success_count = int(result.get("success_count") or 0)
        fail_count = int(result.get("fail_count") or 0)
        fetched = int(result.get("fetched") or 0)
        error_text = result.get("error")
        status = "failed" if fail_count > 0 and success_count == 0 else "success"
        _finish_sync(
            source_id,
            log_id,
            started_at,
            finished_at,
            fetched,
            success_count,
            fail_count,
            error_text,
            status,
        )
    except Exception as exc:
        finished_at = datetime.datetime.now(datetime.timezone.utc)
        error_text = _sanitize_error(exc, (source or {}).get("config") if source else None)
        try:
            _finish_sync(source_id, log_id, started_at, finished_at, 0, 0, 0, error_text, "failed")
        except Exception:
            pass


def start_sync(department_id: int, source_id: int, owner_id: int | None = None) -> dict:
    """触发后台同步：状态置 running 后立即返回，供前端轮询状态。"""
    get_source(department_id, source_id)
    conn = _db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "UPDATE data_sources SET status = 'running', last_error = NULL "
                "WHERE id = %s AND department_id = %s AND status <> 'running' RETURNING id",
                (source_id, department_id),
            )
            row = cursor.fetchone()
        conn.commit()
    finally:
        conn.close()
    if not row:
        raise SourceBusy("该数据源正在同步中，请稍后重试")

    thread = threading.Thread(
        target=_sync_worker,
        args=(source_id, department_id, owner_id),
        daemon=True,
    )
    thread.start()
    return {"source_id": source_id, "status": "running", "message": "同步任务已启动"}


def _run_due_schedules() -> None:
    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute(
                "SELECT id, department_id, config, last_sync_at FROM data_sources "
                "WHERE sync_mode = 'schedule' AND status <> 'running' AND department_id IS NOT NULL"
            )
            rows = [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()

    now = datetime.datetime.now()
    for row in rows:
        config = row.get("config") or {}
        try:
            interval_minutes = int(config.get("schedule_interval_minutes") or 60)
        except (TypeError, ValueError):
            interval_minutes = 60
        last_sync = row.get("last_sync_at")
        if last_sync is not None:
            if last_sync.tzinfo is not None:
                last_sync = last_sync.astimezone().replace(tzinfo=None)
            if (now - last_sync).total_seconds() < interval_minutes * 60:
                continue
        try:
            start_sync(row["department_id"], row["id"], None)
        except SourceBusy:
            continue
        except Exception as exc:
            print(f"[source-scheduler] {mask_text(str(exc), max_len=300)}")


def start_scheduler() -> None:
    interval = app_config.SOURCE_SCHEDULER_INTERVAL_SECONDS
    if interval <= 0:
        return

    def _loop() -> None:
        while True:
            time.sleep(interval)
            try:
                _run_due_schedules()
            except Exception as exc:
                print(f"[source-scheduler] {mask_text(str(exc), max_len=300)}")

    threading.Thread(target=_loop, daemon=True).start()
