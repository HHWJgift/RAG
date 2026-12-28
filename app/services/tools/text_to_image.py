"""文生图工具（调用外部文本生图服务，需配置凭证）。"""
import httpx

from app import config as app_config
from app.services.tools.registry import Tool, ToolError, ToolParam


def _check_credentials() -> str | None:
    if not app_config.IMAGE_GEN_API_URL:
        return "未配置文生图服务：请在环境变量中设置 IMAGE_GEN_API_URL"
    if not app_config.IMAGE_GEN_API_KEY:
        return "未配置文生图服务：请在环境变量中设置 IMAGE_GEN_API_KEY"
    return None


def _run(args: dict, context: dict) -> dict:
    missing = _check_credentials()
    if missing:
        raise ToolError(missing)

    prompt = (args.get("prompt") or "").strip()
    if not prompt:
        raise ToolError("prompt 不能为空")
    size = (args.get("size") or "1024x1024").strip()
    n = int(args.get("n") or 1)
    if n < 1 or n > 4:
        raise ToolError("n 取值范围为 1~4")

    payload = {"prompt": prompt, "size": size, "n": n}
    if app_config.IMAGE_GEN_MODEL:
        payload["model"] = app_config.IMAGE_GEN_MODEL
    headers = {"Authorization": f"Bearer {app_config.IMAGE_GEN_API_KEY}"}

    try:
        with httpx.Client(timeout=app_config.TOOL_TEXT_TO_IMAGE_TIMEOUT) as client:
            resp = client.post(app_config.IMAGE_GEN_API_URL, headers=headers, json=payload)
    except httpx.TimeoutException:
        raise ToolError("文生图服务请求超时")
    except Exception:
        raise ToolError("文生图服务请求失败，请检查 IMAGE_GEN_API_URL 与网络")

    if resp.status_code >= 400:
        raise ToolError(f"文生图服务返回错误（HTTP {resp.status_code}）")
    try:
        body = resp.json()
    except Exception:
        raise ToolError("文生图服务返回非 JSON 响应")

    images = []
    for item in body.get("data") or []:
        if not isinstance(item, dict):
            continue
        if item.get("url"):
            images.append({"url": item["url"]})
        elif item.get("b64_json"):
            images.append({"b64_json": item["b64_json"]})
    if not images:
        raise ToolError("文生图服务未返回图片数据")

    return {
        "images": images,
        "size": size,
        "summary": f"已生成 {len(images)} 张图片（{size}）",
    }


TOOL = Tool(
    name="text_to_image",
    description="根据文本提示词生成图片（需配置 IMAGE_GEN_API_URL / IMAGE_GEN_API_KEY）",
    params=[
        ToolParam("prompt", "string", True, "图片描述提示词"),
        ToolParam("size", "string", False, "图片尺寸，如 1024x1024（默认 1024x1024）"),
        ToolParam("n", "integer", False, "生成图片数量，取值 1~4（默认 1）"),
    ],
    handler=_run,
    timeout=app_config.TOOL_TEXT_TO_IMAGE_TIMEOUT,
    requires_credentials=True,
    credential_check=_check_credentials,
)
