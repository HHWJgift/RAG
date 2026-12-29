"""知识图谱管理员接口：导入 / 导出 / 模板 / 场景 / 节点 / 邻居（仅 admin，部门隔离）。"""
import json
import os

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from app.routers.audit import require_admin
from app.services import graph as graph_service

router = APIRouter()


def _admin_department(current_user: dict) -> int:
    department_id = current_user.get("department_id")
    if department_id is None:
        raise HTTPException(status_code=403, detail="当前管理员未分配部门，无法操作图谱")
    return department_id


@router.post("/api/admin/graph/import")
def graph_import(
    file: UploadFile = File(...),
    mode: str = "append",
    current_user: dict = Depends(require_admin),
):
    department_id = _admin_department(current_user)
    mode = (mode or "append").strip().lower()
    if mode not in ("append", "overwrite"):
        raise HTTPException(status_code=400, detail="mode 仅支持 append 或 overwrite")

    filename = file.filename or ""
    ext = os.path.splitext(filename)[1].lower()
    if ext not in (".json", ".csv"):
        raise HTTPException(status_code=400, detail="仅支持 .json 或 .csv 文件")

    data = file.file.read()
    if not data:
        raise HTTPException(status_code=400, detail="文件为空")
    if len(data) > graph_service.IMPORT_MAX_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"文件超过大小限制（最大 {graph_service.IMPORT_MAX_BYTES} 字节）",
        )

    try:
        return graph_service.import_graph(department_id, ext, data, mode)
    except graph_service.GraphImportFatal as exc:
        raise HTTPException(status_code=400, detail=f"文件解析失败: {exc}")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"图谱导入失败: {exc}")


@router.get("/api/admin/graph/export")
def graph_export(current_user: dict = Depends(require_admin)):
    department_id = _admin_department(current_user)
    payload = graph_service.export_graph(department_id)
    content = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    headers = {"Content-Disposition": 'attachment; filename="graph_export.json"'}
    return StreamingResponse(iter([content]), media_type="application/json", headers=headers)


@router.get("/api/admin/graph/template")
def graph_template(
    kind: str = "json",
    current_user: dict = Depends(require_admin),
):
    _admin_department(current_user)
    kind = (kind or "json").strip().lower()
    if kind == "json":
        content = graph_service.build_json_template()
        headers = {"Content-Disposition": 'attachment; filename="graph_template.json"'}
        return StreamingResponse(iter([content]), media_type="application/json", headers=headers)
    if kind == "csv":
        content = graph_service.build_csv_template()
        headers = {"Content-Disposition": 'attachment; filename="graph_template.csv"'}
        return StreamingResponse(iter([content]), media_type="text/csv", headers=headers)
    raise HTTPException(status_code=400, detail="kind 仅支持 json 或 csv")


@router.get("/api/admin/graph/scenes")
def graph_scenes(current_user: dict = Depends(require_admin)):
    department_id = _admin_department(current_user)
    return graph_service.list_scenes(department_id)


@router.get("/api/admin/graph/nodes")
def graph_nodes(
    scene_id: int | None = None,
    keyword: str | None = None,
    entity_type: str | None = None,
    page: int = 1,
    page_size: int = 20,
    current_user: dict = Depends(require_admin),
):
    department_id = _admin_department(current_user)
    return graph_service.list_nodes(
        department_id=department_id,
        scene_id=scene_id,
        keyword=keyword,
        entity_type=entity_type,
        page=page,
        page_size=page_size,
    )


@router.get("/api/admin/graph/nodes/{node_id}/neighbors")
def graph_node_neighbors(node_id: int, current_user: dict = Depends(require_admin)):
    department_id = _admin_department(current_user)
    try:
        return graph_service.get_node_neighbors(department_id, node_id)
    except graph_service.GraphNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except graph_service.GraphForbidden as exc:
        raise HTTPException(status_code=403, detail=str(exc))
