"""GraphRAG 检索：实体识别（节点 name/aliases 词典匹配）、1~2 跳子图扩展、上下文与来源构建。"""
import json

import psycopg2.extras

from app.db import _db_connection

MAX_HOPS = 2
MAX_NODES = 60
MAX_RELATIONS = 120


def _node_dict(row) -> dict:
    item = dict(row)
    item["aliases"] = item.get("aliases") or []
    item["properties"] = item.get("properties") or {}
    return item


def find_entities(question: str, department_id: int, scene_id: int | None = None) -> list[dict]:
    """按节点 name / aliases 词典匹配问题中出现的实体（限当前部门，可选当前场景）。"""
    query = (question or "").lower()
    if not query:
        return []

    sql = (
        "SELECT id, scene_id, name, entity_type, aliases, properties, source_doc "
        "FROM graph_nodes WHERE department_id = %s"
    )
    params: list = [department_id]
    if scene_id is not None:
        sql += " AND scene_id = %s"
        params.append(scene_id)

    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute(sql, params)
            rows = cursor.fetchall()
    finally:
        conn.close()

    matched: list[dict] = []
    for row in rows:
        node = _node_dict(row)
        terms = [str(node.get("name") or "")] + [str(a) for a in node["aliases"]]
        hit = False
        for term in terms:
            term = term.strip()
            if len(term) >= 2 and term.lower() in query:
                hit = True
                break
        if hit:
            matched.append(node)
    return matched


def _fetch_nodes(cursor, node_ids) -> list[dict]:
    ids = list(node_ids)
    if not ids:
        return []
    cursor.execute(
        "SELECT id, scene_id, name, entity_type, aliases, properties, source_doc "
        "FROM graph_nodes WHERE id = ANY(%s)",
        (ids,),
    )
    return [_node_dict(row) for row in cursor.fetchall()]


def expand_subgraph(
    matched_node_ids: list[int],
    department_id: int,
    scene_id: int | None = None,
    max_hops: int = MAX_HOPS,
) -> tuple[list[dict], list[dict]]:
    """从命中节点出发按 1~2 跳扩展子图，返回 (nodes, relations)。"""
    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            seed_nodes = _fetch_nodes(cursor, matched_node_ids)
            nodes_by_id: dict[int, dict] = {node["id"]: node for node in seed_nodes}
            relations_by_key: dict[tuple, dict] = {}
            frontier = set(nodes_by_id.keys())

            for _ in range(max_hops):
                if not frontier or len(nodes_by_id) >= MAX_NODES:
                    break
                sql = (
                    "SELECT r.id, r.scene_id, r.from_node_id, r.to_node_id, r.relation_type, "
                    "r.properties, r.source_doc, fn.name AS from_name, tn.name AS to_name "
                    "FROM graph_relations r "
                    "JOIN graph_nodes fn ON fn.id = r.from_node_id "
                    "JOIN graph_nodes tn ON tn.id = r.to_node_id "
                    "WHERE r.department_id = %s "
                    "AND (r.from_node_id = ANY(%s) OR r.to_node_id = ANY(%s))"
                )
                frontier_list = list(frontier)
                params: list = [department_id, frontier_list, frontier_list]
                if scene_id is not None:
                    sql += " AND r.scene_id = %s"
                    params.append(scene_id)
                cursor.execute(sql, params)
                hop_relations = [dict(row) for row in cursor.fetchall()]

                new_node_ids: set[int] = set()
                for rel in hop_relations:
                    key = (rel["from_node_id"], rel["to_node_id"], rel["relation_type"])
                    relations_by_key.setdefault(key, rel)
                    for nid in (rel["from_node_id"], rel["to_node_id"]):
                        if nid not in nodes_by_id:
                            new_node_ids.add(nid)

                if not new_node_ids:
                    break
                remaining = MAX_NODES - len(nodes_by_id)
                if remaining <= 0:
                    break
                new_node_ids = set(list(new_node_ids)[:remaining])
                new_nodes = _fetch_nodes(cursor, new_node_ids)
                for node in new_nodes:
                    nodes_by_id[node["id"]] = node
                frontier = {node["id"] for node in new_nodes}
                if len(relations_by_key) >= MAX_RELATIONS:
                    break

            nodes = list(nodes_by_id.values())
            relations = list(relations_by_key.values())[:MAX_RELATIONS]
            return nodes, relations
    finally:
        conn.close()


def build_graph_context(nodes: list[dict], relations: list[dict]) -> str:
    """把节点属性与关系路径拼为可读上下文。"""
    lines = ["【图谱节点】"]
    if nodes:
        for node in nodes:
            parts = [f"- {node.get('name')}（{node.get('entity_type') or '未知'}）"]
            aliases = node.get("aliases") or []
            if aliases:
                parts.append(f"别名：{'、'.join(str(a) for a in aliases)}")
            properties = node.get("properties") or {}
            if properties:
                parts.append(f"属性：{json.dumps(properties, ensure_ascii=False)}")
            if node.get("source_doc"):
                parts.append(f"来源：{node.get('source_doc')}")
            lines.append("；".join(parts))
    else:
        lines.append("- （无）")

    lines.append("【图谱关系】")
    if relations:
        for rel in relations:
            text = f"- {rel.get('from_name')} --{rel.get('relation_type') or '相关'}--> {rel.get('to_name')}"
            properties = rel.get("properties") or {}
            extra = []
            if properties:
                extra.append(f"属性：{json.dumps(properties, ensure_ascii=False)}")
            if rel.get("source_doc"):
                extra.append(f"来源：{rel.get('source_doc')}")
            if extra:
                text += f"（{'; '.join(extra)}）"
            lines.append(text)
    else:
        lines.append("- （无）")
    return "\n".join(lines)


def build_provenance(nodes: list[dict], relations: list[dict]) -> dict:
    """构建响应与审计用的 graph_provenance（nodes / relations / source_docs）。"""
    source_docs: set[str] = set()
    node_items = []
    for node in nodes:
        node_items.append({
            "id": node.get("id"),
            "name": node.get("name"),
            "entity_type": node.get("entity_type"),
            "aliases": node.get("aliases") or [],
            "properties": node.get("properties") or {},
            "source_doc": node.get("source_doc"),
            "scene_id": node.get("scene_id"),
        })
        if node.get("source_doc"):
            source_docs.add(node["source_doc"])

    relation_items = []
    for rel in relations:
        relation_items.append({
            "from": rel.get("from_name"),
            "relation_type": rel.get("relation_type"),
            "to": rel.get("to_name"),
        })
        if rel.get("source_doc"):
            source_docs.add(rel["source_doc"])

    return {
        "nodes": node_items,
        "relations": relation_items,
        "source_docs": sorted(source_docs),
    }
