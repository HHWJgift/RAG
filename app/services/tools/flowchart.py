"""流程图生成工具：文本描述 → Mermaid 代码 / 图数据。"""
import re

from app import config as app_config
from app.services.tools.registry import Tool, ToolError, ToolParam

_SPLIT_RE = re.compile(r"(?:\r?\n|[；;，,]|->|→|然后|接着|之后|最后)")


def _split_steps(description: str) -> list[str]:
    parts = [part.strip(" \t。.") for part in _SPLIT_RE.split(description or "")]
    return [part for part in parts if part]


def _escape_label(label: str) -> str:
    label = label.replace('"', "'").replace("\n", " ").strip()
    if len(label) > 60:
        label = label[:60] + "…"
    return label


def _run(args: dict, context: dict) -> dict:
    description = (args.get("description") or "").strip()
    if not description:
        raise ToolError("description 不能为空")
    fmt = (args.get("format") or "mermaid").strip().lower()
    if fmt not in ("mermaid", "graph"):
        raise ToolError("format 仅支持 mermaid 或 graph")

    steps = _split_steps(description)
    if not steps:
        raise ToolError("无法从描述中拆分出流程步骤")

    nodes = [
        {"id": f"N{index}", "label": _escape_label(step)}
        for index, step in enumerate(steps, start=1)
    ]
    edges = [
        {"from": f"N{index}", "to": f"N{index + 1}"}
        for index in range(1, len(steps))
    ]

    result: dict = {"format": fmt, "nodes": nodes, "edges": edges}
    if fmt == "mermaid":
        lines = ["flowchart TD"]
        for node in nodes:
            lines.append(f'  {node["id"]}["{node["label"]}"]')
        for edge in edges:
            lines.append(f'  {edge["from"]} --> {edge["to"]}')
        result["code"] = "\n".join(lines)
    result["summary"] = f"已生成 {len(nodes)} 个节点的流程（{fmt}）"
    return result


TOOL = Tool(
    name="flowchart",
    description="根据文本描述生成 Mermaid 流程图或图数据（nodes/edges）",
    params=[
        ToolParam(
            "description",
            "string",
            True,
            "流程图文字描述，可用换行、分号、逗号、箭头（-> / →）分隔步骤",
        ),
        ToolParam("format", "string", False, "输出格式：mermaid（默认）或 graph（纯图数据）"),
    ],
    handler=_run,
    timeout=app_config.TOOL_FLOWCHART_TIMEOUT,
)
