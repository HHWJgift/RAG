"""工具注册中心与统一调用层。

职责：
- 工具元数据登记（name / description / params / timeout / requires_credentials / 频次限制）；
- 统一调用：参数校验、凭证检查、频次限制、超时控制、异常捕获、错误脱敏、部门上下文、调用审计；
- 密钥/密码/邮箱脱敏，审计参数不落明文敏感信息；
- 每次调用写入 tool_call_logs（独立于 audit_logs）。

新增工具只需在对应模块定义 TOOL = Tool(...) 并在 _build_registry() 登记，
调用层与前端主流程无需修改。
"""
import json
import re
import threading
import time
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from dataclasses import dataclass
from typing import Any, Callable

import psycopg2.extras

from app import config as app_config
from app.db import _db_connection


class ToolError(Exception):
    """可预期、可直接展示给用户的工具错误。"""


@dataclass
class ToolParam:
    name: str
    type: str  # string | integer | number | boolean | object | array | any
    required: bool = False
    description: str = ""


@dataclass
class Tool:
    name: str
    description: str
    params: list[ToolParam]
    handler: Callable[[dict, dict], Any]
    timeout: float
    requires_credentials: bool = False
    credential_check: Callable[[], str | None] | None = None
    rate_limit_per_min: int = 0


_REGISTRY: dict[str, Tool] | None = None
_RATE_LOCK = threading.Lock()
_RATE_HISTORY: dict[tuple[int, str], deque] = defaultdict(deque)

_SENSITIVE_KEY_RE = re.compile(
    r"(password|passwd|pwd|token|secret|api[_-]?key|apikey|authorization|credential|webhook)",
    re.I,
)
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?<!\d)(1[3-9]\d)\d{4}(\d{4})(?!\d)")
_SECRET_ASSIGN_RE = re.compile(
    r"(?i)(password|passwd|pwd|token|secret|api[_-]?key|authorization)\s*[:=]\s*\S+"
)


def _secret_values() -> list[str]:
    values = [
        getattr(app_config, "IMAGE_GEN_API_KEY", ""),
        getattr(app_config, "FEISHU_WEBHOOK_URL", ""),
        getattr(app_config, "FEISHU_WEBHOOK_SECRET", ""),
        getattr(app_config, "SMTP_PASSWORD", ""),
    ]
    return [value for value in values if value]


def _mask_email(match: re.Match) -> str:
    value = match.group(0)
    local, _, domain = value.partition("@")
    if not domain:
        return "***"
    return (local[:1] + "***@" + domain) if local else "***@" + domain


def mask_text(text: str, max_len: int = 500) -> str:
    """文本脱敏：邮箱、手机号、已配置密钥原文、key=value 形式，并截断。"""
    masked = _EMAIL_RE.sub(_mask_email, text or "")
    masked = _PHONE_RE.sub(r"\1****\2", masked)
    masked = _SECRET_ASSIGN_RE.sub(lambda m: f"{m.group(1)}=***", masked)
    for secret in _secret_values():
        if secret and secret in masked:
            masked = masked.replace(secret, "***")
    if len(masked) > max_len:
        masked = masked[:max_len] + "...(truncated)"
    return masked


def mask_params(value: Any, _depth: int = 0) -> Any:
    """递归脱敏参数：敏感 key 整体打码，字符串内邮箱/手机/密钥打码，长文本截断。"""
    if _depth > 5:
        return "..."
    if isinstance(value, dict):
        masked = {}
        for key, val in value.items():
            if _SENSITIVE_KEY_RE.search(str(key)):
                masked[key] = "***"
            else:
                masked[key] = mask_params(val, _depth + 1)
        return masked
    if isinstance(value, (list, tuple)):
        return [mask_params(item, _depth + 1) for item in list(value)[:50]]
    if isinstance(value, str):
        masked = _EMAIL_RE.sub(_mask_email, value)
        masked = _PHONE_RE.sub(r"\1****\2", masked)
        for secret in _secret_values():
            if secret:
                masked = masked.replace(secret, "***")
        if len(masked) > 200:
            masked = masked[:200] + "...(truncated)"
        return masked
    return value


def _build_registry() -> dict[str, Tool]:
    from app.services.tools import (
        data_file,
        email_sender,
        feishu,
        flowchart,
        text_to_image,
        web_extract,
    )

    tools = [
        text_to_image.TOOL,
        data_file.TOOL,
        feishu.TOOL,
        email_sender.TOOL,
        web_extract.TOOL,
        flowchart.TOOL,
    ]
    return {tool.name: tool for tool in tools}


def get_registry() -> dict[str, Tool]:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = _build_registry()
    return _REGISTRY


def list_tool_definitions() -> list[dict]:
    """返回工具清单及参数定义（用于 GET /api/tools）。"""
    return [
        {
            "name": tool.name,
            "description": tool.description,
            "requires_credentials": tool.requires_credentials,
            "timeout": tool.timeout,
            "rate_limit_per_min": tool.rate_limit_per_min,
            "params": [
                {
                    "name": param.name,
                    "type": param.type,
                    "required": param.required,
                    "description": param.description,
                }
                for param in tool.params
            ],
        }
        for tool in get_registry().values()
    ]


def _coerce_param(param: ToolParam, value: Any) -> Any:
    if param.type == "any":
        return value
    if param.type == "string":
        if isinstance(value, str):
            return value
        raise ToolError(f"参数 {param.name} 应为字符串")
    if param.type == "integer":
        if isinstance(value, bool):
            raise ToolError(f"参数 {param.name} 应为整数")
        if isinstance(value, int):
            return value
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if isinstance(value, str) and value.strip().lstrip("-").isdigit():
            return int(value.strip())
        raise ToolError(f"参数 {param.name} 应为整数")
    if param.type == "number":
        if isinstance(value, bool):
            raise ToolError(f"参数 {param.name} 应为数字")
        try:
            return float(value)
        except (TypeError, ValueError):
            raise ToolError(f"参数 {param.name} 应为数字")
    if param.type == "boolean":
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().lower() in ("true", "false"):
            return value.strip().lower() == "true"
        raise ToolError(f"参数 {param.name} 应为布尔值")
    if param.type == "object":
        if isinstance(value, dict):
            return value
        raise ToolError(f"参数 {param.name} 应为对象")
    if param.type == "array":
        if isinstance(value, list):
            return value
        raise ToolError(f"参数 {param.name} 应为数组")
    return value


def validate_params(tool: Tool, raw_params: Any) -> dict:
    if raw_params is None:
        raw_params = {}
    if not isinstance(raw_params, dict):
        raise ToolError("params 必须为 JSON 对象")
    declared = {param.name: param for param in tool.params}
    unknown = sorted(key for key in raw_params if key not in declared)
    if unknown:
        raise ToolError(f"存在未声明参数: {', '.join(unknown)}")

    args: dict = {}
    for param in tool.params:
        if param.name in raw_params and raw_params[param.name] is not None:
            args[param.name] = _coerce_param(param, raw_params[param.name])
        elif param.required:
            raise ToolError(f"缺少必填参数: {param.name}")
    return args


def _check_rate_limit(tool: Tool, user_id: int) -> None:
    limit = tool.rate_limit_per_min
    if not limit or limit <= 0:
        return
    now = time.monotonic()
    key = (user_id, tool.name)
    with _RATE_LOCK:
        history = _RATE_HISTORY[key]
        while history and now - history[0] > 60:
            history.popleft()
        if len(history) >= limit:
            raise ToolError(
                f"调用过于频繁：{tool.name} 每分钟最多调用 {limit} 次，请稍后重试"
            )
        history.append(now)


def _summarize_result(result: Any) -> str:
    if isinstance(result, dict) and isinstance(result.get("summary"), str):
        text = result["summary"]
    else:
        try:
            text = json.dumps(result, ensure_ascii=False, default=str)
        except Exception:
            text = str(result)
    return mask_text(text, max_len=500)


def _write_tool_audit(
    tool_name: str,
    current_user: dict,
    params_masked: Any,
    latency_ms: int,
    success: bool,
    error: str | None,
    result_summary: str | None,
) -> None:
    try:
        conn = _db_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO tool_call_logs "
                    "(tool_name, user_id, username, department_id, params_masked, latency_ms, "
                    "success, error, result_summary) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (
                        tool_name,
                        current_user.get("id"),
                        current_user.get("username"),
                        current_user.get("department_id"),
                        psycopg2.extras.Json(params_masked),
                        latency_ms,
                        success,
                        error,
                        result_summary,
                    ),
                )
            conn.commit()
        finally:
            conn.close()
    except Exception as exc:
        print(
            json.dumps(
                {
                    "event": "tool_call_audit_failed",
                    "tool_name": tool_name,
                    "user_id": current_user.get("id"),
                    "error": mask_text(str(exc)),
                },
                ensure_ascii=False,
            ),
            flush=True,
        )


def invoke_tool(name: str, raw_params: Any, current_user: dict) -> dict:
    """统一调用入口：校验 → 凭证/频次 → 超时执行 → 错误脱敏 → 写 tool_call_logs。"""
    started = time.perf_counter()
    registry = get_registry()
    params_masked = mask_params(raw_params if isinstance(raw_params, dict) else {})

    def _finish(
        success: bool,
        result: Any = None,
        error: str | None = None,
        error_type: str | None = None,
    ) -> dict:
        latency_ms = int((time.perf_counter() - started) * 1000)
        safe_error = mask_text(error, max_len=500) if error else None
        summary = _summarize_result(result) if success else None
        _write_tool_audit(
            name,
            current_user,
            params_masked,
            latency_ms,
            success,
            safe_error,
            summary,
        )
        payload: dict = {"tool": name, "success": success, "latency_ms": latency_ms}
        if success:
            payload["result"] = result
        else:
            payload["error"] = safe_error
            if error_type:
                payload["_error_type"] = error_type
        return payload

    tool = registry.get(name)
    if tool is None:
        return _finish(False, error=f"工具不存在: {name}", error_type="not_found")

    try:
        args = validate_params(tool, raw_params)
    except ToolError as exc:
        return _finish(False, error=f"参数校验失败: {exc}", error_type="validation")

    # 参数校验通过后再脱敏（仅审计已声明参数）
    params_masked = mask_params(args)

    if tool.requires_credentials and tool.credential_check is not None:
        try:
            missing_message = tool.credential_check()
        except Exception as exc:
            missing_message = f"凭证检查失败: {exc}"
        if missing_message:
            return _finish(False, error=missing_message, error_type="credentials")

    try:
        _check_rate_limit(tool, current_user.get("id") or 0)
    except ToolError as exc:
        return _finish(False, error=str(exc), error_type="rate_limit")

    context = {
        "user_id": current_user.get("id"),
        "username": current_user.get("username"),
        "department_id": current_user.get("department_id"),
        "role": current_user.get("role"),
    }

    executor = ThreadPoolExecutor(max_workers=1)
    try:
        future = executor.submit(tool.handler, args, context)
        try:
            result = future.result(timeout=tool.timeout)
        except FuturesTimeoutError:
            return _finish(
                False,
                error=f"工具执行超时（超过 {tool.timeout} 秒）",
                error_type="timeout",
            )
        except ToolError as exc:
            return _finish(False, error=str(exc), error_type="tool_error")
        except Exception as exc:
            return _finish(False, error=f"工具执行失败: {exc}", error_type="exception")
    finally:
        executor.shutdown(wait=False)

    if result is None:
        result = {"summary": "执行完成"}
    return _finish(True, result=result)
