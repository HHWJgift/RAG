"""工具集接口：工具清单与统一调用入口。

调用体兼容两种写法：
- {"params": {"url": "https://..."}}
- {"url": "https://..."}（扁平参数）
"""
from fastapi import APIRouter, Body, Depends, HTTPException

from app.security import get_current_user
from app.services.tools.registry import invoke_tool, list_tool_definitions

router = APIRouter()


@router.get("/api/tools")
def list_tools(current_user: dict = Depends(get_current_user)):
    return {"tools": list_tool_definitions()}


@router.post("/api/tools/{name}/invoke")
def invoke_tool_endpoint(
    name: str,
    payload: dict = Body(default={}),
    current_user: dict = Depends(get_current_user),
):
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="请求体必须为 JSON 对象")
    if isinstance(payload.get("params"), dict):
        params = payload["params"]
    else:
        params = payload

    result = invoke_tool(name, params, current_user)
    error_type = result.pop("_error_type", None)
    if error_type == "not_found":
        raise HTTPException(status_code=404, detail=result.get("error") or f"工具不存在: {name}")
    if error_type == "validation":
        raise HTTPException(status_code=400, detail=result.get("error") or "参数校验失败")
    return result
