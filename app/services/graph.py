"""知识图谱存储服务（PostgreSQL）。

提供：导入（CSV/JSON，append/overwrite，逐行校验）、导出、模板、场景/节点/邻居查询。
所有操作按 department_id 做部门隔离。
"""
import csv
import io
import json
import re

import psycopg2.extras

from app.db import _db_connection

IMPORT_MAX_BYTES = 10 * 1024 * 1024

_CSV_COLUMNS = [
    "record_type",
    "scene",
    "scene_description",
    "name",
    "entity_type",
    "aliases",
    "properties",
    "source_doc",
    "from_name",
    "to_name",
    "relation_type",
]


class GraphImportFatal(Exception):
    """文件级致命错误（无法解析，不适合逐行报错）。"""


class GraphNotFound(Exception):
    pass


class GraphForbidden(Exception):
    pass


def _parse_aliases(value) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        if text.startswith("["):
            try:
                data = json.loads(text)
                if isinstance(data, list):
                    return [str(item).strip() for item in data if str(item).strip()]
            except ValueError:
                pass
        return [part.strip() for part in re.split(r"[|｜]", text) if part.strip()]
    raise ValueError("aliases 必须为字符串数组或 | 分隔的字符串")


def _parse_properties(value) -> dict:
    if value is None or value == "":
        return {}
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return {}
        try:
            data = json.loads(text)
        except ValueError:
            raise ValueError("properties 不是合法 JSON")
        if not isinstance(data, dict):
            raise ValueError("properties 必须为 JSON 对象")
        return data
    raise ValueError("properties 必须为 JSON 对象")


def _parse_json_records(data: bytes) -> tuple[list[dict], list[dict]]:
    try:
        payload = json.loads(data.decode("utf-8-sig"))
    except Exception as exc:
        raise GraphImportFatal(f"JSON 解析失败: {exc}")
    if not isinstance(payload, dict):
        raise GraphImportFatal("JSON 顶层必须为对象")

    errors: list[dict] = []
    records: list[dict] = []

    scene = payload.get("scene")
    scene_name = ""
    scene_description = ""
    if isinstance(scene, dict):
        scene_name = str(scene.get("name") or "").strip()
        scene_description = str(scene.get("description") or "").strip()
    elif isinstance(scene, str):
        scene_name = scene.strip()
    if not scene_name:
        errors.append({"line": 1, "reason": "缺少 scene.name"})

    nodes = payload.get("nodes", [])
    relations = payload.get("relations", [])
    if not isinstance(nodes, list) or not isinstance(relations, list):
        raise GraphImportFatal("nodes / relations 必须为数组")

    line_no = 0
    for item in nodes:
        line_no += 1
        if not isinstance(item, dict):
            errors.append({"line": line_no, "reason": "节点记录必须为 JSON 对象"})
            continue
        records.append({
            "line": line_no,
            "type": "node",
            "scene": scene_name,
            "scene_description": scene_description,
            "name": item.get("name"),
            "entity_type": item.get("entity_type"),
            "aliases": item.get("aliases"),
            "properties": item.get("properties"),
            "source_doc": item.get("source_doc"),
        })

    for item in relations:
        line_no += 1
        if not isinstance(item, dict):
            errors.append({"line": line_no, "reason": "关系记录必须为 JSON 对象"})
            continue
        records.append({
            "line": line_no,
            "type": "relation",
            "scene": scene_name,
            "scene_description": scene_description,
            "from_name": item.get("from") or item.get("from_name"),
            "to_name": item.get("to") or item.get("to_name"),
            "relation_type": item.get("relation_type"),
            "properties": item.get("properties"),
            "source_doc": item.get("source_doc"),
        })

    return records, errors


def _parse_csv_records(data: bytes) -> tuple[list[dict], list[dict]]:
    text = None
    for encoding in ("utf-8-sig", "gb18030", "latin-1"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise GraphImportFatal("CSV 解码失败")

    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        raise GraphImportFatal("CSV 文件为空")
    header = [cell.strip() for cell in rows[0]]
    missing = [col for col in ("record_type", "scene") if col not in header]
    if missing:
        raise GraphImportFatal(f"CSV 表头缺少字段: {', '.join(missing)}")
    index = {name: i for i, name in enumerate(header)}

    records: list[dict] = []
    errors: list[dict] = []
    scene_descriptions: dict[str, str] = {}

    for row_num, row in enumerate(rows[1:], start=2):
        if not row or all(str(cell).strip() == "" for cell in row):
            continue

        def cell(col: str) -> str:
            i = index.get(col)
            if i is None or i >= len(row):
                return ""
            return str(row[i]).strip()

        record_type = cell("record_type").lower()
        scene = cell("scene")
        if record_type not in ("scene", "node", "relation"):
            errors.append({"line": row_num, "reason": f"无效的 record_type: {cell('record_type')}"})
            continue
        if record_type == "scene":
            if not scene:
                errors.append({"line": row_num, "reason": "场景行缺少 scene"})
                continue
            scene_descriptions[scene] = cell("scene_description")
            records.append({
                "line": row_num,
                "type": "scene",
                "scene": scene,
                "scene_description": cell("scene_description"),
            })
        elif record_type == "node":
            records.append({
                "line": row_num,
                "type": "node",
                "scene": scene,
                "name": cell("name"),
                "entity_type": cell("entity_type"),
                "aliases": cell("aliases"),
                "properties": cell("properties"),
                "source_doc": cell("source_doc") or None,
            })
        else:
            records.append({
                "line": row_num,
                "type": "relation",
                "scene": scene,
                "from_name": cell("from_name"),
                "to_name": cell("to_name"),
                "relation_type": cell("relation_type"),
                "properties": cell("properties"),
                "source_doc": cell("source_doc") or None,
            })

    # 场景说明可能出现在后面的 scene 行：回填到节点/关系记录
    for rec in records:
        if rec["type"] != "scene" and not rec.get("scene_description"):
            rec["scene_description"] = scene_descriptions.get(rec.get("scene") or "", "")

    return records, errors


def import_graph(department_id: int, ext: str, data: bytes, mode: str) -> dict:
    """导入图谱数据（当前部门）。逐行校验，合法记录写入，非法记录在 errors 中返回。"""
    if ext == ".json":
        records, errors = _parse_json_records(data)
    elif ext == ".csv":
        records, errors = _parse_csv_records(data)
    else:
        raise GraphImportFatal("仅支持 .json 或 .csv 文件")

    imported = 0
    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            if mode == "overwrite":
                cursor.execute("DELETE FROM graph_relations WHERE department_id = %s", (department_id,))
                cursor.execute("DELETE FROM graph_nodes WHERE department_id = %s", (department_id,))
                cursor.execute("DELETE FROM graph_scenes WHERE department_id = %s", (department_id,))

            scene_cache: dict[str, int] = {}

            def ensure_scene(scene_name: str, description: str = "") -> int:
                if scene_name in scene_cache:
                    return scene_cache[scene_name]
                cursor.execute(
                    "SELECT id FROM graph_scenes WHERE department_id = %s AND name = %s ORDER BY id LIMIT 1",
                    (department_id, scene_name),
                )
                row = cursor.fetchone()
                if row:
                    scene_id = row["id"]
                    if description:
                        cursor.execute(
                            "UPDATE graph_scenes SET description = %s WHERE id = %s",
                            (description, scene_id),
                        )
                else:
                    cursor.execute(
                        "INSERT INTO graph_scenes (name, description, department_id) "
                        "VALUES (%s, %s, %s) RETURNING id",
                        (scene_name, description or None, department_id),
                    )
                    scene_id = cursor.fetchone()["id"]
                scene_cache[scene_name] = scene_id
                return scene_id

            # 1) 场景行（CSV）
            for rec in records:
                if rec["type"] != "scene":
                    continue
                scene_name = str(rec.get("scene") or "").strip()
                if not scene_name:
                    errors.append({"line": rec["line"], "reason": "场景行缺少 scene"})
                    continue
                try:
                    ensure_scene(scene_name, str(rec.get("scene_description") or "").strip())
                except Exception as exc:
                    errors.append({"line": rec["line"], "reason": f"创建场景失败: {exc}"})

            node_ids: dict[tuple[int, str], int] = {}

            # 2) 节点（按 scene + name upsert）
            for rec in records:
                if rec["type"] != "node":
                    continue
                line = rec["line"]
                try:
                    scene_name = str(rec.get("scene") or "").strip()
                    name = str(rec.get("name") or "").strip()
                    if not scene_name:
                        raise ValueError("缺少场景名（scene）")
                    if not name:
                        raise ValueError("节点缺少 name")
                    aliases = _parse_aliases(rec.get("aliases"))
                    properties = _parse_properties(rec.get("properties"))
                    entity_type = str(rec.get("entity_type") or "").strip() or "未知"
                    source_doc = str(rec.get("source_doc") or "").strip()[:255] or None
                    scene_id = ensure_scene(
                        scene_name, str(rec.get("scene_description") or "").strip()
                    )

                    cursor.execute(
                        "SELECT id FROM graph_nodes WHERE scene_id = %s AND name = %s ORDER BY id LIMIT 1",
                        (scene_id, name),
                    )
                    existing = cursor.fetchone()
                    if existing:
                        node_id = existing["id"]
                        cursor.execute(
                            "UPDATE graph_nodes SET entity_type = %s, aliases = %s, properties = %s, "
                            "source_doc = %s, department_id = %s WHERE id = %s",
                            (
                                entity_type,
                                psycopg2.extras.Json(aliases),
                                psycopg2.extras.Json(properties),
                                source_doc,
                                department_id,
                                node_id,
                            ),
                        )
                    else:
                        cursor.execute(
                            "INSERT INTO graph_nodes "
                            "(scene_id, name, entity_type, aliases, properties, source_doc, department_id) "
                            "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                            (
                                scene_id,
                                name,
                                entity_type,
                                psycopg2.extras.Json(aliases),
                                psycopg2.extras.Json(properties),
                                source_doc,
                                department_id,
                            ),
                        )
                        node_id = cursor.fetchone()["id"]
                    node_ids[(scene_id, name)] = node_id
                    imported += 1
                except ValueError as exc:
                    errors.append({"line": line, "reason": str(exc)})
                except Exception as exc:
                    errors.append({"line": line, "reason": f"节点导入失败: {exc}"})

            # 3) 关系（节点名解析为 id；按 scene+from+to+type upsert）
            for rec in records:
                if rec["type"] != "relation":
                    continue
                line = rec["line"]
                try:
                    scene_name = str(rec.get("scene") or "").strip()
                    from_name = str(rec.get("from_name") or "").strip()
                    to_name = str(rec.get("to_name") or "").strip()
                    relation_type = str(rec.get("relation_type") or "").strip()
                    if not scene_name:
                        raise ValueError("缺少场景名（scene）")
                    if not from_name or not to_name:
                        raise ValueError("关系缺少 from / to 节点名")
                    if not relation_type:
                        raise ValueError("关系缺少 relation_type")
                    properties = _parse_properties(rec.get("properties"))
                    source_doc = str(rec.get("source_doc") or "").strip()[:255] or None
                    scene_id = ensure_scene(
                        scene_name, str(rec.get("scene_description") or "").strip()
                    )

                    def resolve_node(node_name: str) -> int:
                        key = (scene_id, node_name)
                        if key in node_ids:
                            return node_ids[key]
                        cursor.execute(
                            "SELECT id FROM graph_nodes WHERE scene_id = %s AND name = %s "
                            "AND department_id = %s ORDER BY id LIMIT 1",
                            (scene_id, node_name, department_id),
                        )
                        row = cursor.fetchone()
                        if not row:
                            raise ValueError(f"关系引用的节点不存在: {node_name}")
                        node_ids[key] = row["id"]
                        return row["id"]

                    from_id = resolve_node(from_name)
                    to_id = resolve_node(to_name)

                    cursor.execute(
                        "SELECT id FROM graph_relations WHERE scene_id = %s AND from_node_id = %s "
                        "AND to_node_id = %s AND relation_type = %s ORDER BY id LIMIT 1",
                        (scene_id, from_id, to_id, relation_type),
                    )
                    existing_rel = cursor.fetchone()
                    if existing_rel:
                        cursor.execute(
                            "UPDATE graph_relations SET properties = %s, source_doc = %s, "
                            "department_id = %s WHERE id = %s",
                            (
                                psycopg2.extras.Json(properties),
                                source_doc,
                                department_id,
                                existing_rel["id"],
                            ),
                        )
                    else:
                        cursor.execute(
                            "INSERT INTO graph_relations "
                            "(scene_id, from_node_id, to_node_id, relation_type, properties, source_doc, department_id) "
                            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                            (
                                scene_id,
                                from_id,
                                to_id,
                                relation_type,
                                psycopg2.extras.Json(properties),
                                source_doc,
                                department_id,
                            ),
                        )
                    imported += 1
                except ValueError as exc:
                    errors.append({"line": line, "reason": str(exc)})
                except Exception as exc:
                    errors.append({"line": line, "reason": f"关系导入失败: {exc}"})
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return {
        "mode": mode,
        "imported": imported,
        "failed": len(errors),
        "errors": errors,
    }


def export_graph(department_id: int) -> dict:
    """导出当前部门图谱：{nodes:[...], relations:[...]}（可回导格式）。"""
    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute(
                "SELECT n.id, n.scene_id, s.name AS scene, n.name, n.entity_type, n.aliases, "
                "n.properties, n.source_doc, n.department_id "
                "FROM graph_nodes n LEFT JOIN graph_scenes s ON s.id = n.scene_id "
                "WHERE n.department_id = %s ORDER BY n.id",
                (department_id,),
            )
            nodes = []
            for row in cursor.fetchall():
                item = dict(row)
                item["aliases"] = item.get("aliases") or []
                item["properties"] = item.get("properties") or {}
                nodes.append(item)

            cursor.execute(
                "SELECT r.id, r.scene_id, s.name AS scene, fn.name AS from_name, tn.name AS to_name, "
                "r.from_node_id, r.to_node_id, r.relation_type, r.properties, r.source_doc, r.department_id "
                "FROM graph_relations r "
                "LEFT JOIN graph_scenes s ON s.id = r.scene_id "
                "LEFT JOIN graph_nodes fn ON fn.id = r.from_node_id "
                "LEFT JOIN graph_nodes tn ON tn.id = r.to_node_id "
                "WHERE r.department_id = %s ORDER BY r.id",
                (department_id,),
            )
            relations = []
            for row in cursor.fetchall():
                item = dict(row)
                relations.append({
                    "id": item["id"],
                    "scene": item.get("scene"),
                    "scene_id": item.get("scene_id"),
                    "from": item.get("from_name"),
                    "to": item.get("to_name"),
                    "from_node_id": item.get("from_node_id"),
                    "to_node_id": item.get("to_node_id"),
                    "relation_type": item.get("relation_type"),
                    "properties": item.get("properties") or {},
                    "source_doc": item.get("source_doc"),
                    "department_id": item.get("department_id"),
                })
    finally:
        conn.close()
    return {"nodes": nodes, "relations": relations}


def build_json_template() -> bytes:
    template = {
        "scene": {"name": "示例场景", "description": "场景说明（可选）"},
        "nodes": [
            {
                "name": "张三",
                "entity_type": "人物",
                "aliases": ["老张"],
                "properties": {"角色": "研发工程师"},
                "source_doc": "员工手册.docx",
            },
            {
                "name": "李四",
                "entity_type": "人物",
                "aliases": [],
                "properties": {},
                "source_doc": "员工手册.docx",
            },
        ],
        "relations": [
            {
                "from": "张三",
                "to": "李四",
                "relation_type": "同事",
                "properties": {"说明": "同部门"},
                "source_doc": "员工手册.docx",
            }
        ],
    }
    return json.dumps(template, ensure_ascii=False, indent=2).encode("utf-8")


def build_csv_template() -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(_CSV_COLUMNS)
    writer.writerow(["scene", "示例场景", "场景说明（可选）", "", "", "", "", "", "", "", ""])
    writer.writerow([
        "node", "示例场景", "", "张三", "人物", "老张|张三丰",
        '{"角色": "研发工程师"}', "员工手册.docx", "", "", "",
    ])
    writer.writerow([
        "node", "示例场景", "", "李四", "人物", "", "", "员工手册.docx", "", "", "",
    ])
    writer.writerow([
        "relation", "示例场景", "", "", "", "", '{"说明": "同部门"}', "员工手册.docx",
        "张三", "李四", "同事",
    ])
    return ("\ufeff" + buffer.getvalue()).encode("utf-8")


def list_scenes(department_id: int) -> dict:
    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute(
                "SELECT s.id, s.name, s.description, s.department_id, "
                "(SELECT COUNT(*) FROM graph_nodes n WHERE n.scene_id = s.id) AS node_count, "
                "(SELECT COUNT(*) FROM graph_relations r WHERE r.scene_id = s.id) AS relation_count, "
                "COALESCE((SELECT JSON_AGG(DISTINCT n.entity_type) FROM graph_nodes n "
                "WHERE n.scene_id = s.id AND n.entity_type IS NOT NULL AND n.entity_type <> ''), '[]'::json) AS entity_types "
                "FROM graph_scenes s WHERE s.department_id = %s ORDER BY s.id",
                (department_id,),
            )
            items = []
            for row in cursor.fetchall():
                item = dict(row)
                if not isinstance(item.get("entity_types"), list):
                    item["entity_types"] = []
                items.append(item)
            cursor.execute("SELECT COUNT(*) AS c FROM graph_nodes WHERE department_id = %s", (department_id,))
            total_nodes = cursor.fetchone()["c"]
            cursor.execute("SELECT COUNT(*) AS c FROM graph_relations WHERE department_id = %s", (department_id,))
            total_relations = cursor.fetchone()["c"]
    finally:
        conn.close()
    return {
        "total": len(items),
        "total_nodes": total_nodes,
        "total_relations": total_relations,
        "items": items,
    }


def list_nodes(
    department_id: int,
    scene_id: int | None = None,
    keyword: str | None = None,
    entity_type: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    page = max(1, int(page))
    page_size = max(1, min(int(page_size), 100))
    conditions = ["department_id = %s"]
    params: list = [department_id]
    if scene_id is not None:
        conditions.append("scene_id = %s")
        params.append(scene_id)
    if entity_type:
        conditions.append("entity_type = %s")
        params.append(entity_type)
    if keyword:
        conditions.append("(name ILIKE %s OR COALESCE(aliases::text, '') ILIKE %s)")
        params.extend([f"%{keyword}%", f"%{keyword}%"])
    where_sql = " WHERE " + " AND ".join(conditions)

    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute(f"SELECT COUNT(*) AS total FROM graph_nodes{where_sql}", params)
            total = cursor.fetchone()["total"]
            cursor.execute(
                "SELECT id, scene_id, name, entity_type, aliases, properties, source_doc, department_id "
                f"FROM graph_nodes{where_sql} ORDER BY id LIMIT %s OFFSET %s",
                params + [page_size, (page - 1) * page_size],
            )
            items = []
            for row in cursor.fetchall():
                item = dict(row)
                item["aliases"] = item.get("aliases") or []
                item["properties"] = item.get("properties") or {}
                items.append(item)
    finally:
        conn.close()
    return {"total": total, "page": page, "page_size": page_size, "items": items}


def get_node_neighbors(department_id: int, node_id: int) -> dict:
    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute(
                "SELECT id, scene_id, name, entity_type, aliases, properties, source_doc, department_id "
                "FROM graph_nodes WHERE id = %s",
                (node_id,),
            )
            node_row = cursor.fetchone()
            if not node_row:
                raise GraphNotFound("节点不存在")
            node = dict(node_row)
            if node.get("department_id") != department_id:
                raise GraphForbidden("无权访问其他部门的图谱数据")
            node["aliases"] = node.get("aliases") or []
            node["properties"] = node.get("properties") or {}

            cursor.execute(
                "SELECT r.id AS relation_id, r.relation_type, r.from_node_id, r.to_node_id, "
                "n.id, n.scene_id, n.name, n.entity_type, n.aliases, n.properties, n.source_doc, n.department_id "
                "FROM graph_relations r "
                "JOIN graph_nodes n ON n.id = CASE WHEN r.from_node_id = %s THEN r.to_node_id ELSE r.from_node_id END "
                "WHERE r.department_id = %s AND (r.from_node_id = %s OR r.to_node_id = %s) ORDER BY r.id",
                (node_id, department_id, node_id, node_id),
            )
            neighbors = []
            for row in cursor.fetchall():
                item = dict(row)
                direction = "out" if item.get("from_node_id") == node_id else "in"
                neighbor_node = {
                    "id": item["id"],
                    "scene_id": item.get("scene_id"),
                    "name": item.get("name"),
                    "entity_type": item.get("entity_type"),
                    "aliases": item.get("aliases") or [],
                    "properties": item.get("properties") or {},
                    "source_doc": item.get("source_doc"),
                    "department_id": item.get("department_id"),
                }
                neighbors.append({
                    "node": neighbor_node,
                    "relation_type": item.get("relation_type"),
                    "direction": direction,
                })
    finally:
        conn.close()
    return {"node": node, "neighbors": neighbors}
