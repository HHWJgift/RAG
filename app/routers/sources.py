"""多源数据接入管理员接口（仅 admin，按数据源 department_id 隔离）。"""
from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel, Field

from app.routers.audit import require_admin
from app.services import sources as source_service

router = APIRouter()


def _admin_department(current_user: dict) -> int:
    department_id = current_user.get("department_id")
    if department_id is None:
        raise HTTPException(status_code=403, detail="当前管理员未分配部门，无法操作数据源")
    return department_id


class SourceCreateRequest(BaseModel):
    type: str
    name: str
    config: dict = Field(default_factory=dict)
    visibility: str = "department"
    sync_mode: str = "manual"


class SourceUpdateRequest(BaseModel):
    name: str | None = None
    config: dict | None = None
    visibility: str | None = None
    sync_mode: str | None = None


def _raise_source_error(exc: Exception) -> None:
    if isinstance(exc, source_service.SourceNotFound):
        raise HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, source_service.SourceForbidden):
        raise HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, source_service.SourceBusy):
        raise HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, ValueError):
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/api/admin/sources")
def list_sources(current_user: dict = Depends(require_admin)):
    department_id = _admin_department(current_user)
    return source_service.list_sources(department_id)


@router.post("/api/admin/sources")
def create_source(
    request: SourceCreateRequest,
    current_user: dict = Depends(require_admin),
):
    department_id = _admin_department(current_user)
    try:
        return source_service.create_source(department_id, request.model_dump())
    except Exception as exc:
        _raise_source_error(exc)
        raise HTTPException(status_code=500, detail=f"创建数据源失败: {exc}")


@router.patch("/api/admin/sources/{source_id}")
def update_source(
    source_id: int,
    request: SourceUpdateRequest,
    current_user: dict = Depends(require_admin),
):
    department_id = _admin_department(current_user)
    try:
        return source_service.update_source(
            department_id, source_id, request.model_dump(exclude_unset=True)
        )
    except Exception as exc:
        _raise_source_error(exc)
        raise HTTPException(status_code=500, detail=f"更新数据源失败: {exc}")


@router.delete("/api/admin/sources/{source_id}")
def delete_source(source_id: int, current_user: dict = Depends(require_admin)):
    department_id = _admin_department(current_user)
    try:
        return source_service.delete_source(department_id, source_id)
    except Exception as exc:
        _raise_source_error(exc)
        raise HTTPException(status_code=500, detail=f"删除数据源失败: {exc}")


@router.post("/api/admin/sources/{source_id}/sync")
def sync_source(source_id: int, current_user: dict = Depends(require_admin)):
    department_id = _admin_department(current_user)
    try:
        return source_service.start_sync(department_id, source_id, current_user.get("id"))
    except Exception as exc:
        _raise_source_error(exc)
        raise HTTPException(status_code=500, detail=f"启动同步失败: {exc}")


@router.get("/api/admin/sources/{source_id}/logs")
def source_logs(
    source_id: int,
    limit: int = 50,
    current_user: dict = Depends(require_admin),
):
    department_id = _admin_department(current_user)
    try:
        return source_service.list_sync_logs(department_id, source_id, limit)
    except Exception as exc:
        _raise_source_error(exc)
        raise HTTPException(status_code=500, detail=f"查询同步日志失败: {exc}")
