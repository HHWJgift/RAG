"""SMTP 邮件发送工具（需配置 SMTP 凭证）。"""
import base64
import re
import smtplib
from email.message import EmailMessage

from app import config as app_config
from app.services.tools.registry import Tool, ToolError, ToolParam

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def _check_credentials() -> str | None:
    missing = []
    if not app_config.SMTP_HOST:
        missing.append("SMTP_HOST")
    if not app_config.SMTP_USER:
        missing.append("SMTP_USER")
    if not app_config.SMTP_PASSWORD:
        missing.append("SMTP_PASSWORD")
    if missing:
        return "未配置 SMTP 邮件服务：请设置环境变量 " + "、".join(missing)
    return None


def _mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    if not domain:
        return "***"
    return (local[:1] + "***@" + domain) if local else "***@" + domain


def _run(args: dict, context: dict) -> dict:
    missing = _check_credentials()
    if missing:
        raise ToolError(missing)

    raw_to = (args.get("to") or "").strip()
    recipients = [item.strip() for item in raw_to.split(",") if item.strip()]
    if not recipients:
        raise ToolError("to 不能为空（多个收件人用英文逗号分隔）")
    if len(recipients) > app_config.TOOL_EMAIL_MAX_RECIPIENTS:
        raise ToolError(
            f"收件人数量超过限制（最多 {app_config.TOOL_EMAIL_MAX_RECIPIENTS} 个）"
        )
    for recipient in recipients:
        if not _EMAIL_RE.match(recipient):
            raise ToolError(f"收件人邮箱格式不正确: {recipient[:1]}***")

    subject = (args.get("subject") or "").strip()
    body = args.get("body") or ""
    if not subject:
        raise ToolError("subject 不能为空")
    if not body:
        raise ToolError("body 不能为空")

    attachments = args.get("attachments") or []
    if not isinstance(attachments, list):
        raise ToolError("attachments 必须为数组")
    if len(attachments) > app_config.TOOL_EMAIL_MAX_ATTACHMENTS:
        raise ToolError(
            f"附件数量超过限制（最多 {app_config.TOOL_EMAIL_MAX_ATTACHMENTS} 个）"
        )

    message = EmailMessage()
    message["From"] = app_config.SMTP_FROM or app_config.SMTP_USER
    message["To"] = ", ".join(recipients)
    message["Subject"] = subject
    message.set_content(body)

    attachment_names = []
    for index, item in enumerate(attachments, start=1):
        if not isinstance(item, dict):
            raise ToolError("attachments 每一项必须为 {filename, content_base64} 对象")
        filename = str(item.get("filename") or f"attachment-{index}").strip()
        content_b64 = item.get("content_base64")
        if not content_b64 or not isinstance(content_b64, str):
            raise ToolError(f"附件 {filename} 缺少 content_base64")
        if content_b64.startswith("data:") and "," in content_b64:
            content_b64 = content_b64.split(",", 1)[1]
        try:
            raw = base64.b64decode(content_b64)
        except Exception:
            raise ToolError(f"附件 {filename} 的 content_base64 不合法")
        if len(raw) > app_config.TOOL_FILE_MAX_BYTES:
            raise ToolError(
                f"附件 {filename} 超过大小限制（最大 {app_config.TOOL_FILE_MAX_BYTES} 字节）"
            )
        message.add_attachment(
            raw, maintype="application", subtype="octet-stream", filename=filename
        )
        attachment_names.append(filename)

    try:
        if app_config.SMTP_USE_SSL:
            server = smtplib.SMTP_SSL(
                app_config.SMTP_HOST,
                app_config.SMTP_PORT,
                timeout=app_config.TOOL_EMAIL_TIMEOUT,
            )
        else:
            server = smtplib.SMTP(
                app_config.SMTP_HOST,
                app_config.SMTP_PORT,
                timeout=app_config.TOOL_EMAIL_TIMEOUT,
            )
        with server:
            if app_config.SMTP_USE_TLS and not app_config.SMTP_USE_SSL:
                server.starttls()
            server.login(app_config.SMTP_USER, app_config.SMTP_PASSWORD)
            server.send_message(message)
    except smtplib.SMTPAuthenticationError:
        raise ToolError("SMTP 认证失败，请检查 SMTP_USER / SMTP_PASSWORD")
    except smtplib.SMTPException:
        raise ToolError("邮件发送失败，请检查 SMTP 配置")
    except Exception:
        raise ToolError("邮件发送失败，请检查 SMTP 配置或网络")

    return {
        "sent": True,
        "recipients": [_mask_email(item) for item in recipients],
        "recipient_count": len(recipients),
        "subject": subject,
        "attachments": attachment_names,
        "summary": f"已发送邮件给 {len(recipients)} 位收件人：{subject}",
    }


TOOL = Tool(
    name="email",
    description="通过 SMTP 发送邮件（收件人、主题、正文、可选附件；需配置 SMTP_HOST / SMTP_USER / SMTP_PASSWORD）",
    params=[
        ToolParam("to", "string", True, "收件人邮箱，多个用英文逗号分隔"),
        ToolParam("subject", "string", True, "邮件主题"),
        ToolParam("body", "string", True, "邮件正文（纯文本）"),
        ToolParam(
            "attachments",
            "array",
            False,
            "附件数组，每项为 {filename, content_base64}",
        ),
    ],
    handler=_run,
    timeout=app_config.TOOL_EMAIL_TIMEOUT,
    requires_credentials=True,
    credential_check=_check_credentials,
    rate_limit_per_min=app_config.TOOL_EMAIL_RATE_LIMIT_PER_MIN,
)
