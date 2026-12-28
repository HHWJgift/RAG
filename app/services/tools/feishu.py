"""飞书机器人消息工具（自定义机器人 Webhook，需配置凭证）。"""
import base64
import hashlib
import hmac
import time

import httpx

from app import config as app_config
from app.services.tools.registry import Tool, ToolError, ToolParam


def _check_credentials() -> str | None:
    if not app_config.FEISHU_WEBHOOK_URL:
        return "未配置飞书机器人：请在环境变量中设置 FEISHU_WEBHOOK_URL"
    return None


def _run(args: dict, context: dict) -> dict:
    missing = _check_credentials()
    if missing:
        raise ToolError(missing)

    message = (args.get("message") or "").strip()
    if not message:
        raise ToolError("message 不能为空")
    target = (args.get("target") or "默认机器人").strip() or "默认机器人"
    msg_type = (args.get("msg_type") or "text").strip().lower()
    if msg_type != "text":
        raise ToolError("msg_type 目前仅支持 text")

    payload = {"msg_type": "text", "content": {"text": message}}
    if app_config.FEISHU_WEBHOOK_SECRET:
        timestamp = str(int(time.time()))
        string_to_sign = f"{timestamp}\n{app_config.FEISHU_WEBHOOK_SECRET}"
        mac = hmac.new(
            string_to_sign.encode("utf-8"), digestmod=hashlib.sha256
        ).digest()
        payload["timestamp"] = timestamp
        payload["sign"] = base64.b64encode(mac).decode("utf-8")

    try:
        with httpx.Client(timeout=app_config.TOOL_FEISHU_TIMEOUT) as client:
            resp = client.post(app_config.FEISHU_WEBHOOK_URL, json=payload)
    except httpx.TimeoutException:
        raise ToolError("飞书接口请求超时")
    except Exception:
        # 不暴露 webhook URL / 凭证
        raise ToolError("飞书接口请求失败，请检查 webhook 配置与网络")

    if resp.status_code >= 400:
        raise ToolError(f"飞书接口返回错误（HTTP {resp.status_code}）")
    try:
        body = resp.json()
    except Exception:
        raise ToolError("飞书接口返回非 JSON 响应")

    code = body.get("code", body.get("StatusCode"))
    if code not in (0, None):
        message_text = body.get("msg") or body.get("StatusMessage") or "未知错误"
        raise ToolError(f"飞书返回错误: {message_text}")

    return {
        "sent": True,
        "target": target,
        "msg_type": msg_type,
        "signed": bool(app_config.FEISHU_WEBHOOK_SECRET),
        "summary": f"已向「{target}」发送飞书消息（{len(message)} 字）",
    }


TOOL = Tool(
    name="feishu",
    description="向飞书群机器人发送文本消息（需配置 FEISHU_WEBHOOK_URL，可选 FEISHU_WEBHOOK_SECRET 签名）",
    params=[
        ToolParam("message", "string", True, "要发送的消息内容"),
        ToolParam(
            "target",
            "string",
            False,
            "目标会话/机器人名称（用于审计标识；实际目标由 FEISHU_WEBHOOK_URL 决定）",
        ),
        ToolParam("msg_type", "string", False, "消息类型，目前仅支持 text（默认 text）"),
    ],
    handler=_run,
    timeout=app_config.TOOL_FEISHU_TIMEOUT,
    requires_credentials=True,
    credential_check=_check_credentials,
    rate_limit_per_min=app_config.TOOL_FEISHU_RATE_LIMIT_PER_MIN,
)
